"""Modèle de données. Les montants sont en Numeric (jamais de float).
Les dates/heures sont stockées en UTC (naïf) et affichées en Africa/Dakar."""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event

db = SQLAlchemy()
Money = db.Numeric(14, 2)


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False)  # admin | accountant_men | accountant_women
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    overrides = db.relationship("UserPermission", cascade="all, delete-orphan", lazy="selectin")


class UserPermission(db.Model):
    """Surcharge individuelle d'une permission de rôle (accordée ou retirée)."""
    __tablename__ = "user_permissions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    code = db.Column(db.String(60), nullable=False)
    granted = db.Column(db.Boolean, nullable=False)
    __table_args__ = (db.UniqueConstraint("user_id", "code"),)


class StoredFile(db.Model):
    """Fichiers (photos, logo, justificatifs, cartes PDF) stockés en base : persistants et sauvegardés avec elle."""
    __tablename__ = "stored_files"
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(30), nullable=False)  # photo | signature | logo | receipt | card
    filename = db.Column(db.String(200), nullable=False)
    mimetype = db.Column(db.String(80), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class AssociationSetting(db.Model):
    __tablename__ = "association_settings"
    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text)


class Counter(db.Model):
    """Compteurs jamais décrémentés : garantit qu'un numéro de membre n'est jamais réutilisé."""
    __tablename__ = "counters"
    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Integer, nullable=False, default=0)


class Sector(db.Model):
    __tablename__ = "sectors"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class Member(db.Model):
    __tablename__ = "members"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(30), unique=True, nullable=False, index=True)
    last_name = db.Column(db.String(80), nullable=False, index=True)
    first_name = db.Column(db.String(80), nullable=False, index=True)
    phone = db.Column(db.String(30))
    sex = db.Column(db.String(1), nullable=False, index=True)  # H | F
    sector_id = db.Column(db.Integer, db.ForeignKey("sectors.id"), index=True)
    joined_on = db.Column(db.Date, nullable=False)
    photo_file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id"))
    signature_file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id"))
    notes = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    sector = db.relationship("Sector")
    __table_args__ = (db.CheckConstraint("sex in ('H','F')", name="ck_member_sex"),)


class MemberCard(db.Model):
    """Historique des cartes générées : chaque génération conserve son PDF."""
    __tablename__ = "member_cards"
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False, index=True)
    file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id"), nullable=False)
    generated_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    generated_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    reason = db.Column(db.String(80))
    layout_version = db.Column(db.Integer, nullable=False, default=1, server_default="1")


class Fund(db.Model):
    """Caisse."""
    __tablename__ = "funds"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.Text)
    objective = db.Column(db.Text)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    frequency = db.Column(db.String(20), nullable=False)  # once|daily|every2days|weekly|monthly|yearly|custom
    gender_scope = db.Column(db.String(10), nullable=False, default="mixed")  # mixed | men | women
    # scheduled = chaque échéance doit être payée ; flexible = total attendu, versements libres (rythme du membre)
    mode = db.Column(db.String(10), nullable=False, default="scheduled", server_default="scheduled")
    # members = les membres cotisent individuellement ; sectors = chaque secteur verse sa contribution
    scope = db.Column(db.String(10), nullable=False, default="members", server_default="members")
    installment_amount = db.Column(Money)  # montant par échéance (par défaut)
    total_per_member = db.Column(Money)  # ou total à répartir sur les échéances
    custom_schedule = db.Column(db.Text)  # JSON [{date, amount?, label?}]
    # Règle d'inscription automatique des futurs membres (JSON {all?, sex?, sector_ids?}) ; NULL = pas d'inscription automatique
    auto_rule = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))


class FundMember(db.Model):
    """Membres concernés par une caisse (un non-concerné n'est jamais « impayé »)."""
    __tablename__ = "fund_members"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False, index=True)
    installment_amount = db.Column(Money)  # montant propre au membre (caisse spéciale)
    total_amount = db.Column(Money)  # total attendu propre au membre (caisse à rythme libre)
    __table_args__ = (db.UniqueConstraint("fund_id", "member_id"),)


class FundSector(db.Model):
    """Secteurs concernés par une caisse « par secteur », avec leur total attendu éventuel."""
    __tablename__ = "fund_sectors"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    sector_id = db.Column(db.Integer, db.ForeignKey("sectors.id"), nullable=False, index=True)
    total_amount = db.Column(Money)  # total attendu propre au secteur (sinon calculé depuis la caisse)
    __table_args__ = (db.UniqueConstraint("fund_id", "sector_id"),)


