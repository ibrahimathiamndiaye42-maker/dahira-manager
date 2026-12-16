"""Règles comptables : échéances, ventilation des paiements, statuts, soldes.
Tout est recalculé à partir des opérations enregistrées (aucun solde saisi à la main)."""
import calendar
import json
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func

from ..models import (Expense, Fund, FundMember, FundSector, FundTransfer, Installment, Member, Payment,
                      PaymentAllocation, Sector, SectorPayment, TransferJustification, db)
from ..utils import ApiError, MONTHS_FR, parse_date, D

FREQUENCIES = ["once", "daily", "every2days", "weekly", "monthly", "yearly", "custom"]
ZERO = Decimal("0")


def add_months(d, n):
    y, m = d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def custom_items(fund):
    try:
        return json.loads(fund.custom_schedule) if fund.custom_schedule else []
    except ValueError:
        raise ApiError("Calendrier personnalisé invalide")


def schedule(fund):
    """Liste de (date, libellé, montant ou None) selon la fréquence de la caisse."""
    f, s = fund.frequency, fund.start_date
    if f == "custom":
        items = custom_items(fund)
        if not items:
            raise ApiError("Calendrier personnalisé vide")
        return [(parse_date(i.get("date")), i.get("label") or parse_date(i.get("date")).strftime("%d/%m/%Y"),
                 D(i["amount"]) if i.get("amount") not in (None, "") else None) for i in items]
    if f == "once":
        return [(s, s.strftime("%d/%m/%Y"), None)]
    e = fund.end_date or s
    out, i = [], 0
    while True:
        d = {"daily": lambda: s + timedelta(days=i), "every2days": lambda: s + timedelta(days=2 * i),
             "weekly": lambda: s + timedelta(days=7 * i), "monthly": lambda: add_months(s, i),
             "yearly": lambda: add_months(s, 12 * i)}[f]()
        if d > e:
            break
        label = f"{MONTHS_FR[d.month - 1]} {d.year}" if f == "monthly" else str(d.year) if f == "yearly" else d.strftime("%d/%m/%Y")
        out.append((d, label, None))
        i += 1
        if len(out) > 800:
            raise ApiError("Trop d'échéances générées (max 800)")
    return out


def member_total(fund, fm, n_periods):
    """Total attendu d'un membre pour une caisse à rythme libre."""
    if fm.total_amount:
        return fm.total_amount
    if fund.total_per_member:
        return fund.total_per_member
    per = fm.installment_amount or fund.installment_amount
    if per:
        return (per * n_periods).quantize(Decimal("0.01"))
    raise ApiError("Définissez un montant par période ou un total par membre")


def generate_installments(fund, member_ids=None):
    """Crée les échéances manquantes (idempotent). Retourne le nombre créé.
    Mode « scheduled » : une échéance par date. Mode « flexible » : une seule ligne « total attendu »
    (échéance finale), le membre verse quand il veut ; le calendrier ne sert que de repère."""
    if fund.scope == "sectors":
        return 0  # caisse par secteur : pas d'échéances individuelles
    dates = schedule(fund)
    fms = FundMember.query.filter_by(fund_id=fund.id)
    if member_ids is not None:
        fms = fms.filter(FundMember.member_id.in_(member_ids))
    created = 0
    for fm in fms.all():
        existing = {d for (d,) in db.session.query(Installment.due_date).filter_by(fund_id=fund.id, member_id=fm.member_id)}
        if fund.mode == "flexible":
            if existing:
                continue
            db.session.add(Installment(fund_id=fund.id, member_id=fm.member_id, due_date=dates[-1][0],
                                       label="Cotisation totale", expected_amount=member_total(fund, fm, len(dates))))
            created += 1
            continue
        base = fm.installment_amount or fund.installment_amount
        total = fund.total_per_member
        for idx, (d, label, own) in enumerate(dates):
            if d in existing:
                continue
            if own is not None:
                amount = own
            elif base:
                amount = base
            elif total:
                part = (total / len(dates)).quantize(Decimal("0.01"))
                amount = total - part * (len(dates) - 1) if idx == len(dates) - 1 else part
            else:
                raise ApiError("Définissez un montant par échéance ou un total par membre")
            db.session.add(Installment(fund_id=fund.id, member_id=fm.member_id, due_date=d,
                                       label=label, expected_amount=amount))
            created += 1
    return created


