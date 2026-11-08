from datetime import datetime, timedelta, timezone

from app.models import AuditLog, Member, SectorPayment, Payment
from app.services import backup


def _sectors(client, h):
    return client.get("/api/sectors", headers=h).get_json()


def _sector_fund(client, h, **kw):
    body = {"name": "Collecte secteurs", "scope": "sectors", "frequency": "weekly", "start_date": "2026-01-05",
            "end_date": "2026-01-26", "installment_amount": 1000, "selection": {"all": True}}
    body.update(kw)
    r = client.post("/api/funds", headers=h, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _spay(client, h, fund, sector, amount, **kw):
    return client.post("/api/sector-payments", headers=h, json={"fund_id": fund, "sector_id": sector, "amount": amount, **kw})


# ---------- versement d'un membre : date, heure, reçu ----------
def test_member_payment_datetime_user_and_receipt(client, demo):
    h = demo["admin"]
    m = Member.query.filter_by(sex="H").first()
    r = client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": m.id, "amount": 1500, "paid_at": "2026-10-05T09:30",
                                                      "method": "Wave", "reference": "TX1"})
    assert r.status_code == 201
    d = r.get_json()
    assert d["remaining"] == 10500 and d["total_paid"] == 1500 and d["paid_at"].startswith("2026-10-05T09:30")
    lst = client.get(f"/api/payments?member_id={m.id}", headers=h).get_json()
    assert lst[0]["created_by_name"] == "Administrateur Démo" and lst[0]["created_at"] and lst[0]["fund_name"]
    pdf = client.get(f"/api/payments/{d['id']}/receipt", headers=h)
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF" and "RECU_P-" in pdf.headers["Content-Disposition"]
    assert client.get(f"/api/payments?date_from=2026-10-06", headers=h).get_json() == []
    assert len(client.get(f"/api/payments?date_from=2026-10-05&date_to=2026-10-05", headers=h).get_json()) == 1


def test_future_payment_date_rejected(client, demo):
    h = demo["admin"]
    m = Member.query.first()
    future = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    r = client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": m.id, "amount": 100, "paid_at": future})
    assert r.status_code == 400 and "futur" in r.get_json()["error"]


def test_receipt_access_respects_gender_scope(client, demo):
    h = demo["admin"]
    w = Member.query.filter_by(sex="F").first()
    pid = client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": w.id, "amount": 1000}).get_json()["id"]
    assert client.get(f"/api/payments/{pid}/receipt", headers=demo["men"]).status_code == 404
    assert client.get(f"/api/payments/{pid}/receipt", headers=demo["women"]).status_code == 200


# ---------- contributions par secteur ----------
def test_sector_fund_weekly_contributions(client, demo):
    h = demo["admin"]
    secs = _sectors(client, h)
    f = _sector_fund(client, h)
    assert f["members"] == 3  # nombre de secteurs concernés
    fid = f["id"]
    # objectif : 4 semaines x 1000 = 4000 par secteur
    rows = client.get(f"/api/funds/{fid}/sectors", headers=h).get_json()
    assert len(rows) == 3 and rows[0]["total_expected"] == 4000 and len(rows[0]["reference"]) == 4
    s1 = secs[0]["id"]
    # semaine 1 : 1000 (période automatique d'après la date), semaine 3 : 2000 déclarée explicitement
    r1 = _spay(client, h, fid, s1, 1000, paid_at="2026-01-06T10:00", payer_name="Délégué A", method="Espèces")
    assert r1.status_code == 201 and r1.get_json()["period_date"] == "2026-01-05" and r1.get_json()["remaining"] == 3000
    r2 = _spay(client, h, fid, s1, 2000, paid_at="2026-01-21T16:45", period_date="2026-01-19")
    assert r2.status_code == 201 and r2.get_json()["period_date"] == "2026-01-19"
    st = [x for x in client.get(f"/api/funds/{fid}/sectors", headers=h).get_json() if x["sector"]["id"] == s1][0]
    assert st["total_paid"] == 3000 and st["remaining"] == 1000 and st["status"] == "partial"
    ref = {r["date"]: r for r in st["reference"]}
    assert ref["2026-01-05"]["paid_period"] == 1000 and ref["2026-01-12"]["paid_period"] == 0 and ref["2026-01-19"]["paid_period"] == 2000
    assert ref["2026-01-19"]["paid"] == 3000 and ref["2026-01-19"]["gap"] == 0
    # fonds : encaissé = somme des contributions ; total général = somme des caisses
    fs = client.get(f"/api/funds/{fid}", headers=h).get_json()["stats"]
    assert fs["collected"] == 3000 and fs["expected"] == 12000 and fs["available"] == 3000 and fs["scope"] == "sectors"
    d = client.get("/api/dashboard", headers=h).get_json()
    assert d["totals"]["collected"] == sum(x["collected"] for x in d["funds"])
    # dépassement refusé, période invalide refusée, secteur non concerné refusé
    assert _spay(client, h, fid, s1, 1001).status_code == 400
    assert _spay(client, h, fid, s1, 100, period_date="2027-03-01").status_code == 400
    assert client.post("/api/payments", headers=h, json={"fund_id": fid, "member_id": 1, "amount": 100}).status_code == 400
    # annulation avec motif : exclue des totaux mais conservée
    assert client.post(f"/api/sector-payments/{r1.get_json()['id']}/cancel", headers=h, json={"reason": "erreur de secteur"}).status_code == 200
    assert client.get(f"/api/funds/{fid}", headers=h).get_json()["stats"]["collected"] == 2000
    lst = client.get(f"/api/sector-payments?fund_id={fid}", headers=h).get_json()
    assert len(lst) == 2 and {x["status"] for x in lst} == {"active", "cancelled"} and lst[0]["created_by_name"]
    # reçu + suppression définitive (admin, motif)
    pid = r2.get_json()["id"]
    assert client.get(f"/api/sector-payments/{pid}/receipt", headers=h).data[:4] == b"%PDF"
    assert client.delete(f"/api/sector-payments/{pid}", headers=demo["men"], json={"reason": "erreur grave"}).status_code == 403
    assert client.delete(f"/api/sector-payments/{pid}", headers=h, json={"reason": "saisie en double"}).status_code == 200
    assert SectorPayment.query.count() == 1 and AuditLog.query.filter_by(action="sector_payment_delete").count() == 1


