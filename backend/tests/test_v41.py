"""V4.1 : dépenses par secteur, relevé de secteur, historique de versements d'un membre avec cumul."""
from app.models import Member


def _sectors(client, h):
    return client.get("/api/sectors", headers=h).get_json()


def _sector_fund(client, h, **kw):
    body = {"name": "Collecte secteurs", "scope": "sectors", "frequency": "monthly", "start_date": "2026-01-05",
            "end_date": "2026-04-05", "installment_amount": 1000, "selection": {"all": True}}
    body.update(kw)
    r = client.post("/api/funds", headers=h, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _spay(client, h, fund, sector, amount, **kw):
    r = client.post("/api/sector-payments", headers=h, json={"fund_id": fund, "sector_id": sector, "amount": amount, **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _exp(client, h, fund, amount, **kw):
    return client.post("/api/expenses", headers=h, json={"fund_id": fund, "amount": amount, "reason": "Achat", **kw})


def test_sector_statement_has_cumul_expenses_and_balance(client, demo):
    h = demo["admin"]
    secs = _sectors(client, h)
    f = _sector_fund(client, h)
    s1, s2 = secs[0]["id"], secs[1]["id"]
    _spay(client, h, f["id"], s1, 1000, paid_at="2026-01-06T10:00")
    _spay(client, h, f["id"], s1, 500, paid_at="2026-02-07T10:00")
    _spay(client, h, f["id"], s2, 2000, paid_at="2026-01-08T10:00")
    assert _exp(client, h, f["id"], 300, sector_id=s1, reason="Location chaises").status_code == 201
    assert _exp(client, h, f["id"], 200, reason="Frais généraux").status_code == 201  # sans secteur : reste possible

    st = client.get(f"/api/funds/{f['id']}/sectors/{s1}/statement", headers=h).get_json()
    pays = [p for p in st["payments"] if p["status"] == "active"]
    assert [p["cumul"] for p in pays] == [1000, 1500]
    assert [p["remaining_after"] for p in pays] == [st["total_expected"] - 1000, st["total_expected"] - 1500]
    assert st["total_paid"] == 1500 and st["expenses_total"] == 300 and st["balance"] == 1200
    assert [e["reason"] for e in st["expenses"]] == ["Location chaises"]
    # l'autre secteur n'a aucune dépense
    st2 = client.get(f"/api/funds/{f['id']}/sectors/{s2}/statement", headers=h).get_json()
    assert st2["expenses_total"] == 0 and st2["balance"] == 2000
    # la liste des dépenses indique le secteur
    lst = client.get(f"/api/expenses?fund_id={f['id']}", headers=h).get_json()
    assert {e["reason"]: e["sector_name"] for e in lst} == {"Location chaises": secs[0]["name"], "Frais généraux": None}


def test_expense_sector_validation_and_cancel(client, demo):
    h = demo["admin"]
    secs = _sectors(client, h)
    f = _sector_fund(client, h, selection={"sector_ids": [secs[0]["id"]]})
    _spay(client, h, f["id"], secs[0]["id"], 1000)
    # secteur non concerné par la caisse
    assert _exp(client, h, f["id"], 100, sector_id=secs[1]["id"]).status_code == 400
    # caisse de membres : pas de secteur sur une dépense
    assert _exp(client, h, 1, 100, sector_id=secs[0]["id"]).status_code == 400
    eid = _exp(client, h, f["id"], 400, sector_id=secs[0]["id"]).get_json()["id"]
    assert client.post(f"/api/expenses/{eid}/cancel", headers=h, json={"reason": "erreur de saisie"}).status_code == 200
    st = client.get(f"/api/funds/{f['id']}/sectors/{secs[0]['id']}/statement", headers=h).get_json()
    assert st["expenses_total"] == 0 and st["balance"] == 1000 and st["expenses"][0]["status"] == "cancelled"


def test_statement_unknown_sector_and_non_sector_fund(client, demo):
    h = demo["admin"]
    f = _sector_fund(client, h)
    assert client.get(f"/api/funds/{f['id']}/sectors/99999/statement", headers=h).status_code == 404
    assert client.get(f"/api/funds/1/sectors/1/statement", headers=h).status_code == 400
    assert client.get(f"/api/funds/{f['id']}/sectors/1/statement").status_code == 401


def test_sector_pdf_with_months_cumul_and_expenses(client, demo):
    h = demo["admin"]
    secs = _sectors(client, h)
    f = _sector_fund(client, h)
    s1 = secs[0]["id"]
    _spay(client, h, f["id"], s1, 1000, paid_at="2026-01-06T10:00")
    _exp(client, h, f["id"], 300, sector_id=s1)
    r = client.get(f"/api/reports/sector/{s1}?fund_id={f['id']}", headers=h)
    assert r.status_code == 200 and r.data[:4] == b"%PDF" and "RAPPORT_SECTEUR" in r.headers["Content-Disposition"]
    assert client.get(f"/api/reports/fund/{f['id']}", headers=h).status_code == 200  # rapport de caisse avec colonne Secteur
    assert b"Secteur" in client.get("/api/exports/expenses?format=csv", headers=h).data


def test_payments_search_by_member_name_and_number(client, demo):
    h = demo["admin"]
    ms = Member.query.filter_by(sex="H").limit(2).all()
    for m in ms:
        client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": m.id, "amount": 500})
    a = client.get(f"/api/payments?q={ms[0].last_name[:4]}", headers=h).get_json()
    assert a and all(ms[0].last_name[:4].lower() in (p["member_name"] + p["member_number"]).lower() for p in a)
    assert {p["member_number"] for p in client.get(f"/api/payments?q={ms[1].number}", headers=h).get_json()} == {ms[1].number}
    assert client.get("/api/payments?q=zzzzintrouvable", headers=h).get_json() == []
    # les droits restent respectés : la comptable des femmes ne trouve pas un homme
    assert client.get(f"/api/payments?q={ms[0].number}", headers=demo["women"]).get_json() == []


def test_member_statement_ledger_cumul_and_report(client, demo):
    h = demo["admin"]
    m = Member.query.filter_by(sex="H").first()
    for amt, at in ((1500, "2026-10-05T09:30"), (2000, "2026-10-12T10:00"), (500, "2026-10-20T08:00")):
        assert client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": m.id, "amount": amt, "paid_at": at}).status_code == 201
    first = client.get(f"/api/payments?member_id={m.id}", headers=h).get_json()[-1]["id"]
    client.post(f"/api/payments/{first}/cancel", headers=h, json={"reason": "erreur"})
    st = client.get(f"/api/funds/1/members/{m.id}/statement", headers=h).get_json()
    act = [p for p in st["payments"] if p["status"] == "active"]
    assert [p["cumul"] for p in act] == [2000, 2500]
    assert act[-1]["remaining_after"] == st["total_expected"] - 2500 and st["total_paid"] == 2500
    assert [p["cumul"] for p in st["payments"] if p["status"] == "cancelled"] == [None]
    r = client.get(f"/api/reports/member/{m.id}/fund/1", headers=h)
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
