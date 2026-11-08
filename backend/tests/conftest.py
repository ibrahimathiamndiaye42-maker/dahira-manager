import warnings

import pytest
from sqlalchemy.pool import StaticPool

from sqlalchemy import event
from sqlalchemy.engine import Engine

from app import create_app
from app.models import db

warnings.filterwarnings("ignore")


@event.listens_for(Engine, "connect")
def _fk_on(dbapi_conn, record):
    """Active les clés étrangères SQLite : les tests détectent un mauvais ordre de suppression (comme PostgreSQL)."""
    try:
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
    except Exception:
        pass


@pytest.fixture()
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "APP_ENV": "test",
                      "SQLALCHEMY_ENGINE_OPTIONS": {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}})
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _login(client, u):
    r = client.post("/api/auth/login", json={"username": u, "password": "Demo12345"})
    assert r.status_code == 200, r.get_json()
    return {"Authorization": "Bearer " + r.get_json()["token"]}


@pytest.fixture()
def demo(app, client):
    from app.demo import seed
    seed()
    return {"admin": _login(client, "admin"), "men": _login(client, "compta_h"), "women": _login(client, "compta_f")}
