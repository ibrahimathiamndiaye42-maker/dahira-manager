"""V4 : signature du membre importée en image, affichée sur la carte."""
import io

from PIL import Image, ImageDraw

from app.models import Member, MemberCard, StoredFile, db


def _signature_png(fond=(255, 255, 255), transparent=False):
    """Fausse signature : traits foncés sur fond clair (ou PNG déjà transparent)."""
    mode = "RGBA" if transparent else "RGB"
    img = Image.new(mode, (900, 400), (0, 0, 0, 0) if transparent else fond)
    d = ImageDraw.Draw(img)
    d.line([(100, 300), (250, 120), (400, 300), (550, 120), (800, 280)], fill=(20, 20, 90), width=14)
    b = io.BytesIO()
    img.save(b, "PNG")
    b.seek(0)
    return b


def _post(client, h, mid, f, name="signature.png"):
    return client.post(f"/api/members/{mid}/signature", headers=h, data={"file": (f, name)}, content_type="multipart/form-data")


def _member(demo_sex="H"):
    return Member.query.filter_by(sex=demo_sex).first()


def test_signature_upload_makes_transparent_cropped_png_and_regenerates_card(client, demo):
    h = demo["admin"]
    m = _member()
    avant = MemberCard.query.filter_by(member_id=m.id).count()
    r = _post(client, h, m.id, _signature_png())
    assert r.status_code == 200 and r.get_json()["signature_file_id"]
    f = db.session.get(StoredFile, r.get_json()["signature_file_id"])
    assert f.kind == "signature" and f.mimetype == "image/png"
    img = Image.open(io.BytesIO(f.data))
    assert img.mode == "RGBA" and img.width <= 700 and img.height <= 280
    assert img.getpixel((0, 0))[3] == 0  # le fond blanc est devenu transparent
    assert MemberCard.query.filter_by(member_id=m.id).count() == avant + 1  # carte régénérée
    pdf = client.get(f"/api/members/{m.id}/card", headers=h)
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    assert client.get(f"/api/files/{f.id}", headers=h).status_code == 200


def test_card_pdf_embeds_signature_image(client, demo):
    from app.services import pdf as pdfmod
    m = _member()
    sans = pdfmod.build_card(m)
    _post(client, demo["admin"], m.id, _signature_png())
    db.session.refresh(m)
    avec = pdfmod.build_card(m)
    assert avec[:4] == b"%PDF" and len(avec) > len(sans)


def test_signature_png_already_transparent_is_accepted(client, demo):
    r = _post(client, demo["admin"], _member().id, _signature_png(transparent=True))
    assert r.status_code == 200


def test_signature_rejects_blank_bad_and_gif(client, demo):
    h, mid = demo["admin"], _member().id
    blank = io.BytesIO()
    Image.new("RGB", (300, 120), (255, 255, 255)).save(blank, "PNG")
    blank.seek(0)
    assert _post(client, h, mid, blank).status_code == 400  # aucune encre détectée
    assert _post(client, h, mid, io.BytesIO(b"pas une image")).status_code == 400
    gif = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    gif.seek(0)
    assert _post(client, h, mid, gif).status_code == 400
    assert client.post(f"/api/members/{mid}/signature", headers=h).status_code == 400  # fichier manquant


def test_signature_replace_removes_old_file_and_delete_works(client, demo):
    h, m = demo["admin"], _member()
    first = _post(client, h, m.id, _signature_png()).get_json()["signature_file_id"]
    second = _post(client, h, m.id, _signature_png()).get_json()["signature_file_id"]
    assert first != second and db.session.get(StoredFile, first) is None
    r = client.delete(f"/api/members/{m.id}/signature", headers=h)
    assert r.status_code == 200 and r.get_json()["signature_file_id"] is None
    assert db.session.get(StoredFile, second) is None
    assert client.delete(f"/api/members/{m.id}/signature", headers=h).status_code == 404
    assert client.get(f"/api/members/{m.id}/card", headers=h).status_code == 200  # carte sans signature


def test_signature_scope_by_sex_and_permissions(client, demo):
    h = demo["admin"]
    homme, femme = _member("H"), _member("F")
    sid = _post(client, h, homme.id, _signature_png()).get_json()["signature_file_id"]
    # lecture : chaque comptable ne voit que les signatures de sa catégorie
    assert client.get(f"/api/files/{sid}", headers=demo["men"]).status_code == 200
    assert client.get(f"/api/files/{sid}", headers=demo["women"]).status_code == 404
    # écriture : réservée aux utilisateurs ayant la permission « members.write » (pas les comptables par défaut)
    for who in ("men", "women"):
        assert _post(client, demo[who], homme.id, _signature_png()).status_code in (403, 404)
        assert client.delete(f"/api/members/{homme.id}/signature", headers=demo[who]).status_code in (403, 404)
    assert _post(client, h, femme.id, _signature_png()).status_code == 200
    assert client.post(f"/api/members/{homme.id}/signature").status_code == 401  # non connecté


def test_member_delete_removes_signature_file(client, demo):
    h, m = demo["admin"], _member()
    sid = _post(client, h, m.id, _signature_png()).get_json()["signature_file_id"]
    client.patch(f"/api/members/{m.id}", headers=h, json={"is_active": False})
    r = client.delete(f"/api/members/{m.id}", headers=h, json={"confirm_number": m.number, "reason": "doublon confirmé"})
    assert r.status_code == 200
    assert db.session.get(StoredFile, sid) is None
