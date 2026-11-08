import io
import re
from datetime import date

from PIL import Image

from app.models import AuditLog, Installment, Member, MemberCard, Payment, PaymentAllocation, StoredFile
from app.services import finance


def _member(sex="H"):
    return Member.query.filter_by(sex=sex).first()


def _flex(client, h, **kw):
    body = {"name": "Hebdo libre", "frequency": "weekly", "mode": "flexible", "start_date": "2027-01-04",
            "end_date": "2027-01-25", "installment_amount": 1000, "selection": {"all": True}}
    body.update(kw)
    r = client.post("/api/funds", headers=h, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


# ---------- cotisations au rythme du membre ----------
def test_flexible_fund_total_and_free_pace(client, demo):
    h = demo["admin"]
    f = _flex(client, h)  # 4 semaines x 1000 => 4000 attendus par membre
    assert f["installments"] == 12  # une seule ligne « total » par membre
    m = _member()
    st = client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()
    assert st["mode"] == "flexible" and st["total_expected"] == 4000 and len(st["rows"]) == 1 and len(st["reference"]) == 4
    # le membre ne paie rien pendant 3 semaines puis verse 3000 d'un coup, puis 1000 plus tard : aucun blocage
    for amt in (3000, 1000):
        assert client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": m.id, "amount": amt}).status_code == 201
    st = client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()
    assert st["remaining"] == 0 and st["rows"][0]["status"] == "paid"
    assert client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": m.id, "amount": 1}).status_code == 400


def test_flexible_not_unpaid_before_end_and_pace(client, demo):
    h = demo["admin"]
    f = _flex(client, h, name="Future", start_date="2099-01-04", end_date="2099-02-01")
    m = _member()
    st = client.get(f"/api/funds/{f['id']}", headers=h).get_json()["stats"]
    assert st["members_unpaid"] == 0 and st["members_pending"] == 12  # pas d'impayé tant que la période n'est pas finie
    client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": m.id, "amount": 500})
    s = client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()
    assert s["rows"][0]["status"] == "partial"


def test_flexible_past_end_shows_unpaid(client, demo):
    h = demo["admin"]
    f = _flex(client, h, name="Passée", start_date="2020-01-06", end_date="2020-02-03")
    st = client.get(f"/api/funds/{f['id']}", headers=h).get_json()["stats"]
    assert st["members_unpaid"] == 12 and st["expected"] == 12 * 5000


def test_flexible_total_per_member_and_custom_total(client, demo):
    h = demo["admin"]
    m = _member()
    f = _flex(client, h, name="Total fixe", installment_amount=None, total_per_member=20000)
    assert client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()["total_expected"] == 20000
    r = client.patch(f"/api/funds/{f['id']}/members/{m.id}", headers=h, json={"total_amount": 30000})
    assert r.status_code == 200
    client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": m.id, "amount": 10000})
    assert client.patch(f"/api/funds/{f['id']}/members/{m.id}", headers=h, json={"total_amount": 5000}).status_code == 400
    assert client.patch(f"/api/funds/1/members/{m.id}", headers=h, json={"total_amount": 5000}).status_code == 400  # caisse à échéances fixes
    assert client.get(f"/api/reports/member/{m.id}/fund/{f['id']}", headers=h).data[:4] == b"%PDF"


def test_convert_fund_mode_only_without_payments(client, demo):
    h = demo["admin"]
    f = _flex(client, h, name="A convertir", mode="scheduled")
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"mode": "flexible"}).status_code == 200
    n = Installment.query.filter_by(fund_id=f["id"]).count()
    assert n == 12  # une ligne par membre
    client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": _member().id, "amount": 100})
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"mode": "scheduled"}).status_code == 400


