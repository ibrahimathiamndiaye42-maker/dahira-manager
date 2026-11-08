from functools import wraps

from flask import g
from flask_jwt_extended import get_jwt_identity, jwt_required

from .models import Fund, Member, User, db
from .utils import ApiError

ALL_PERMS = ["members.read", "members.write", "funds.write", "payments.write", "payments.cancel",
             "expenses.write", "transfers.write", "reports.read", "users.manage", "settings.manage",
             "backups.manage", "audit.read", "records.delete", "members.delete"]
ACCOUNTANT_PERMS = ["members.read", "payments.write", "payments.cancel", "expenses.write",
                    "transfers.write", "reports.read"]
ROLE_PERMS = {"admin": ALL_PERMS, "accountant_men": ACCOUNTANT_PERMS, "accountant_women": ACCOUNTANT_PERMS}
ROLES = list(ROLE_PERMS)


def perms_of(user):
    perms = set(ROLE_PERMS.get(user.role, []))
    for o in user.overrides:
        (perms.add if o.granted else perms.discard)(o.code)
    if user.role != "admin":  # seul l'admin gère comptes, paramètres, sauvegardes, audit
        perms -= {"users.manage", "settings.manage", "backups.manage", "audit.read", "funds.write", "records.delete", "members.delete"}
    return perms


def sex_scope(user):
    return {"accountant_men": "H", "accountant_women": "F"}.get(user.role)


def require(perm=None):
    def deco(fn):
        @wraps(fn)
        @jwt_required()
        def wrapper(*a, **kw):
            user = db.session.get(User, int(get_jwt_identity()))
            if not user or not user.is_active:
                raise ApiError("Compte inactif ou introuvable", 401)
            if perm and perm not in perms_of(user):
                raise ApiError("Accès refusé", 403)
            g.user = user
            return fn(*a, **kw)
        return wrapper
    return deco


def members_query(user):
    q = Member.query
    s = sex_scope(user)
    return q.filter(Member.sex == s) if s else q


def get_member_or_404(user, member_id):
    m = members_query(user).filter(Member.id == member_id).first()
    if not m:
        raise ApiError("Membre introuvable", 404)  # 404 et non 403 : ne révèle pas l'existence
    return m


def fund_visible(user, fund):
    s = sex_scope(user)
    if s is None:
        return True
    if fund.scope == "sectors" and fund.gender_scope == "mixed":
        return False  # un versement de secteur ne peut pas être réparti entre hommes et femmes
    return fund.gender_scope in ("mixed", "men" if s == "H" else "women")


def get_fund_or_404(user, fund_id):
    f = db.session.get(Fund, fund_id)
    if not f or not fund_visible(user, f):
        raise ApiError("Caisse introuvable", 404)
    return f


def flows_allowed(user, fund):
    """Dépenses/retraits d'une caisse mixte : réservés à l'administrateur (voir docs, point à clarifier)."""
    return sex_scope(user) is None or fund.gender_scope != "mixed"