def select_members(criteria, gender_scope="mixed"):
    """Critères combinables : all | sex | sector_ids (intersection) + member_ids (ajout explicite)."""
    criteria = criteria or {}
    q = Member.query.filter(Member.is_active.is_(True))
    if gender_scope == "men":
        q = q.filter(Member.sex == "H")
    elif gender_scope == "women":
        q = q.filter(Member.sex == "F")
    ids = set()
    if criteria.get("all") or criteria.get("sex") or criteria.get("sector_ids"):
        if criteria.get("sex") in ("H", "F"):
            q = q.filter(Member.sex == criteria["sex"])
        if criteria.get("sector_ids"):
            q = q.filter(Member.sector_id.in_(criteria["sector_ids"]))
        ids |= {m.id for m in q}
    if criteria.get("member_ids"):
        extra = q.filter(Member.id.in_(criteria["member_ids"]))
        ids |= {m.id for m in extra}
    return ids


# ---------- inscription automatique des nouveaux membres ----------
def auto_rule_from(selection):
    """Règle d'inscription tirée des critères de sélection d'une nouvelle caisse (all / sex / sector_ids).
    Une sélection purement manuelle (liste de membres choisis un par un) donne {"manual": True} : pas d'ajout automatique."""
    sel = selection or {}
    rule = {}
    if sel.get("all"):
        rule["all"] = True
    if sel.get("sex") in ("H", "F"):
        rule["sex"] = sel["sex"]
    if sel.get("sector_ids"):
        rule["sector_ids"] = [int(x) for x in sel["sector_ids"]]
    return rule or {"manual": True}


def fund_rule(fund):
    try:
        return json.loads(fund.auto_rule) if fund.auto_rule else None
    except ValueError:
        return None


def effective_rule(fund):
    """Qui doit être inscrit d'office dans la caisse. Sans règle enregistrée (caisses créées avant la V4.2), tout membre
    de la catégorie de la caisse (hommes / femmes / tous) est concerné. None = ajout automatique désactivé."""
    rule = fund_rule(fund)
    if rule and rule.get("manual"):
        return None
    return rule or {"all": True}


def fund_is_open(fund, today=None):
    """Caisse individuelle active dont la date de fin n'est pas encore dépassée."""
    if not fund.is_active or fund.scope == "sectors":
        return False
    end = fund.end_date
    if end is None:
        try:
            end = schedule(fund)[-1][0]
        except ApiError:
            return False
    return end >= (today or date.today())


def matches_rule(fund, rule, member):
    if not member.is_active:
        return False
    if fund.gender_scope == "men" and member.sex != "H" or fund.gender_scope == "women" and member.sex != "F":
        return False
    if rule.get("sex") and member.sex != rule["sex"]:
        return False
    if rule.get("sector_ids") and member.sector_id not in rule["sector_ids"]:
        return False
    return True


def _enroll(fund, member):
    """Ajoute le membre à la caisse avec toutes ses échéances, comme les autres membres. False si la caisse ne peut pas
    calculer son montant : rien n'est alors laissé à moitié créé."""
    fm = FundMember(fund_id=fund.id, member_id=member.id)
    db.session.add(fm)
    db.session.flush()
    try:
        generate_installments(fund, [member.id])
        db.session.flush()
        return True
    except ApiError:
        Installment.query.filter_by(fund_id=fund.id, member_id=member.id).delete(synchronize_session=False)
        db.session.delete(fm)
        db.session.flush()
        return False


def auto_enroll(member, today=None, skipped=None):
    """Inscrit un membre (nouveau, réactivé ou changé de secteur) dans toutes les caisses individuelles ouvertes
    auxquelles il doit participer. Ne retire jamais personne. Retourne la liste des caisses."""
    out = []
    if not member.is_active:
        return out
    enrolled = {fid for (fid,) in db.session.query(FundMember.fund_id).filter_by(member_id=member.id)}
    for f in Fund.query.filter(Fund.scope == "members", Fund.is_active.is_(True)).all():
        rule = effective_rule(f)
        if f.id in enrolled or rule is None or not fund_is_open(f, today) or not matches_rule(f, rule, member):
            continue
        if _enroll(f, member):
            out.append(f)
        elif skipped is not None:
            skipped.append(f.name)  # caisse concernée mais montant non défini : on le signale au lieu d'échouer en silence
    return out


