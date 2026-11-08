"""Données FICTIVES de démonstration/test. Ne jamais utiliser en production."""
from datetime import date, datetime

from werkzeug.security import generate_password_hash

from .models import FundMember, Member, Sector, User, db
from .routes_core import make_card, next_number
from .services import finance
from .models import Fund


def seed(password="Demo12345"):
    users = {}
    for uname, name, role in (("admin", "Administrateur Démo", "admin"), ("compta_h", "Comptable Hommes Démo", "accountant_men"),
                              ("compta_f", "Comptable Femmes Démo", "accountant_women")):
        u = User(username=uname, full_name=name, role=role, password_hash=generate_password_hash(password))
        db.session.add(u)
        users[uname] = u
    secs = [Sector(name=n) for n in ("Secteur 1", "Secteur 2", "Secteur de Thiès")]
    db.session.add_all(secs)
    db.session.flush()
    first = [("Fatou", "F"), ("Modou", "H"), ("Awa", "F"), ("Ibou", "H"), ("Khady", "F"), ("Cheikh", "H")]
    members = []
    for i in range(12):
        fn, sx = first[i % 6]
        m = Member(last_name=f"Exemple{i + 1}", first_name=fn, sex=sx, sector_id=secs[i % 3].id, phone=f"77000{i:04d}",
                   joined_on=date(2027, 1, 1), number="TMP")
        m.number = next_number(2027)
        db.session.add(m)
        members.append(m)
    db.session.flush()
    for m in members:
        make_card(m, users["admin"], "démo")
    f = Fund(name="Cotisation mensuelle (démo)", frequency="monthly", start_date=date(2027, 1, 1), end_date=date(2027, 12, 31),
             installment_amount=1000, gender_scope="mixed")
    db.session.add(f)
    db.session.flush()
    for m in members:
        db.session.add(FundMember(fund_id=f.id, member_id=m.id))
    db.session.flush()
    finance.generate_installments(f)
    db.session.commit()