class SectorPayment(db.Model):
    """Contribution versée par un secteur (par semaine, par mois…) dans une caisse par secteur."""
    __tablename__ = "sector_payments"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    sector_id = db.Column(db.Integer, db.ForeignKey("sectors.id"), nullable=False, index=True)
    amount = db.Column(Money, nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False)  # date et heure du versement
    period_date = db.Column(db.Date, nullable=False)  # période (semaine, mois…) à laquelle la contribution est rattachée
    payer_name = db.Column(db.String(120))  # personne ayant remis l'argent pour le secteur
    method = db.Column(db.String(40))
    reference = db.Column(db.String(80))
    comment = db.Column(db.Text)
    status = db.Column(db.String(12), nullable=False, default="active")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)  # date et heure d'enregistrement
    cancelled_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text)
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_sector_payment_amount"),)


class Installment(db.Model):
    """Échéance d'un membre dans une caisse (table contribution_installments)."""
    __tablename__ = "contribution_installments"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False, index=True)
    due_date = db.Column(db.Date, nullable=False)
    label = db.Column(db.String(60), nullable=False)
    expected_amount = db.Column(Money, nullable=False)
    __table_args__ = (db.UniqueConstraint("fund_id", "member_id", "due_date"),
                      db.CheckConstraint("expected_amount > 0", name="ck_inst_amount"))


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    member_id = db.Column(db.Integer, db.ForeignKey("members.id"), nullable=False, index=True)
    amount = db.Column(Money, nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False)
    method = db.Column(db.String(40))
    reference = db.Column(db.String(80))
    comment = db.Column(db.Text)
    status = db.Column(db.String(12), nullable=False, default="active")  # active | cancelled
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    cancelled_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text)
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_payment_amount"),)


class PaymentAllocation(db.Model):
    """Ventilation d'un versement sur des échéances : évite tout double comptage."""
    __tablename__ = "payment_allocations"
    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"), nullable=False, index=True)
    installment_id = db.Column(db.Integer, db.ForeignKey("contribution_installments.id"), nullable=False, index=True)
    amount = db.Column(Money, nullable=False)


class Expense(db.Model):
    """Dépense définitive payée directement depuis la caisse."""
    __tablename__ = "expenses"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    sector_id = db.Column(db.Integer, db.ForeignKey("sectors.id"))  # dépense faite pour un secteur (caisses par secteur), facultatif
    amount = db.Column(Money, nullable=False)
    reason = db.Column(db.String(250), nullable=False)
    spent_at = db.Column(db.DateTime, nullable=False)
    responsible = db.Column(db.String(120))
    receipt_file_id = db.Column(db.Integer, db.ForeignKey("stored_files.id"))
    status = db.Column(db.String(12), nullable=False, default="active")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    cancelled_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text)
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_expense_amount"),)


class FundTransfer(db.Model):
    """Retrait / transfert de fonds confiés à un responsable (pas une dépense définitive)."""
    __tablename__ = "fund_transfers"
    id = db.Column(db.Integer, primary_key=True)
    fund_id = db.Column(db.Integer, db.ForeignKey("funds.id"), nullable=False, index=True)
    amount = db.Column(Money, nullable=False)
    beneficiary = db.Column(db.String(120), nullable=False)
    reason = db.Column(db.String(250), nullable=False)
    transferred_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(12), nullable=False, default="active")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    cancelled_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    cancelled_at = db.Column(db.DateTime)
    cancel_reason = db.Column(db.Text)
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_transfer_amount"),)


class TransferJustification(db.Model):
    """Justification d'un transfert : dépense réalisée (expense) ou fonds rendus à la caisse (return)."""
    __tablename__ = "fund_transfer_justifications"
    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey("fund_transfers.id"), nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)  # expense | return
    amount = db.Column(Money, nullable=False)
    reason = db.Column(db.String(250))
    occurred_at = db.Column(db.DateTime, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (db.CheckConstraint("amount > 0", name="ck_just_amount"),
                      db.CheckConstraint("kind in ('expense','return')", name="ck_just_kind"))


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    username = db.Column(db.String(60))
    action = db.Column(db.String(60), nullable=False, index=True)
    object_type = db.Column(db.String(40), nullable=False)
    object_id = db.Column(db.Integer)
    old_values = db.Column(db.Text)
    new_values = db.Column(db.Text)
    reason = db.Column(db.Text)
    ip = db.Column(db.String(60))


class BackupLog(db.Model):
    __tablename__ = "backup_logs"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    kind = db.Column(db.String(20), nullable=False)  # full | archive | verify
    status = db.Column(db.String(12), nullable=False)  # success | error
    filename = db.Column(db.String(200))
    size = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    details = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))


# Journal d'audit en ajout seul : toute modification/suppression via l'ORM est refusée.
@event.listens_for(AuditLog, "before_update")
@event.listens_for(AuditLog, "before_delete")
def _audit_immutable(mapper, connection, target):
    raise RuntimeError("Le journal d'audit est en ajout seul.")