def sync_auto_members(fund):
    """Ajoute à la caisse tous les membres actifs concernés qui n'y sont pas encore (rattrapage). Retourne le nombre."""
    rule = effective_rule(fund)
    if rule is None:
        return 0
    existing = {mid for (mid,) in db.session.query(FundMember.member_id).filter_by(fund_id=fund.id)}
    n = 0
    for m in Member.query.filter(Member.is_active.is_(True)).order_by(Member.id).all():
        if m.id not in existing and matches_rule(fund, rule, m) and _enroll(fund, m):
            n += 1
    return n


def status_of(expected, paid, due_date, today=None):
    today = today or date.today()
    if paid >= expected:
        return "paid"
    if paid > 0:
        return "partial"
    return "unpaid" if due_date < today else "pending"


def paid_by_installment(fund_id, member_id=None):
    q = (db.session.query(PaymentAllocation.installment_id, func.sum(PaymentAllocation.amount))
         .join(Payment, Payment.id == PaymentAllocation.payment_id)
         .join(Installment, Installment.id == PaymentAllocation.installment_id)
         .filter(Payment.status == "active", Installment.fund_id == fund_id))
    if member_id:
        q = q.filter(Installment.member_id == member_id)
    return {r[0]: r[1] for r in q.group_by(PaymentAllocation.installment_id)}


def record_payment(user, fund, member, amount, paid_at, installment_id=None, method=None, reference=None, comment=None):
    # Verrou de ligne (PostgreSQL) : sérialise les paiements simultanés d'un même membre/caisse.
    fm = FundMember.query.filter_by(fund_id=fund.id, member_id=member.id).with_for_update().first()
    if not fm:
        raise ApiError("Ce membre n'est pas concerné par cette caisse")
    insts = Installment.query.filter_by(fund_id=fund.id, member_id=member.id).order_by(Installment.due_date).all()
    if not insts:
        raise ApiError("Aucune échéance pour ce membre dans cette caisse")
    paid = paid_by_installment(fund.id, member.id)
    if installment_id:
        first = [i for i in insts if i.id == installment_id]
        if not first:
            raise ApiError("Échéance inconnue pour ce membre")
        insts = first + [i for i in insts if i.id != installment_id]
    remaining_total = sum((i.expected_amount - paid.get(i.id, ZERO) for i in insts), ZERO)
    if amount > remaining_total:
        raise ApiError(f"Montant supérieur au reliquat total ({int(remaining_total)} FCFA)")
    p = Payment(fund_id=fund.id, member_id=member.id, amount=amount, paid_at=paid_at, method=method,
                reference=reference, comment=comment, created_by=user.id)
    db.session.add(p)
    db.session.flush()
    left = amount
    for i in insts:
        room = i.expected_amount - paid.get(i.id, ZERO)
        if room <= 0:
            continue
        take = min(room, left)
        db.session.add(PaymentAllocation(payment_id=p.id, installment_id=i.id, amount=take))
        left -= take
        if left == 0:
            break
    return p


