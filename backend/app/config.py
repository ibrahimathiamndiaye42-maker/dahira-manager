import os

from sqlalchemy.pool import NullPool

SERVERLESS = bool(os.environ.get("VERCEL"))  # défini automatiquement par Vercel


def _db_url():
    url = os.environ.get("DATABASE_URL", "sqlite:///dahira_dev.db").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        # Pilote explicite : SQLAlchemy 2.1 utilise psycopg (v3) par défaut, alors que le projet installe psycopg2.
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


class Config:
    APP_ENV = os.environ.get("APP_ENV", "development")
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-a-changer")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-a-changer")
    JWT_ACCESS_TOKEN_EXPIRES = 60 * 60 * 8  # 8 h
    SQLALCHEMY_DATABASE_URI = _db_url()
    # Serverless : pas de pool persistant (chaque instance est éphémère) ; on s'appuie sur le pooler de Neon.
    SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": NullPool} if SERVERLESS else {"pool_pre_ping": True}
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Vercel refuse les requêtes > 4,5 Mo avant qu'elles n'atteignent l'application : on garde une marge.
    MAX_CONTENT_LENGTH = 4_400_000 if SERVERLESS else 6 * 1024 * 1024
    CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    BACKUP_DIR = os.environ.get("BACKUP_DIR", "backups")
    SERVERLESS = SERVERLESS
    MAX_RESPONSE_BYTES = 4_000_000  # limite de réponse de Vercel : 4,5 Mo
