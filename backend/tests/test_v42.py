"""V4.2 : téléchargement des rapports (nom de fichier lisible en production) et totaux par secteur d'une caisse individuelle."""
from app.models import Member, Sector, db


def _men_fund(client, h, **kw):
    body = {"name": "Caisse hommes", "scope": "members", "gender_scope": "men", "frequency": "monthly",
            "start_date": "2026-01-05", "end_date": "2026-04-05", "installment_amount": 1000, "selection": {"all": True}}
    body.update(kw)
    r = client.post("/api/funds", headers=h, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _pay(client, h, fund, m, amt):
    r = client.post("/api/payments", headers=h, json={"fund_id": fund, "member_id": m.id, "amount": amt, "paid_at": "2026-02-07T10:00"})
    assert r.status_code == 201, r.get_json()


def test_cors_exposes_content_disposition(client, demo):
    """Sans cet en-tête exposé, le navigateur (autre domaine) ne lit pas le nom du fichier : « document » sans extension."""
    h = dict(demo["admin"], Origin="http://localhost:5173")
    r = client.get("/api/reports/general", headers=h)
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
    assert "Content-Disposition" in r.headers.get("Access-Control-Expose-Headers", "")


def test_individual_fund_report_has_totals_per_sector(client, demo):
    h = demo["admin"]
    f = _men_fund(client, h)
    men = Member.query.filter_by(sex="H").all()
    for m in men[:4]:
        _pay(client, h, f["id"], m, 1000)
    sid = men[0].sector_id
    for url in (f"/api/reports/fund/{f['id']}", f"/api/reports/sector/{sid}?fund_id={f['id']}"):
        r = client.get(url, headers=h)
        assert r.status_code == 200 and r.data[:4] == b"%PDF", url
        assert 'filename="' in r.headers["Content-Disposition"] and ".pdf" in r.headers["Content-Disposition"]


def test_sector_totals_computed(app, client, demo):
    from app.routes_reports import fund_pdf
    from app.models import Fund
    h = demo["admin"]
    f = _men_fund(client, h)
    men = Member.query.filter_by(sex="H").all()
    _pay(client, h, f["id"], men[0], 1000)
    captured = {}
    import app.routes_reports as rr
    orig = rr.pdf.build_report
    rr.pdf.build_report = lambda title, label, blocks, landscape_mode=False: captured.setdefault("blocks", blocks) or b"%PDF"
    try:
        from app.models import User
        fund_pdf(User.query.filter_by(username="admin").first(), db.session.get(Fund, f["id"]), None, None, "x")
    finally:
        rr.pdf.build_report = orig
    blocks = captured["blocks"]
    i = next(k for k, b in enumerate(blocks) if b[0] == "h" and b[1] == "Total par secteur")
    head, rows, opt = blocks[i + 1][1], blocks[i + 1][2], blocks[i + 1][3]
    assert head[0] == "Secteur" and opt["total"][0] == "TOTAL"
    assert sum(r[1] for r in rows) == len(men)           # tous les hommes de la caisse sont comptés
    assert opt["total"][3].startswith("1 000")            # total versé = 1 000 FCFA


def test_report_survives_special_characters(client, demo):
    """Un « & » ou un « < » dans un nom de secteur / de membre ne doit plus faire échouer le PDF."""
    h = demo["admin"]
    sec = Sector.query.first()
    sec.name = "Finance & Organisation <A>"
    f = _men_fund(client, h, name="Caisse d'hommes — œuvre & dons")
    men = Member.query.filter_by(sex="H").all()
    men[0].last_name = "Diop & Fils"
    men[1].first_name = "Mou<dou"
    db.session.commit()
    _pay(client, h, f["id"], men[0], 1000)
    for url in (f"/api/reports/fund/{f['id']}", f"/api/reports/sector/{men[0].sector_id}?fund_id={f['id']}",
                f"/api/reports/member/{men[0].id}/fund/{f['id']}", "/api/reports/general"):
        r = client.get(url, headers=h)
        assert r.status_code == 200 and r.data[:4] == b"%PDF", (url, r.get_json())


def test_member_search_full_name_any_order_no_accents(client, demo):
    """« Prénom Nom », « Nom Prénom », sans accents ni majuscules : le membre doit être trouvé."""
    h = demo["admin"]
    m = Member.query.filter_by(first_name="Modou").first()
    m.last_name, m.first_name = "Diallo", "Ibrâhima"
    db.session.commit()
    for q in ("Ibrâhima Diallo", "diallo ibrahima", "IBRAHIMA", "  Diallo  ", m.number.lower()):
        r = client.get("/api/members", headers=h, query_string={"q": q}).get_json()
        assert any(x["id"] == m.id for x in r), q
    assert client.get("/api/members", headers=h, query_string={"q": "Diallo Fatou"}).get_json() == []
    # les filtres existants continuent de s'appliquer avec la recherche
    only_f = client.get("/api/members", headers=h, query_string={"q": "Diallo", "sex": "F"}).get_json()
    assert all(x["id"] != m.id for x in only_f)


def test_member_search_respects_gender_scope(client, demo):
    """Un comptable « hommes » ne voit jamais de femmes, même en les cherchant par leur nom."""
    r = client.get("/api/members", headers=demo["men"], query_string={"q": "Fatou"}).get_json()
    assert r == []