def member_statement(fund, member):
    insts = Installment.query.filter_by(fund_id=fund.id, member_id=member.id).order_by(Installment.due_date).all()
    paid = paid_by_installment(fund.id, member.id)
    allocs = (db.session.query(PaymentAllocation.installment_id, Payment.id, Payment.paid_at, PaymentAllocation.amount)
              .join(Payment, Payment.id == PaymentAllocation.payment_id)
              .filter(Payment.status == "active", PaymentAllocation.installment_id.in_([i.id for i in insts]))
              .order_by(Payment.paid_at).all())
    by_inst = {}
    for iid, pid, at, amt in allocs:
        by_inst.setdefault(iid, []).append({"payment_id": pid, "paid_at": at, "amount": amt})
    rows, te, tp = [], ZERO, ZERO
    for i in insts:
        p = paid.get(i.id, ZERO)
        te += i.expected_amount
        tp += p
        rows.append({"installment_id": i.id, "label": i.label, "due_date": i.due_date,
                     "expected": i.expected_amount, "paid": p, "remaining": i.expected_amount - p,
                     "status": status_of(i.expected_amount, p, i.due_date), "payments": by_inst.get(i.id, [])})
    pays = Payment.query.filter_by(fund_id=fund.id, member_id=member.id).order_by(Payment.paid_at).all()
    ledger, cum = [], ZERO  # historique chronologique : cumul versé et reste à verser après chaque versement actif
    for p in pays:
        if p.status == "active":
            cum += p.amount
        ledger.append((cum, te - cum) if p.status == "active" else (None, None))
    reference, pace = [], None
    if fund.mode == "flexible" and te:
        from ..utils import local
        dates = schedule(fund)
        active = [(local(p.paid_at).date(), p.amount) for p in pays if p.status == "active"]
        today = date.today()
        for i, (d, label, _) in enumerate(dates):
            target = (te * (i + 1) / len(dates)).quantize(Decimal("1"))
            paid_to = sum((a for (pd, a) in active if pd <= d), ZERO)
            reference.append({"label": label, "date": d, "target": target, "paid": paid_to, "gap": paid_to - target,
                              "reached": d <= today})
        reached = [r for r in reference if r["reached"]]
        t_now = reached[-1]["target"] if reached else ZERO
        pace = {"target_to_date": t_now, "paid": tp, "gap": tp - t_now}
    return {"mode": fund.mode, "reference": reference, "pace": pace,
            "rows": rows, "total_expected": te, "total_paid": tp, "remaining": te - tp,
            "rate": round(float(tp / te * 100), 1) if te else 0.0,
            "payments": [{"id": p.id, "amount": p.amount, "paid_at": p.paid_at, "method": p.method,
                          "reference": p.reference, "status": p.status, "comment": p.comment,
                          "cumul": lg[0], "remaining_after": lg[1]} for p, lg in zip(pays, ledger)]}


def _sum(q):
    return q.scalar() or ZERO


def fund_flows(fund, date_from=None, date_to=None):
    """Mouvements de trésorerie, distincts : encaissements, dépenses définitives, transferts, retours."""
    def rng(q, col):
        if date_from:
            q = q.filter(col >= date_from)
        if date_to:
            q = q.filter(col <= date_to)
        return q
    collected = _sum(rng(db.session.query(func.sum(Payment.amount)).filter(Payment.fund_id == fund.id, Payment.status == "active"), Payment.paid_at))
    collected += _sum(rng(db.session.query(func.sum(SectorPayment.amount)).filter(SectorPayment.fund_id == fund.id, SectorPayment.status == "active"), SectorPayment.paid_at))
    exp_direct = _sum(rng(db.session.query(func.sum(Expense.amount)).filter(Expense.fund_id == fund.id, Expense.status == "active"), Expense.spent_at))
    transfers = _sum(rng(db.session.query(func.sum(FundTransfer.amount)).filter(FundTransfer.fund_id == fund.id, FundTransfer.status == "active"), FundTransfer.transferred_at))
    jq = (db.session.query(TransferJustification.kind, func.sum(TransferJustification.amount))
          .join(FundTransfer, FundTransfer.id == TransferJustification.transfer_id)
          .filter(FundTransfer.fund_id == fund.id, FundTransfer.status == "active"))
    jq = rng(jq, TransferJustification.occurred_at)
    j = {k: v for k, v in jq.group_by(TransferJustification.kind)}
    return {"collected": collected, "expenses_direct": exp_direct, "transfers": transfers,
            "expenses_from_transfers": j.get("expense", ZERO), "returns": j.get("return", ZERO)}


def select_sectors(criteria):
    """Secteurs actifs concernés par une caisse par secteur : all ou sector_ids."""
    criteria = criteria or {}
    q = Sector.query.filter(Sector.is_active.is_(True))
    if criteria.get("sector_ids") and not criteria.get("all"):
        q = q.filter(Sector.id.in_(criteria["sector_ids"]))
    elif not criteria.get("all"):
        return set()
    return {x.id for x in q}


