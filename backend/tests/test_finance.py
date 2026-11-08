from datetime import date, timedelta

from app.models import Member
from app.services import finance


def _pay(client, h, member, fund, amount, **kw):
    return client.post("/api/payments", headers=h, json={"fund_id": fund, "member_id": member, "amount": amount, **kw})


def _member(sex="H"):
    return Member.query.filter_by(sex=sex).first()


def test_partial_payments_and_remaining(client, demo):
    """Exemple du cahier des charges : 20 000 payés en 3 versements."""
    h = demo["admin"]
    f = client.post("/api/funds", headers=h, json={"name": "Caisse sociale", "frequency": "once", "start_date": "2027-01-31",
                                                   "total_per_member": 20000, "selection": {"all": True}}).get_json()
    m = _member()
    for amt in (5000, 5000):
        assert _pay(client, h, m.id, f["id"], amt).status_code == 201
    st = client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()
    assert st["total_paid"] == 10000 and st["remaining"] == 10000 and st["rows"][0]["status"] == "partial"
    assert _pay(client, h, m.id, f["id"], 10000).status_code == 201
    st = client.get(f"/api/funds/{f['id']}/members/{m.id}/statement", headers=h).get_json()
    assert st["remaining"] == 0 and st["rate"] == 100.0 and st["rows"][0]["status"] == "paid"
    # dépassement refusé : jamais de double comptage
    assert _pay(client, h, m.id, f["id"], 1).status_code == 400


def test_monthly_statuses_and_fifo(client, demo):
    h = demo["admin"]
    m = _member()
    r = _pay(client, h, m.id, 1, 1500)
    assert r.status_code == 201
    st = client.get(f"/api/funds/1/members/{m.id}/statement", headers=h).get_json()
    assert [x["paid"] for x in st["rows"][:3]] == [1000, 500, 0]
    assert st["rows"][0]["status"] == "paid" and st["rows"][1]["status"] == "partial"
    assert len(st["rows"]) == 12 and st["rows"][0]["label"] == "Janvier 2027"
    # statuts temporels
    assert finance.status_of(1000, 0, date.today() - timedelta(days=1)) == "unpaid"
    assert finance.status_of(1000, 0, date.today() + timedelta(days=1)) == "pending"


def test_cancel_requires_reason_and_keeps_history(client, demo):
    h = demo["admin"]
    m = _member()
    pid = _pay(client, h, m.id, 1, 1000).get_json()["id"]
    assert client.post(f"/api/payments/{pid}/cancel", headers=h, json={"reason": ""}).status_code == 400
    assert client.post(f"/api/payments/{pid}/cancel", headers=h, json={"reason": "Saisie en double"}).status_code == 200
    st = client.get(f"/api/funds/1/members/{m.id}/statement", headers=h).get_json()
    assert st["total_paid"] == 0
    assert any(p["id"] == pid and p["status"] == "cancelled" for p in st["payments"])  # conservé
    logs = client.get("/api/audit?action=payment_cancel", headers=h).get_json()
    assert logs and logs[0]["reason"] == "Saisie en double"
    assert client.post(f"/api/payments/{pid}/cancel", headers=h, json={"reason": "Encore une fois"}).status_code == 400


def test_non_concerned_member_never_unpaid(client, demo):
    h = demo["admin"]
    women = [m for m in client.get("/api/members?sex=F", headers=h).get_json()]
    f = client.post("/api/funds", headers=h, json={"name": "Caisse hommes", "frequency": "monthly", "start_date": "2020-01-01",
                                                   "end_date": "2020-03-01", "installment_amount": 1000, "gender_scope": "men",
                                                   "selection": {"all": True}}).get_json()
    st = client.get(f"/api/funds/{f['id']}", headers=h).get_json()["stats"]
    assert st["members_total"] == 6 and st["members_unpaid"] == 6 and st["expected"] == 18000
    r = client.post("/api/payments", headers=h, json={"fund_id": f["id"], "member_id": women[0]["id"], "amount": 1000})
    assert r.status_code == 400
    assert client.get(f"/api/funds/{f['id']}", headers=demo["women"]).status_code == 404  # caisse hommes invisible aux comptables femmes


