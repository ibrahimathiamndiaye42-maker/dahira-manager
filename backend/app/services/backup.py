"""Sauvegarde complète (JSON + fichiers, vérifiable par empreintes SHA-256) et restauration."""
import base64
import hashlib
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from sqlalchemy import text

from ..models import db, utcnow


def _enc(v):
    if isinstance(v, bytes):
        return base64.b64encode(v).decode()
    if isinstance(v, (Decimal, datetime, date)):
        return v.isoformat() if not isinstance(v, Decimal) else str(v)
    return v


def _dec(col, v):
    if v is None:
        return None
    t = type(col.type).__name__
    if t == "Numeric":
        return Decimal(v)
    if t == "DateTime":
        return datetime.fromisoformat(v)
    if t == "Date":
        return date.fromisoformat(v)
    if t == "LargeBinary":
        return base64.b64decode(v)
    return v


def make_backup():
    files, counts = {}, {}
    for table in db.metadata.sorted_tables:
        rows = [{k: _enc(v) for k, v in r._mapping.items()} for r in db.session.execute(table.select())]
        files[f"data/{table.name}.json"] = json.dumps(rows, ensure_ascii=False).encode()
        counts[table.name] = len(rows)
    manifest = {"app": "dahira-manager", "format": 1, "created_at": utcnow().isoformat() + "Z", "tables": counts,
                "sha256": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=1))
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue(), manifest


def verify_backup(blob):
    """Contrôle l'intégrité d'une sauvegarde sans toucher à la base. Retourne le manifeste."""
    with zipfile.ZipFile(BytesIO(blob)) as z:
        manifest = json.loads(z.read("manifest.json"))
        for name, digest in manifest["sha256"].items():
            data = z.read(name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Fichier corrompu : {name}")
            if len(json.loads(data)) != manifest["tables"][name.split("/")[1][:-5]]:
                raise ValueError(f"Nombre de lignes incohérent : {name}")
    return manifest


def restore_backup(blob):
    """Restaure dans une base VIDE (tables déjà créées). Refuse d'écraser des données existantes."""
    manifest = verify_backup(blob)
    for table in db.metadata.sorted_tables:
        if db.session.execute(table.select().limit(1)).first():
            raise RuntimeError(f"La table {table.name} n'est pas vide : restauration refusée.")
    with zipfile.ZipFile(BytesIO(blob)) as z:
        for table in db.metadata.sorted_tables:
            rows = json.loads(z.read(f"data/{table.name}.json"))
            if rows:
                db.session.execute(table.insert(), [{c.name: _dec(c, r.get(c.name)) for c in table.columns} for r in rows])
    if db.engine.dialect.name == "postgresql":
        for table in db.metadata.sorted_tables:
            if "id" in table.columns:
                db.session.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}','id'), "
                                        f"COALESCE((SELECT MAX(id) FROM {table.name}),1))"))
    db.session.commit()
    return manifest