def sector_total(fund, fs, n_periods):
    """Total attendu d'un secteur (0 = contribution libre, sans objectif)."""
    if fs and fs.total_amount:
        return fs.total_amount
    if fund.total_per_member:  # pour une caisse par secteur : total par secteur
        return fund.total_per_member
    if fund.installment_amount:  # montant par période et par secteur
        return (fund.installment_amount * n_periods).quantize(Decimal("0.01"))
    return ZERO


def period_for(fund, when):
    """Période (date du calendrier) à laquelle rattacher un versement fait à la date `when`."""
    dates = [d for d, _, _ in schedule(fund)]
    before = [d for d in dates if d <= when]
    return before[-1] if before else dates[0]


def _sector_status(total, paid, due, today):
    if total <= 0:
        return "free"
    if paid >= total:
        return "paid"
    if paid > 0:
        return "partial"
    return "unpaid" if due < today else "pending"


def sector_statement(fund, sector, today=None, flows=True):
    from ..utils import local
    today = today or date.today()
    dates = schedule(fund)
    fs = FundSector.query.filter_by(fund_id=fund.id, sector_id=sector.id).first()
    total = sector_total(fund, fs, len(dates))
    pays = SectorPayment.query.filter_by(fund_id=fund.id, sector_id=sector.id).order_by(SectorPayment.paid_at).all()
    active = [p for p in pays if p.status == "active"]
    paid = sum((p.amount for p in active), ZERO)
    reference, cum = [], ZERO
    for i, (d, label, _) in enumerate(dates):
        in_period = sum((p.amount for p in active if p.period_date == d), ZERO)
        cum += in_period
        target = (total * (i + 1) / len(dates)).quantize(Decimal("1")) if total else ZERO
        reference.append({"label": label, "date": d, "target": target, "paid_period": in_period, "paid": cum,
                          "gap": cum - target, "reached": d <= today})
    labels = {d: label for d, label, _ in dates}
    ledger, cum = [], ZERO  # cumul versé et reste à verser après chaque contribution active
    for p in pays:
        if p.status == "active":
            cum += p.amount
            ledger.append((cum, max(total - cum, ZERO) if total else None))
        else:
            ledger.append((None, None))
    # dépenses faites pour ce secteur (visibles seulement si l'utilisateur a accès aux dépenses de la caisse)
    exps = (Expense.query.filter_by(fund_id=fund.id, sector_id=sector.id).order_by(Expense.spent_at).all() if flows else [])
    exp_total = sum((e.amount for e in exps if e.status == "active"), ZERO)
    return {"sector": {"id": sector.id, "name": sector.name}, "total_expected": total, "total_paid": paid,
            "expenses": [{"id": e.id, "amount": e.amount, "spent_at": e.spent_at, "reason": e.reason,
                          "responsible": e.responsible, "status": e.status} for e in exps],
            "expenses_total": exp_total, "balance": (paid - exp_total) if flows else None,
            "remaining": max(total - paid, ZERO), "rate": round(float(paid / total * 100), 1) if total else 0.0,
            "status": _sector_status(total, paid, dates[-1][0], today), "reference": reference,
            "payments": [{"id": p.id, "amount": p.amount, "paid_at": p.paid_at, "created_at": p.created_at,
                          "period_date": p.period_date, "period_label": labels.get(p.period_date, ""),
                          "payer_name": p.payer_name, "method": p.method, "reference": p.reference,
                          "status": p.status, "cumul": lg[0], "remaining_after": lg[1]}
                         for p, lg in zip(pays, ledger)]}


def _attach_flows(st, fund):
    fl = fund_flows(fund)
    st.update({"expenses_direct": fl["expenses_direct"], "transfers": fl["transfers"], "returns": fl["returns"],
               "expenses_from_transfers": fl["expenses_from_transfers"],
               "expenses_definitive": fl["expenses_direct"] + fl["expenses_from_transfers"],
               "unjustified": fl["transfers"] - fl["expenses_from_transfers"] - fl["returns"],
               "available": fl["collected"] - fl["expenses_direct"] - fl["transfers"] + fl["returns"]})
    return st


