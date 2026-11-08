import io

from PIL import Image

from app.models import Member


def _png():
    b = io.BytesIO()
    Image.new("RGB", (300, 400), (30, 90, 70)).save(b, "PNG")
    b.seek(0)
    return b


def test_numbering_unique_never_reused(client, demo):
    h = demo["admin"]
    nums = []
    for i in range(3):
        r = client.post("/api/members", headers=h, json={"last_name": "Test", "first_name": f"N{i}", "sex": "H", "joined_on": "2027-03-01"})
        assert r.status_code == 201
        nums.append(r.get_json()["number"])
    assert len(set(nums)) == 3 and nums[0] == "DAH-2027-0013"
    # désactivation : le numéro n'est jamais réutilisé
    mid = Member.query.filter_by(number=nums[-1]).first().id
    client.patch(f"/api/members/{mid}", headers=h, json={"is_active": False})
    r = client.post("/api/members", headers=h, json={"last_name": "Test", "first_name": "Next", "sex": "F", "joined_on": "2027-03-02"})
    assert r.get_json()["number"] == "DAH-2027-0016"


def test_card_pdf_and_photo(client, demo):
    h = demo["admin"]
    r = client.post("/api/members", headers=h, json={"last_name": "Sow", "first_name": "Awa", "sex": "F", "joined_on": "2027-02-01"})
    mid = r.get_json()["id"]
    pdf1 = client.get(f"/api/members/{mid}/card", headers=h)
    assert pdf1.status_code == 200 and pdf1.data[:4] == b"%PDF"
    r = client.post(f"/api/members/{mid}/photo", headers=h, data={"file": (_png(), "p.png")}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["photo_file_id"]
    assert len(client.get(f"/api/members/{mid}/cards", headers=h).get_json()) >= 2  # historique conservé
    assert client.get(f"/api/files/{r.get_json()['photo_file_id']}", headers=h).status_code == 200


def test_photo_rejects_bad_file(client, demo):
    h = demo["admin"]
    mid = Member.query.first().id
    r = client.post(f"/api/members/{mid}/photo", headers=h, data={"file": (io.BytesIO(b"pas une image"), "x.png")}, content_type="multipart/form-data")
    assert r.status_code == 400
    gif = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    gif.seek(0)
    r = client.post(f"/api/members/{mid}/photo", headers=h, data={"file": (gif, "x.gif")}, content_type="multipart/form-data")
    assert r.status_code == 400


def test_batch_cards_zip(client, demo):
    ids = [m["id"] for m in client.get("/api/members", headers=demo["men"]).get_json()]
    r = client.post("/api/members/cards/batch", headers=demo["men"], json={"ids": ids})
    assert r.status_code == 200 and r.data[:2] == b"PK"


def test_logo_in_settings_and_pdf(client, demo):
    h = demo["admin"]
    r = client.post("/api/settings/logo", headers=h, data={"file": (_png(), "logo.png")}, content_type="multipart/form-data")
    assert r.status_code == 200
    assert client.get("/api/public/logo").status_code == 200
    client.put("/api/settings", headers=h, json={"association_name": "Dahira Test"})
    assert client.get("/api/reports/general", headers=h).data[:4] == b"%PDF"
    assert client.put("/api/settings", headers=h, json={"primary_color": "rouge"}).status_code == 400
