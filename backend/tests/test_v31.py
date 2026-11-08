import io

import pytest
from sqlalchemy.pool import NullPool, StaticPool

from app import create_app
from app.models import AuditLog, db


def test_login_rate_limit_is_stored_in_database(client, demo):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "faux"}).status_code == 401
    assert AuditLog.query.filter_by(action="login_failed").count() == 5
    # même avec le bon mot de passe : bloqué 5 minutes (limiteur partagé entre instances car stocké en base)
    r = client.post("/api/auth/login", json={"username": "admin", "password": "Demo12345"})
    assert r.status_code == 429
    # un autre identifiant n'est pas bloqué
    assert client.post("/api/auth/login", json={"username": "compta_h", "password": "Demo12345"}).status_code == 200


def test_forwarded_ip_is_used(client, demo):
    client.post("/api/auth/login", json={"username": "admin", "password": "x"}, headers={"X-Forwarded-For": "41.82.1.9, 10.0.0.1"})
    assert AuditLog.query.filter_by(action="login_failed").first().ip == "41.82.1.9"


def test_serverless_config_uses_nullpool(monkeypatch):
    import importlib
    import app.config as cfg
    monkeypatch.setenv("VERCEL", "1")
    importlib.reload(cfg)
    try:
        assert cfg.Config.SQLALCHEMY_ENGINE_OPTIONS == {"poolclass": NullPool} and cfg.Config.MAX_CONTENT_LENGTH == 4_400_000
    finally:
        monkeypatch.delenv("VERCEL")
        importlib.reload(cfg)


def test_backup_size_guard_on_serverless(app, client, demo):
    app.config["SERVERLESS"] = True
    app.config["MAX_RESPONSE_BYTES"] = 1000
    h = demo["admin"]
    r = client.post("/api/backups", headers=h)
    assert r.status_code == 413 and "ligne de commande" in r.get_json()["error"]
    assert client.get("/api/backups", headers=h).get_json()[0]["status"] == "error"
    assert client.get("/api/archives/2027/1", headers=h).status_code == 413
    app.config["MAX_RESPONSE_BYTES"] = 10_000_000
    assert client.post("/api/backups", headers=h).status_code == 200


def test_vercel_entrypoints_expose_app():
    import importlib
    import index
    import wsgi
    assert index.app is wsgi.app
