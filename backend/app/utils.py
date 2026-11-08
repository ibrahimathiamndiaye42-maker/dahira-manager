import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import request

from .models import AssociationSetting, AuditLog, db, utcnow

TZ = ZoneInfo("Africa/Dakar")
MONTHS_FR = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août",
             "Septembre", "Octobre", "Novembre", "Décembre"]
SETTING_KEYS = ["association_name", "section_name", "phone", "email", "address",
                "primary_color", "secondary_color", "footer_text", "logo_file_id"]
DEFAULT_SETTINGS = {"association_name": "Dahira Manager", "section_name": "", "phone": "", "email": "",
                    "address": "", "primary_color": "#1F5C4A", "secondary_color": "#C8963E",
                    "footer_text": "", "logo_file_id": ""}


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def D(value, field="Montant", allow_zero=False):
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        raise ApiError(f"{field} invalide")
    if d < 0 or (d == 0 and not allow_zero):
        raise ApiError(f"{field} doit être strictement positif")
    if d > Decimal("1000000000"):
        raise ApiError(f"{field} trop élevé")
    return d


def parse_date(value, field="Date", required=True):
    if not value:
        if required:
            raise ApiError(f"{field} obligatoire")
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ApiError(f"{field} invalide (format AAAA-MM-JJ)")


def to_utc(value=None):
    """Convertit une date/heure saisie (Dakar si sans fuseau) en UTC naïf pour la base."""
    if not value:
        return utcnow()
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ApiError("Date/heure invalide")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def to_utc_paid(value=None):
    """Date/heure d'un versement : par défaut maintenant ; refus d'une date future (marge 10 min)."""
    from datetime import timedelta
    dt = to_utc(value)
    if dt > utcnow() + timedelta(minutes=10):
        raise ApiError("La date et l'heure du versement ne peuvent pas être dans le futur")
    return dt


def local(dt):
    return dt.replace(tzinfo=timezone.utc).astimezone(TZ) if dt else None


def fmt_dt(dt):
    return local(dt).strftime("%d/%m/%Y %H:%M") if dt else ""


def fmt_date(d):
    return d.strftime("%d/%m/%Y") if d else ""


def fmt_money(n):
    n = Decimal(n or 0)
    s = f"{int(n):,}".replace(",", " ")
    if n != n.to_integral_value():
        s += f",{int((abs(n) % 1) * 100):02d}"
    return s + " FCFA"


def slug(text):
    t = re.sub(r"[^A-Za-z0-9]+", "_", text.upper().replace("É", "E").replace("È", "E").replace("Ê", "E")
               .replace("À", "A").replace("Ô", "O").replace("Î", "I").replace("Ç", "C")).strip("_")
    return t or "SANS_NOM"


def serialize(obj, exclude=("password_hash", "data")):
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in exclude}


def client_ip():
    """Adresse du client (derrière le proxy de Vercel : premier élément de X-Forwarded-For)."""
    if not request:
        return None
    return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "")[:60] or None


def audit(user, action, object_type, object_id=None, old=None, new=None, reason=None):
    def dump(v):
        return json.dumps(v, default=str, ensure_ascii=False) if v is not None else None
    db.session.add(AuditLog(user_id=user.id if user else None, username=user.username if user else None,
                            action=action, object_type=object_type, object_id=object_id,
                            old_values=dump(old), new_values=dump(new), reason=reason,
                            ip=client_ip()))


def get_settings():
    s = dict(DEFAULT_SETTINGS)
    for row in AssociationSetting.query.all():
        s[row.key] = row.value or ""
    return s