# ---------- carte recto-verso ----------
def test_card_is_two_pages_and_old_layout_regenerated(client, demo):
    h = demo["admin"]
    m = _member()
    r = client.get(f"/api/members/{m.id}/card", headers=h)
    assert len(re.findall(rb"/Type /Page[^s]", r.data)) == 2
    # simulation d'une carte de l'ancien modèle : le nouveau modèle est généré, l'ancien est conservé
    for c in MemberCard.query.filter_by(member_id=m.id):
        c.layout_version = 1
    from app.models import db
    db.session.commit()
    before = MemberCard.query.filter_by(member_id=m.id).count()
    client.get(f"/api/members/{m.id}/card", headers=h)
    assert MemberCard.query.filter_by(member_id=m.id).count() == before + 1


# ---------- modification d'un membre ----------
def test_edit_member_sector_and_fields(client, demo):
    h = demo["admin"]
    r = client.post("/api/members", headers=h, json={"last_name": "Oubli", "first_name": "Secteur", "sex": "H", "joined_on": "2027-02-01"})
    mid = r.get_json()["id"]
    assert r.get_json()["sector_id"] is None
    sid = client.get("/api/sectors", headers=h).get_json()[1]["id"]
    r = client.patch(f"/api/members/{mid}", headers=h, json={"sector_id": sid, "phone": "770001122", "last_name": "Corrigé"})
    assert r.status_code == 200 and r.get_json()["sector_id"] == sid and r.get_json()["last_name"] == "Corrigé"
    assert client.patch(f"/api/members/{mid}", headers=h, json={"last_name": ""}).status_code == 400
    assert AuditLog.query.filter_by(action="member_update", object_id=mid).count() == 1
    assert client.patch(f"/api/members/{mid}", headers=demo["men"], json={"phone": "1"}).status_code == 403  # comptable : lecture seule


def test_sex_change_blocked_for_reserved_fund(client, demo):
    h = demo["admin"]
    f = client.post("/api/funds", headers=h, json={"name": "Hommes", "frequency": "once", "start_date": "2027-01-01", "installment_amount": 1000,
                                                  "gender_scope": "men", "selection": {"all": True}}).get_json()
    m = _member("H")
    r = client.patch(f"/api/members/{m.id}", headers=h, json={"sex": "F"})
    assert r.status_code == 400 and "Hommes" in r.get_json()["error"]
    assert f["members"] == 6


# ---------- suppression de membres ----------
def _png():
    b = io.BytesIO()
    Image.new("RGB", (100, 100)).save(b, "PNG")
    b.seek(0)
    return b


def test_member_delete_requires_inactive_confirmation_reason_and_cleans_everything(client, demo):
    h = demo["admin"]
    m = _member()
    mid, num = m.id, m.number
    client.post(f"/api/members/{mid}/photo", headers=h, data={"file": (_png(), "p.png")}, content_type="multipart/form-data")
    client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": mid, "amount": 2500})
    imp = client.get(f"/api/members/{mid}/delete-impact", headers=h).get_json()
    assert imp["active_payments"] == 1 and imp["active_payments_total"] == 2500
    url = f"/api/members/{mid}"
    assert client.delete(url, headers=h, json={"confirm_number": num, "reason": "doublon confirmé"}).status_code == 400  # encore actif
    client.patch(url, headers=h, json={"is_active": False})
    assert client.delete(url, headers=h, json={"confirm_number": "DAH-0000", "reason": "doublon confirmé"}).status_code == 400
    assert client.delete(url, headers=h, json={"confirm_number": num, "reason": "x"}).status_code == 400
    assert client.delete(url, headers=demo["men"], json={"confirm_number": num, "reason": "doublon confirmé"}).status_code == 403
    files_before = StoredFile.query.count()
    r = client.delete(url, headers=h, json={"confirm_number": num, "reason": "doublon confirmé"})
    assert r.status_code == 200 and r.get_json()["deleted"] == num
    assert client.get(url, headers=h).status_code == 404
    assert Payment.query.filter_by(member_id=mid).count() == 0 and Installment.query.filter_by(member_id=mid).count() == 0
    assert PaymentAllocation.query.count() == 0 and MemberCard.query.filter_by(member_id=mid).count() == 0
    assert StoredFile.query.count() < files_before
    log = AuditLog.query.filter_by(action="member_delete").first()
    assert num in log.old_values and "2500" in log.old_values and log.reason == "doublon confirmé"
    # le total de la caisse reste cohérent et le numéro n'est pas réattribué
    st = client.get("/api/funds/1", headers=h).get_json()["stats"]
    assert st["collected"] == 0 and st["members_total"] == 11
    new = client.post("/api/members", headers=h, json={"last_name": "N", "first_name": "N", "sex": "H", "joined_on": "2027-01-05"}).get_json()
    assert new["number"] != num