def test_sector_total_adjustment_and_free_contribution(client, demo):
    h = demo["admin"]
    secs = _sectors(client, h)
    f = _sector_fund(client, h, name="Libre", installment_amount=None, total_per_member=None)
    fid, s1 = f["id"], secs[0]["id"]
    st = client.get(f"/api/funds/{fid}/sectors", headers=h).get_json()[0]
    assert st["total_expected"] == 0 and st["status"] == "free"
    assert _spay(client, h, fid, s1, 750).status_code == 201  # contribution libre, sans plafond
    assert client.patch(f"/api/funds/{fid}/sectors/{s1}", headers=h, json={"total_amount": 500}).status_code == 400
    assert client.patch(f"/api/funds/{fid}/sectors/{s1}", headers=h, json={"total_amount": 5000}).status_code == 200
    assert client.get(f"/api/funds/{fid}/sectors", headers=h).get_json()[0]["remaining"] == 4250


def test_sector_fund_visibility_for_accountants(client, demo):
    h = demo["admin"]
    mixed = _sector_fund(client, h, name="Mixte")
    men = _sector_fund(client, h, name="Hommes secteurs", gender_scope="men")
    ids = [f["id"] for f in client.get("/api/funds", headers=demo["men"]).get_json()]
    assert men["id"] in ids and mixed["id"] not in ids  # caisse mixte par secteur : administrateur uniquement
    assert client.get(f"/api/funds/{mixed['id']}", headers=demo["men"]).status_code == 404
    assert client.get(f"/api/funds/{men['id']}", headers=demo["women"]).status_code == 404
    s1 = _sectors(client, h)[0]["id"]
    assert _spay(client, demo["men"], men["id"], s1, 500).status_code == 201
    assert _spay(client, demo["men"], mixed["id"], s1, 500).status_code == 404


def test_sector_fund_reports_exports_backup(client, demo):
    h = demo["admin"]
    s1 = _sectors(client, h)[0]["id"]
    f = _sector_fund(client, h)
    _spay(client, h, f["id"], s1, 1000, paid_at="2026-01-07T08:00")
    for url in (f"/api/reports/fund/{f['id']}", f"/api/reports/sector/{s1}?fund_id={f['id']}", "/api/reports/general"):
        assert client.get(url, headers=h).data[:4] == b"%PDF", url
    csv = client.get("/api/exports/sector_payments", headers=h)
    assert csv.status_code == 200 and b"07/01/2026 08:00" in csv.data
    assert client.get(f"/api/sectors/{s1}/stats", headers=h).get_json()["funds"][0]["expected"] == 4000
    assert client.get("/api/archives/2027/1", headers=h).data[:2] == b"PK"
    blob, manifest = backup.make_backup()
    assert manifest["tables"]["sector_payments"] == 1 and manifest["tables"]["fund_sectors"] == 3


def test_sector_fund_structure_locked_after_payment(client, demo):
    h = demo["admin"]
    s1 = _sectors(client, h)[0]["id"]
    f = _sector_fund(client, h)
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"installment_amount": 2000}).status_code == 200
    _spay(client, h, f["id"], s1, 500)
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"installment_amount": 3000}).status_code == 400
