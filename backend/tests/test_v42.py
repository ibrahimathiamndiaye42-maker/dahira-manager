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


# ---------- inscription automatique des nouveaux membres dans les caisses ----------
from datetime import date, timedelta

from app.models import Fund, FundMember, Installment


def _fund(client, h, start_days=-90, end_days=200, **kw):
    """Caisse ouverte (dates relatives à aujourd'hui) pour que les tests ne dépendent pas du calendrier."""
    t = date.today()
    return _men_fund(client, h, start_date=(t + timedelta(days=start_days)).isoformat(),
                     end_date=(t + timedelta(days=end_days)).isoformat(), **kw)


def _new_member(client, h, sex="H", sector_id=None, **kw):
    body = {"last_name": "Nouveau", "first_name": "Test", "sex": sex, "sector_id": sector_id,
            "joined_on": date.today().isoformat(), **kw}
    r = client.post("/api/members", headers=h, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def _in_fund(fund_id, member_id):
    return FundMember.query.filter_by(fund_id=fund_id, member_id=member_id).first() is not None


def _legacy(fund_id):
    """Simule une caisse créée avant la V4.2 : aucune règle enregistrée."""
    db.session.get(Fund, fund_id).auto_rule = None
    db.session.commit()


def test_new_man_joins_open_men_fund_not_women(client, demo):
    h = demo["admin"]
    f = _fund(client, h)
    n_before = FundMember.query.filter_by(fund_id=f["id"]).count()
    m = _new_member(client, h, "H")
    assert _in_fund(f["id"], m["id"]) and "Caisse hommes" in m["auto_funds"]
    assert FundMember.query.filter_by(fund_id=f["id"]).count() == n_before + 1
    w = _new_member(client, h, "F")
    assert not _in_fund(f["id"], w["id"]) and "Caisse hommes" not in w["auto_funds"]


def test_existing_funds_without_saved_rule_also_enroll_new_members(client, demo):
    """Les caisses déjà créées avant la V4.2 (aucune règle enregistrée) accueillent aussi les nouveaux membres."""
    h = demo["admin"]
    men = _fund(client, h, name="Hommes ancienne")
    mixed = _fund(client, h, name="Mixte ancienne", gender_scope="mixed")
    _legacy(men["id"]); _legacy(mixed["id"])
    man, woman = _new_member(client, h, "H"), _new_member(client, h, "F")
    assert _in_fund(men["id"], man["id"]) and _in_fund(mixed["id"], man["id"])
    assert not _in_fund(men["id"], woman["id"]) and _in_fund(mixed["id"], woman["id"])


def test_new_member_gets_same_contributions_as_others(client, demo):
    """Même cotisation individuelle que les autres membres (toutes les échéances, même montant)."""
    h = demo["admin"]
    f = _fund(client, h)
    old = Member.query.filter_by(sex="H").first()
    m = _new_member(client, h, "H")
    mine = Installment.query.filter_by(fund_id=f["id"], member_id=m["id"]).order_by(Installment.due_date).all()
    ref = Installment.query.filter_by(fund_id=f["id"], member_id=old.id).order_by(Installment.due_date).all()
    assert mine and [(i.due_date, i.expected_amount) for i in mine] == [(i.due_date, i.expected_amount) for i in ref]


def test_total_per_member_fund_keeps_full_total_for_new_member(client, demo):
    h = demo["admin"]
    f = _fund(client, h, name="Total réparti", installment_amount=None, total_per_member=12000)
    m = _new_member(client, h, "H")
    total = sum(i.expected_amount for i in Installment.query.filter_by(fund_id=f["id"], member_id=m["id"]))
    assert total == 12000


def test_end_date_decides_not_last_due_date(client, demo):
    """Tant que la date de fin n'est pas atteinte, le nouveau membre entre ; une fois dépassée, non."""
    h = demo["admin"]
    open_f = _fund(client, h, name="Ouverte", start_days=-300, end_days=10)       # fin dans 10 jours (dernière échéance déjà passée)
    closed = _fund(client, h, name="Terminée", start_days=-300, end_days=-1)      # fin hier
    m = _new_member(client, h, "H")
    assert _in_fund(open_f["id"], m["id"]) and not _in_fund(closed["id"], m["id"])
    assert "Terminée" not in m["auto_funds"]


def test_sector_rule_manual_selection_and_opt_out(client, demo):
    h = demo["admin"]
    s1, s2 = [s.id for s in Sector.query.order_by(Sector.id).limit(2)]
    sect = _fund(client, h, name="Secteur 1", gender_scope="mixed", selection={"sector_ids": [s1]})
    some = Member.query.filter_by(sex="H").first()
    manual = _fund(client, h, name="Manuelle", selection={"member_ids": [some.id]})
    off = _fund(client, h, name="Sans auto", auto_enroll=False)
    a, b = _new_member(client, h, "H", sector_id=s1), _new_member(client, h, "H", sector_id=s2)
    assert _in_fund(sect["id"], a["id"]) and not _in_fund(sect["id"], b["id"])
    assert not any(_in_fund(f["id"], x["id"]) for f in (manual, off) for x in (a, b))


def test_sector_funds_and_inactive_funds_are_ignored(client, demo):
    h = demo["admin"]
    f = _fund(client, h, name="Inactive")
    client.patch(f"/api/funds/{f['id']}", headers=h, json={"is_active": False})
    m = _new_member(client, h, "H")
    assert not _in_fund(f["id"], m["id"])


def test_catch_up_button_adds_men_registered_before(client, demo):
    """Rattrapage : les hommes déjà enregistrés mais absents de la caisse (cas de la caisse à 19 sur 30) sont ajoutés."""
    h = demo["admin"]
    f = _fund(client, h, name="Hommes 19 sur 30", selection={})
    _legacy(f["id"])
    missing = Member.query.filter_by(sex="H", is_active=True).count()
    assert FundMember.query.filter_by(fund_id=f["id"]).count() == 0
    r = client.patch(f"/api/funds/{f['id']}", headers=h, json={"sync_members": True})
    assert r.status_code == 200 and r.get_json()["auto_added"] == missing
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"sync_members": True}).get_json()["auto_added"] == 0
    # désactivation puis réactivation
    assert client.patch(f"/api/funds/{f['id']}", headers=h, json={"auto_enroll": False}).get_json()["auto_enroll"] is False
    n = _new_member(client, h, "H")
    assert not _in_fund(f["id"], n["id"])
    r = client.patch(f"/api/funds/{f['id']}", headers=h, json={"auto_enroll": True}).get_json()
    assert r["auto_enroll"] is True and r["auto_added"] == 1 and _in_fund(f["id"], n["id"])