def test_accountant_cannot_delete_other_sex_member_or_anything(client, demo):
    w = _member("F")
    assert client.get(f"/api/members/{w.id}/delete-impact", headers=demo["men"]).status_code == 403


# ---------- suppression de pièces ----------
def test_delete_payment_expense_transfer_with_reason_and_audit(client, demo):
    h = demo["admin"]
    m = _member()
    pid = client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": m.id, "amount": 1000}).get_json()["id"]
    assert client.delete(f"/api/payments/{pid}", headers=demo["men"], json={"reason": "erreur grave"}).status_code == 403
    assert client.delete(f"/api/payments/{pid}", headers=h, json={"reason": ""}).status_code == 400
    assert client.delete(f"/api/payments/{pid}", headers=h, json={"reason": "saisi par erreur"}).status_code == 200
    assert Payment.query.count() == 0 and PaymentAllocation.query.count() == 0
    log = AuditLog.query.filter_by(action="payment_delete").first()
    assert "1000" in log.old_values and log.reason == "saisi par erreur"
    assert client.get(f"/api/funds/1/members/{m.id}/statement", headers=h).get_json()["total_paid"] == 0

    # dépense + justificatif + retrait avec justifications
    f = client.post("/api/funds", headers=h, json={"name": "Ev", "frequency": "once", "start_date": "2027-01-01", "installment_amount": 10000,
                                                  "selection": {"member_ids": [m.id]}}).get_json()["id"]
    client.post("/api/payments", headers=h, json={"fund_id": f, "member_id": m.id, "amount": 10000})
    eid = client.post("/api/expenses", headers=h, json={"fund_id": f, "amount": 1000, "reason": "Location"}).get_json()["id"]
    client.post(f"/api/expenses/{eid}/receipt", headers=h, data={"file": (_png(), "r.png")}, content_type="multipart/form-data")
    n_files = StoredFile.query.count()
    assert client.delete(f"/api/expenses/{eid}/receipt", headers=h, json={"reason": "mauvais fichier"}).status_code == 200
    assert StoredFile.query.count() == n_files - 1
    assert client.delete(f"/api/expenses/{eid}", headers=h, json={"reason": "dépense fictive"}).status_code == 200
    tid = client.post("/api/transfers", headers=h, json={"fund_id": f, "amount": 5000, "beneficiary": "R", "reason": "Org"}).get_json()["id"]
    jid = client.post(f"/api/transfers/{tid}/justifications", headers=h, json={"kind": "expense", "amount": 2000}).get_json()["justifications"][0]["id"]
    assert client.delete(f"/api/transfers/{tid}/justifications/{jid}", headers=h, json={"reason": "erreur de saisie"}).status_code == 200
    assert client.get(f"/api/funds/{f}", headers=h).get_json()["stats"]["unjustified"] == 5000
    assert client.delete(f"/api/transfers/{tid}", headers=h, json={"reason": "retrait annulé"}).status_code == 200
    s = client.get(f"/api/funds/{f}", headers=h).get_json()["stats"]
    assert s["available"] == 10000 and s["transfers"] == 0 and s["expenses_direct"] == 0