def test_custom_schedule_and_selection(client, demo):
    h = demo["admin"]
    sectors = client.get("/api/sectors", headers=h).get_json()
    f = client.post("/api/funds", headers=h, json={
        "name": "Cérémonie", "frequency": "custom", "start_date": "2027-05-01", "gender_scope": "mixed",
        "custom_schedule": [{"date": "2027-05-01", "amount": 2000, "label": "Acompte"}, {"date": "2027-06-01", "amount": 3000}],
        "selection": {"sector_ids": [sectors[0]["id"]], "sex": "F"}}).get_json()
    assert f["members"] == 2 and f["installments"] == 4
    st = client.get(f"/api/funds/{f['id']}", headers=h).get_json()["stats"]
    assert st["expected"] == 10000


def test_transfers_accounting_no_double_deduction(client, demo):
    h = demo["admin"]
    m = _member()
    f = client.post("/api/funds", headers=h, json={"name": "Événement", "frequency": "once", "start_date": "2027-01-01",
                                                   "installment_amount": 10000, "selection": {"member_ids": [m.id]}}).get_json()["id"]
    assert _pay(client, h, m.id, f, 10000).status_code == 201
    t = client.post("/api/transfers", headers=h, json={"fund_id": f, "amount": 6000, "beneficiary": "Responsable", "reason": "Organisation"})
    assert t.status_code == 201
    tid = t.get_json()["id"]
    s = client.get(f"/api/funds/{f}", headers=h).get_json()["stats"]
    assert s["available"] == 4000 and s["unjustified"] == 6000 and s["expenses_definitive"] == 0
    assert client.post(f"/api/transfers/{tid}/justifications", headers=h, json={"kind": "expense", "amount": 3000, "reason": "Nourriture"}).status_code == 201
    assert client.post(f"/api/transfers/{tid}/justifications", headers=h, json={"kind": "return", "amount": 1000}).status_code == 201
    s = client.get(f"/api/funds/{f}", headers=h).get_json()["stats"]
    # dépense sur fonds confiés non déduite deux fois : 10000 - 6000 + 1000 = 5000
    assert s["available"] == 5000 and s["expenses_definitive"] == 3000 and s["unjustified"] == 2000
    assert client.post(f"/api/transfers/{tid}/justifications", headers=h, json={"kind": "expense", "amount": 2500}).status_code == 400
    assert client.post("/api/expenses", headers=h, json={"fund_id": f, "amount": 9000, "reason": "Trop"}).status_code == 400
    assert client.post("/api/expenses", headers=h, json={"fund_id": f, "amount": 1500, "reason": "Location"}).status_code == 201
    d = client.get("/api/dashboard", headers=h).get_json()
    assert d["totals"]["available"] == sum(x["available"] for x in d["funds"])  # total général = somme des caisses
    assert d["totals"]["collected"] == sum(x["collected"] for x in d["funds"])


def test_mixed_fund_flows_hidden_from_accountants(client, demo):
    s = client.get("/api/funds/1", headers=demo["men"]).get_json()["stats"]
    assert s["flows_hidden"] and "available" not in s and s["members_total"] == 6
    assert client.post("/api/expenses", headers=demo["men"], json={"fund_id": 1, "amount": 100, "reason": "x"}).status_code == 404


def test_sector_stats_only_concerned(client, demo):
    h = demo["admin"]
    sid = client.get("/api/sectors", headers=h).get_json()[0]["id"]
    r = client.get(f"/api/sectors/{sid}/stats", headers=h).get_json()
    assert r["funds"][0]["members_total"] == 4 and r["funds"][0]["expected"] == 48000
