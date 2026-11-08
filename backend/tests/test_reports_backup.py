from sqlalchemy.pool import StaticPool

from app import create_app
from app.models import db
from app.services import backup


def test_reports_pdf_and_exports(client, demo):
    h = demo["admin"]
    client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": 1, "amount": 2500})
    for url in ("/api/reports/general?date_from=2027-01-01&date_to=2027-12-31", "/api/reports/fund/1", "/api/reports/sector/1?fund_id=1",
                "/api/reports/member/1/fund/1"):
        r = client.get(url, headers=h)
        assert r.status_code == 200 and r.data[:4] == b"%PDF", url
        assert "RAPPORT" in r.headers["Content-Disposition"] or "RELEVE" in r.headers["Content-Disposition"]
    assert "RAPPORT_CAISSE_COTISATION_MENSUELLE_DEMO_" in client.get("/api/reports/fund/1", headers=h).headers["Content-Disposition"]
    csv = client.get("/api/exports/members", headers=h)
    assert csv.status_code == 200 and b"DAH-2027-0001" in csv.data
    assert client.get("/api/exports/payments?format=xlsx", headers=h).data[:2] == b"PK"
    z = client.get("/api/archives/2027/1", headers=h)
    assert z.status_code == 200 and z.data[:2] == b"PK"


def test_backup_verify_and_restore_roundtrip(app, client, demo):
    h = demo["admin"]
    client.post("/api/payments", headers=h, json={"fund_id": 1, "member_id": 1, "amount": 3000})
    r = client.post("/api/backups", headers=h)
    assert r.status_code == 200 and r.data[:2] == b"PK"
    blob = r.data
    assert client.get("/api/backups", headers=h).get_json()[0]["status"] == "success"
    # corruption détectée
    bad = bytearray(blob)
    bad[len(bad) // 2] ^= 0xFF
    import io
    assert client.post("/api/backups/verify", headers=h, data={"file": (io.BytesIO(bytes(bad)), "x.zip")}, content_type="multipart/form-data").status_code == 400
    before = client.get("/api/dashboard", headers=h).get_json()
    # restauration dans une base vide distincte
    app2 = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "APP_ENV": "test",
                       "SQLALCHEMY_ENGINE_OPTIONS": {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}})
    with app2.app_context():
        db.create_all()
        backup.restore_backup(blob)
        c2 = app2.test_client()
        tok = c2.post("/api/auth/login", json={"username": "admin", "password": "Demo12345"}).get_json()["token"]
        after = c2.get("/api/dashboard", headers={"Authorization": "Bearer " + tok}).get_json()
        assert after == before
        assert c2.get("/api/members/1/card", headers={"Authorization": "Bearer " + tok}).data[:4] == b"%PDF"
        try:
            backup.restore_backup(blob)
            assert False, "doit refuser une base non vide"
        except RuntimeError:
            pass


def test_audit_log_is_append_only(app, client, demo):
    from app.models import AuditLog
    client.post("/api/payments", headers=demo["admin"], json={"fund_id": 1, "member_id": 1, "amount": 1000})
    log = AuditLog.query.first()
    log.action = "modifie"
    try:
        db.session.commit()
        assert False
    except RuntimeError:
        db.session.rollback()