def test_reactivated_member_is_enrolled(client, demo):
    h = demo["admin"]
    man = Member.query.filter_by(sex="H").first()
    man.is_active = False
    db.session.commit()
    f = _fund(client, h)
    assert not _in_fund(f["id"], man.id)
    r = client.patch(f"/api/members/{man.id}", headers=h, json={"is_active": True})
    assert r.status_code == 200 and _in_fund(f["id"], man.id) and "Caisse hommes" in r.get_json()["auto_funds"]


def test_health_reports_version_and_schema(client, demo):
    d = client.get("/api/health").get_json()
    assert d["status"] == "ok" and d["version"] == "4.2" and d["schema_v42"] is True


def test_member_creation_reports_fund_that_cannot_compute_amount(client, demo):
    """Une caisse sans montant défini ne peut pas recevoir le membre : on le signale au lieu d'échouer en silence."""
    h = demo["admin"]
    t = date.today()
    r = client.post("/api/funds", headers=h, json={"name": "Sans montant", "scope": "members", "gender_scope": "men",
        "frequency": "custom", "start_date": t.isoformat(), "custom_schedule": [{"date": (t + timedelta(days=30)).isoformat()}],
        "selection": {}})
    assert r.status_code == 201, r.get_json()
    _legacy(r.get_json()["id"])
    m = _new_member(client, h, "H")
    assert m["auto_skipped"] == ["Sans montant"] and "Sans montant" not in m["auto_funds"]
    assert not _in_fund(r.get_json()["id"], m["id"])  # rien n'est laissé à moitié créé


def test_unmigrated_database_is_repaired_instead_of_500(app, client, demo):
    """Nouveau code + base sans la colonne V4.2 (migration oubliée) : plus d'« Erreur interne du serveur »."""
    from sqlalchemy import text
    from app import ensure_schema
    db.session.execute(text("ALTER TABLE funds DROP COLUMN auto_rule"))
    db.session.commit()
    db.session.remove()
    ensure_schema(app)
    h = demo["admin"]
    assert client.get("/api/funds", headers=h).status_code == 200
    assert client.get("/api/health").get_json()["schema_v42"] is True
    assert _new_member(client, h, "H")["id"]
