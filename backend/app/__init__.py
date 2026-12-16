import os
import sys
from datetime import date, datetime
from decimal import Decimal

import click
from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from .config import Config
from .models import BackupLog, User, db, utcnow
from .utils import ApiError

migrate = Migrate()
APP_VERSION = "4.2"
jwt = JWTManager()


class Provider(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if isinstance(o, datetime):
            return o.isoformat() + "Z"  # UTC ; le frontend affiche en Africa/Dakar
        if isinstance(o, date):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def create_app(overrides=None):
    app = Flask(__name__)
    app.json = Provider(app)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    if app.config["APP_ENV"] == "production" and (app.config["SECRET_KEY"].startswith("dev-") or app.config["JWT_SECRET_KEY"].startswith("dev-")):
        raise RuntimeError("SECRET_KEY et JWT_SECRET_KEY doivent être définis en production.")
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    CORS(app, origins=app.config["CORS_ORIGINS"], supports_credentials=False,
         expose_headers=["Content-Disposition"])  # sinon le navigateur ne voit pas le nom du fichier (domaines différents)

    from .api import bp
    from . import routes_core, routes_finance, routes_reports  # noqa: F401
    app.register_blueprint(bp)

    @app.errorhandler(ApiError)
    def api_error(e):
        return jsonify({"error": e.message}), e.status

    @app.errorhandler(HTTPException)
    def http_error(e):
        return jsonify({"error": e.description}), e.code

    @app.errorhandler(Exception)
    def unexpected(e):
        db.session.rollback()
        app.logger.exception("Erreur inattendue")  # détails dans les logs, jamais renvoyés au client
        from sqlalchemy.exc import OperationalError, ProgrammingError
        if isinstance(e, (OperationalError, ProgrammingError)) and any(
                k in str(e).lower() for k in ("no such column", "does not exist", "undefinedcolumn")):
            return jsonify({"error": "La base de données n'est pas à jour : lancez « flask db upgrade » sur la base utilisée par ce serveur."}), 500
        return jsonify({"error": "Erreur interne du serveur"}), 500

    @jwt.unauthorized_loader
    @jwt.invalid_token_loader
    def bad_token(reason):
        return jsonify({"error": "Authentification requise"}), 401

    @jwt.expired_token_loader
    def expired(h, p):
        return jsonify({"error": "Session expirée, reconnectez-vous"}), 401

    @app.get("/api/health")
    def health():
        # Version du serveur et état du schéma : permet de vérifier d'un coup d'œil que le bon code est déployé
        # et que la migration V4.2 (colonne funds.auto_rule) a bien été appliquée sur la base.
        try:
            from sqlalchemy import inspect
            schema_ok = "auto_rule" in {c["name"] for c in inspect(db.engine).get_columns("funds")}
        except Exception:
            schema_ok = None
        return jsonify({"status": "ok", "version": APP_VERSION, "schema_v42": schema_ok})

    register_cli(app)
    ensure_schema(app)
    return app


def ensure_schema(app):
    """Filet de sécurité : si le nouveau code est déployé avant la migration (Vercel n'exécute pas « flask db upgrade »),
    ajoute lui-même la colonne récente manquante au lieu de faire échouer toutes les pages en erreur 500.
    Sans effet si la base est à jour ou vide ; ne bloque jamais le démarrage."""
    try:
        from sqlalchemy import inspect, text
        with app.app_context():
            insp = inspect(db.engine)
            if "funds" in insp.get_table_names() and "auto_rule" not in {c["name"] for c in insp.get_columns("funds")}:
                with db.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE funds ADD COLUMN auto_rule TEXT"))
                app.logger.warning("Colonne funds.auto_rule ajoutée automatiquement (migration V4.2 non lancée).")
    except Exception:
        app.logger.exception("Vérification du schéma impossible (lancez « flask db upgrade »)")


def register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--full-name", prompt=True)
    @click.password_option()
    def create_admin(username, full_name, password):
        """Crée le compte administrateur principal."""
        if len(password) < 8:
            raise click.ClickException("Mot de passe trop court (8 caractères minimum).")
        db.session.add(User(username=username.lower(), full_name=full_name, role="admin",
                            password_hash=generate_password_hash(password)))
        db.session.commit()
        click.echo("Administrateur créé.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Jeu de données FICTIVES (refusé en production)."""
        if app.config["APP_ENV"] == "production":
            raise click.ClickException("Refusé : jamais de données fictives en production.")
        from .demo import seed
        seed()
        click.echo("Données fictives créées (comptes : admin / compta_h / compta_f, mot de passe Demo12345).")

    @app.cli.command("backup-run")
    @click.option("--out-dir", default=None)
    def backup_run(out_dir):
        """Sauvegarde complète vérifiée dans un dossier (planifiable)."""
        from .services import backup
        blob, manifest = backup.make_backup()
        backup.verify_backup(blob)
        out = out_dir or app.config["BACKUP_DIR"]
        os.makedirs(out, exist_ok=True)
        name = f"SAUVEGARDE_DAHIRA_{utcnow().strftime('%Y%m%d_%H%M%S')}.zip"
        with open(os.path.join(out, name), "wb") as fh:
            fh.write(blob)
        db.session.add(BackupLog(kind="full", status="success", filename=name, size=len(blob), details=str(manifest["tables"])))
        db.session.commit()
        click.echo(f"OK : {os.path.join(out, name)}")

    @app.cli.command("verify-backup")
    @click.argument("file", type=click.Path(exists=True))
    def verify_backup_cmd(file):
        """Contrôle l'intégrité d'un fichier de sauvegarde (sans toucher à la base)."""
        from .services import backup
        with open(file, "rb") as fh:
            m = backup.verify_backup(fh.read())
        click.echo(f"Sauvegarde valide, créée le {m['created_at']} : {m['tables']}")

    @app.cli.command("restore-backup")
    @click.argument("file", type=click.Path(exists=True))
    @click.option("--confirm", is_flag=True, help="Obligatoire pour lancer la restauration")
    def restore_backup(file, confirm):
        """Restaure une sauvegarde dans une base VIDE (après `flask db upgrade`)."""
        from .services import backup
        if not confirm:
            raise click.ClickException("Ajoutez --confirm pour restaurer.")
        with open(file, "rb") as fh:
            m = backup.restore_backup(fh.read())
        click.echo(f"Restauration terminée : {m['tables']}")