def _sector_fund_stats(fund, sector_id, include_flows, today):
    dates = schedule(fund)
    q = FundSector.query.filter_by(fund_id=fund.id)
    if sector_id:
        q = q.filter_by(sector_id=sector_id)
    fss = q.all()
    paid = {r[0]: r[1] for r in db.session.query(SectorPayment.sector_id, func.sum(SectorPayment.amount)).filter(
        SectorPayment.fund_id == fund.id, SectorPayment.status == "active").group_by(SectorPayment.sector_id)}
    counts = {"paid": 0, "partial": 0, "unpaid": 0, "pending": 0, "free": 0}
    expected = collected = ZERO
    for fs in fss:
        t, p = sector_total(fund, fs, len(dates)), paid.get(fs.sector_id, ZERO)
        expected += t
        collected += p
        counts[_sector_status(t, p, dates[-1][0], today)] += 1
    st = {"fund_id": fund.id, "name": fund.name, "scope": "sectors", "members_total": len(fss),
          "members_paid": counts["paid"], "members_partial": counts["partial"], "members_unpaid": counts["unpaid"],
          "members_pending": counts["pending"] + counts["free"], "expected": expected, "collected": collected,
          "remaining": max(expected - collected, ZERO),
          "rate": round(float(collected / expected * 100), 1) if expected else 0.0, "flows_hidden": not include_flows}
    return _attach_flows(st, fund) if include_flows else st


def fund_stats(fund, sex=None, sector_id=None, include_flows=True, today=None):
    today = today or date.today()
    if fund.scope == "sectors":
        return _sector_fund_stats(fund, sector_id, include_flows, today)
    q = (db.session.query(FundMember.member_id).join(Member, Member.id == FundMember.member_id)
         .filter(FundMember.fund_id == fund.id))
    if sex:
        q = q.filter(Member.sex == sex)
    if sector_id:
        q = q.filter(Member.sector_id == sector_id)
    ids = [r[0] for r in q]
    base = db.session.query(Installment.member_id, func.sum(Installment.expected_amount)).filter(
        Installment.fund_id == fund.id, Installment.member_id.in_(ids))
    exp = {r[0]: r[1] for r in base.group_by(Installment.member_id)}
    overdue = {r[0]: r[1] for r in base.filter(Installment.due_date < today).group_by(Installment.member_id)}
    paid = {r[0]: r[1] for r in (
        db.session.query(Installment.member_id, func.sum(PaymentAllocation.amount))
        .join(PaymentAllocation, PaymentAllocation.installment_id == Installment.id)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .filter(Installment.fund_id == fund.id, Payment.status == "active", Installment.member_id.in_(ids))
        .group_by(Installment.member_id))}
    counts = {"paid": 0, "partial": 0, "unpaid": 0, "pending": 0}
    for mid in ids:
        e, p = exp.get(mid, ZERO), paid.get(mid, ZERO)
        if e and p >= e:
            counts["paid"] += 1
        elif p > 0:
            counts["partial"] += 1
        elif overdue.get(mid, ZERO) > 0:
            counts["unpaid"] += 1
        else:
            counts["pending"] += 1
    expected, collected = sum(exp.values(), ZERO), sum(paid.values(), ZERO)
    st = {"fund_id": fund.id, "name": fund.name, "scope": "members", "members_total": len(ids), "members_paid": counts["paid"],
          "members_partial": counts["partial"], "members_unpaid": counts["unpaid"], "members_pending": counts["pending"],
          "expected": expected, "collected": collected, "remaining": max(expected - collected, ZERO),
          "rate": round(float(collected / expected * 100), 1) if expected else 0.0, "flows_hidden": not include_flows}
    if include_flows:
        fl = fund_flows(fund)
        definitive = fl["expenses_direct"] + fl["expenses_from_transfers"]
        st.update({"expenses_direct": fl["expenses_direct"], "transfers": fl["transfers"], "returns": fl["returns"],
                   "expenses_from_transfers": fl["expenses_from_transfers"], "expenses_definitive": definitive,
                   "unjustified": fl["transfers"] - fl["expenses_from_transfers"] - fl["returns"],
                   # Les dépenses payées avec des fonds retirés ne sont PAS déduites une 2e fois.
                   "available": fl["collected"] - fl["expenses_direct"] - fl["transfers"] + fl["returns"]})
    return st
