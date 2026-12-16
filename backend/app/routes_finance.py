import json
from datetime import datetime, time as dtime

from flask import g, jsonify, request

from .api import bp
from .auth import (flows_allowed, fund_visible, get_fund_or_404, get_member_or_404, members_query, require, sex_scope)
from .models import (Expense, Fund, FundMember, FundSector, FundTransfer, Installment, Member, Payment,
                     PaymentAllocation, Sector, SectorPayment, StoredFile, TransferJustification, User, db)
from .routes_core import member_dict, save_image
from .services import finance
from .utils import ApiError, D, audit, parse_date, serialize, to_utc, to_utc_paid


def fund_dict(f):
    d = serialize(f)
    d["custom_schedule"] = finance.custom_items(f)
    d["auto_rule"] = finance.fund_rule(f)
    d["auto_enroll"] = f.scope == "members" and finance.effective_rule(f) is not None
    return d


def _scoped_ids(user, fund):
    q = db.session.query(FundMember.member_id).join(Member, Member.id == FundMember.member_id).filter(FundMember.fund_id == fund.id)
    if sex_scope(user):
        q = q.filter(Member.sex == sex_scope(user))
    return q


def _stats(user, f):
    sx = sex_scope(user)
    return finance.fund_stats(f, sex=sx, include_flows=flows_allowed(user, f))


# ---------- caisses ----------
@bp.get("/funds")
@require()
def funds_list():
    return jsonify([{**fund_dict(f), "stats": _stats(g.user, f)} for f in Fund.query.order_by(Fund.name) if fund_visible(g.user, f)])


def _apply_structure(f, d, partial=False):
    """Fonctionnement d'une caisse : fréquence, mode, dates, montants, calendrier."""
    freq = d.get("frequency", f.frequency if partial else None)
    if freq not in finance.FREQUENCIES:
        raise ApiError("Fréquence invalide")
    mode = d.get("mode", f.mode if partial else "scheduled")
    if mode not in ("scheduled", "flexible"):
        raise ApiError("Mode de cotisation invalide")
    f.frequency, f.mode = freq, mode
    if "start_date" in d or not partial:
        f.start_date = parse_date(d.get("start_date"), "Date de début")
    if "end_date" in d or not partial:
        f.end_date = parse_date(d.get("end_date"), "Date de fin", required=False)
    for k in ("installment_amount", "total_per_member"):
        if k in d or not partial:
            setattr(f, k, D(d[k], k) if d.get(k) else None)
    if "custom_schedule" in d or not partial:
        f.custom_schedule = json.dumps(d["custom_schedule"]) if d.get("custom_schedule") else None
    if f.end_date and f.end_date < f.start_date:
        raise ApiError("La date de fin précède la date de début")
    if f.frequency not in ("once", "custom") and not f.end_date:
        raise ApiError("Date de fin obligatoire pour une cotisation récurrente")
    if f.scope == "sectors":
        f.mode = "flexible"  # chaque secteur contribue librement ; le montant attendu est facultatif
    elif not f.installment_amount and not f.total_per_member and f.frequency != "custom":
        raise ApiError("Définissez un montant par période ou un total par membre")


@bp.post("/funds")
@require("funds.write")
def funds_create():
    d = request.get_json(silent=True) or {}
    name = str(d.get("name", "")).strip()
    if not name:
        raise ApiError("Nom de la caisse obligatoire")
    if Fund.query.filter(db.func.lower(Fund.name) == name.lower()).first():
        raise ApiError("Une caisse porte déjà ce nom", 409)
    if d.get("gender_scope", "mixed") not in ("mixed", "men", "women"):
        raise ApiError("Catégorie invalide")
    if d.get("scope", "members") not in ("members", "sectors"):
        raise ApiError("Type de collecte invalide")
    f = Fund(name=name, description=d.get("description"), objective=d.get("objective"),
             gender_scope=d.get("gender_scope", "mixed"), scope=d.get("scope", "members"), created_by=g.user.id)
    _apply_structure(f, d)
    if f.scope == "members":
        # les futurs membres qui répondent aux mêmes critères seront inscrits d'office (sauf choix contraire)
        rule = {"manual": True} if d.get("auto_enroll") is False else finance.auto_rule_from(d.get("selection"))
        f.auto_rule = json.dumps(rule)
    db.session.add(f)
    db.session.flush()
    if f.scope == "sectors":
        ids = finance.select_sectors(d.get("selection"))
        for sid in ids:
            db.session.add(FundSector(fund_id=f.id, sector_id=sid))
    else:
        ids = finance.select_members(d.get("selection"), f.gender_scope)
        for mid in ids:
            db.session.add(FundMember(fund_id=f.id, member_id=mid))
    db.session.flush()
    n = finance.generate_installments(f)
    audit(g.user, "fund_create", "fund", f.id, new={**fund_dict(f), "members": len(ids), "installments": n})
    db.session.commit()
    return jsonify({**fund_dict(f), "members": len(ids), "installments": n}), 201


@bp.get("/funds/<int:fid>")
@require()
def funds_get(fid):
    f = get_fund_or_404(g.user, fid)
    return jsonify({**fund_dict(f), "stats": _stats(g.user, f)})


@bp.patch("/funds/<int:fid>")
@require("funds.write")
def funds_update(fid):
    f = get_fund_or_404(g.user, fid)
    d = request.get_json(silent=True) or {}
    old = fund_dict(f)
    structural = [k for k in ("mode", "frequency", "start_date", "end_date", "installment_amount",
                              "total_per_member", "custom_schedule") if k in d]
    if structural:
        if Payment.query.filter_by(fund_id=f.id).first() or SectorPayment.query.filter_by(fund_id=f.id).first():
            raise ApiError("Impossible de modifier le fonctionnement : des versements existent déjà dans cette caisse.")
        _apply_structure(f, d, partial=True)
        Installment.query.filter_by(fund_id=f.id).delete(synchronize_session=False)
        db.session.flush()
        finance.generate_installments(f)
    auto_added = 0
    if "auto_enroll" in d or d.get("sync_members"):
        if f.scope == "sectors":
            raise ApiError("Caisse par secteur : l'inscription automatique ne s'applique qu'aux caisses individuelles")
        if d.get("auto_enroll") is False:
            f.auto_rule = json.dumps({"manual": True})
        else:
            if not finance.fund_is_open(f):
                raise ApiError("Cette caisse est terminée ou désactivée : on ne peut plus y ajouter de membres")
            if "auto_enroll" in d:  # (ré)activation : règle demandée, sinon la précédente, sinon tous les membres de la catégorie
                prev = finance.fund_rule(f)
                f.auto_rule = json.dumps((None if d.get("selection") is None else finance.auto_rule_from(d["selection"]))
                                         or (prev if prev and not prev.get("manual") else {"all": True}))
            db.session.flush()
            auto_added = finance.sync_auto_members(f)  # rattrape tout de suite les membres déjà enregistrés et concernés
    for k in ("description", "objective"):
        if k in d:
            setattr(f, k, d[k])
    if "is_active" in d:
        f.is_active = bool(d["is_active"])
    if "name" in d and d["name"].strip():
        f.name = d["name"].strip()
    audit(g.user, "fund_update", "fund", f.id, old=old, new={**fund_dict(f), "auto_added": auto_added})
    db.session.commit()
    return jsonify({**fund_dict(f), "auto_added": auto_added})


@bp.post("/funds/<int:fid>/members")
@require("funds.write")
def funds_add_members(fid):
    f = get_fund_or_404(g.user, fid)
    if f.scope == "sectors":
        raise ApiError("Caisse par secteur : utilisez l'ajout de secteurs")
    d = request.get_json(silent=True) or {}
    existing = {r[0] for r in db.session.query(FundMember.member_id).filter_by(fund_id=f.id)}
    new_ids = finance.select_members(d.get("selection"), f.gender_scope) - existing
    amt = D(d["installment_amount"]) if d.get("installment_amount") else None
    tot = D(d["total_amount"]) if d.get("total_amount") else None
    for mid in new_ids:
        db.session.add(FundMember(fund_id=f.id, member_id=mid, installment_amount=amt, total_amount=tot))
    db.session.flush()
    n = finance.generate_installments(f, list(new_ids))
    audit(g.user, "fund_members_add", "fund", f.id, new={"members": sorted(new_ids), "installments": n})
    db.session.commit()
    return jsonify({"added": len(new_ids), "installments": n})


@bp.get("/funds/<int:fid>/members")
@require()
def funds_members(fid):
    f = get_fund_or_404(g.user, fid)
    if f.scope == "sectors":
        return jsonify([])
    a = request.args
    q = (db.session.query(Member).join(FundMember, FundMember.member_id == Member.id).filter(FundMember.fund_id == f.id))
    if sex_scope(g.user):
        q = q.filter(Member.sex == sex_scope(g.user))
    if a.get("sector_id"):
        q = q.filter(Member.sector_id == int(a["sector_id"]))
    if a.get("sex") in ("H", "F"):
        q = q.filter(Member.sex == a["sex"])
    out = []
    for m in q.order_by(Member.last_name):
        s = finance.member_statement(f, m)
        st = "paid" if s["total_expected"] and s["total_paid"] >= s["total_expected"] else (
            "partial" if s["total_paid"] > 0 else (
                "unpaid" if any(r["status"] == "unpaid" for r in s["rows"]) else "pending"))
        out.append({**member_dict(m), "total_expected": s["total_expected"], "total_paid": s["total_paid"],
                    "remaining": s["remaining"], "rate": s["rate"], "status": st})
    if a.get("status"):
        out = [o for o in out if o["status"] == a["status"]]
    return jsonify(out)


@bp.get("/funds/<int:fid>/members/<int:mid>/statement")
@require()
def funds_statement(fid, mid):
    f = get_fund_or_404(g.user, fid)
    m = get_member_or_404(g.user, mid)
    if not FundMember.query.filter_by(fund_id=f.id, member_id=m.id).first():
        raise ApiError("Ce membre n'est pas concerné par cette caisse", 404)
    return jsonify({"member": member_dict(m), "fund": fund_dict(f), **finance.member_statement(f, m)})


@bp.patch("/funds/<int:fid>/members/<int:mid>")
@require("funds.write")
def funds_member_total(fid, mid):
    """Total attendu propre à un membre (caisse à rythme libre)."""
    f = get_fund_or_404(g.user, fid)
    if f.mode != "flexible" or f.scope == "sectors":
        raise ApiError("Disponible uniquement pour les caisses à rythme libre (par membre)")
    fm = FundMember.query.filter_by(fund_id=f.id, member_id=mid).first() or (_ for _ in ()).throw(ApiError("Membre non concerné", 404))
    inst = Installment.query.filter_by(fund_id=f.id, member_id=mid).first()
    new = D((request.get_json(silent=True) or {}).get("total_amount"), "Total attendu")
    paid = finance.paid_by_installment(f.id, mid).get(inst.id, 0)
    if new < paid:
        raise ApiError(f"Le total ne peut pas être inférieur à ce qui est déjà versé ({int(paid)} FCFA)")
    old = inst.expected_amount
    inst.expected_amount = fm.total_amount = new
    audit(g.user, "member_total_update", "fund", f.id, old={"member": mid, "total": old}, new={"member": mid, "total": new})
    db.session.commit()
    return jsonify({"total_amount": new})


@bp.get("/dashboard")
@require()
def dashboard():
    sx = sex_scope(g.user)
    mq = members_query(g.user).filter(Member.is_active.is_(True))
    funds = [f for f in Fund.query.filter_by(is_active=True).order_by(Fund.name) if fund_visible(g.user, f)]
    stats = [_stats(g.user, f) for f in funds]
    keys = ["expected", "collected", "remaining", "expenses_direct", "expenses_from_transfers", "expenses_definitive",
            "transfers", "returns", "unjustified", "available"]
    totals = {k: sum((s.get(k, 0) for s in stats), 0) for k in keys}
    return jsonify({"members": mq.count(), "men": mq.filter(Member.sex == "H").count(), "women": mq.filter(Member.sex == "F").count(),
                    "sectors": Sector.query.filter_by(is_active=True).count(), "funds_active": len(funds),
                    "totals": totals, "funds": stats,
                    "note": "Soldes calculés uniquement sur les caisses visibles ; dépenses/retraits des caisses mixtes réservés à l'administrateur." if sx else None})


# ---------- paiements ----------
def _pay_dict(p):
    return {**serialize(p), "member_name": f"{p.member_id}"}


def _names():
    return {u.id: u.full_name for u in User.query}


def _range(q, col):
    a = request.args
    if a.get("date_from"):
        q = q.filter(col >= datetime.combine(parse_date(a["date_from"]), dtime.min))
    if a.get("date_to"):
        q = q.filter(col <= datetime.combine(parse_date(a["date_to"]), dtime.max))
    return q


@bp.get("/payments")
@require()
def payments_list():
    q = db.session.query(Payment, Member).join(Member, Member.id == Payment.member_id)
    if sex_scope(g.user):
        q = q.filter(Member.sex == sex_scope(g.user))
    a = request.args
    for k, col in (("fund_id", Payment.fund_id), ("member_id", Payment.member_id)):
        if a.get(k):
            q = q.filter(col == int(a[k]))
    if a.get("status"):
        q = q.filter(Payment.status == a["status"])
    if (a.get("q") or "").strip():  # recherche par nom, prénom ou numéro (chaque mot doit correspondre)
        for w in a["q"].split():
            like = f"%{w}%"
            q = q.filter(db.or_(Member.last_name.ilike(like), Member.first_name.ilike(like), Member.number.ilike(like)))
    q = _range(q, Payment.paid_at)
    names, funds = _names(), {f.id: f for f in Fund.query}
    return jsonify([{**serialize(p), "member_name": f"{m.last_name} {m.first_name}", "member_number": m.number,
                     "fund_name": funds[p.fund_id].name, "created_by_name": names.get(p.created_by)}
                    for p, m in q.order_by(Payment.paid_at.desc()).limit(500) if fund_visible(g.user, funds[p.fund_id])])


@bp.post("/payments")
@require("payments.write")
def payments_create():
    d = request.get_json(silent=True) or {}
    f = get_fund_or_404(g.user, int(d.get("fund_id") or 0))
    if f.scope == "sectors":
        raise ApiError("Cette caisse est alimentée par secteur : enregistrez une contribution de secteur")
    m = get_member_or_404(g.user, int(d.get("member_id") or 0))
    amount = D(d.get("amount"))
    p = finance.record_payment(g.user, f, m, amount, to_utc_paid(d.get("paid_at")), d.get("installment_id"),
                               d.get("method"), d.get("reference"), d.get("comment"))
    audit(g.user, "payment_create", "payment", p.id, new={"fund": f.id, "member": m.id, "amount": amount, "paid_at": p.paid_at})
    db.session.commit()
    s = finance.member_statement(f, m)
    return jsonify({**serialize(p), "member_name": f"{m.last_name} {m.first_name}", "fund_name": f.name,
                    "total_expected": s["total_expected"], "total_paid": s["total_paid"], "remaining": s["remaining"]}), 201


def _cancel(model, obj_id, perm_obj, action):
    obj = db.session.get(model, obj_id)
    if not obj:
        raise ApiError("Opération introuvable", 404)
    f = get_fund_or_404(g.user, obj.fund_id)
    if model is Payment:
        get_member_or_404(g.user, obj.member_id)
    elif not flows_allowed(g.user, f):
        raise ApiError("Opération introuvable", 404)
    reason = str((request.get_json(silent=True) or {}).get("reason", "")).strip()
    if len(reason) < 5:
        raise ApiError("Un motif d'annulation (5 caractères minimum) est obligatoire")
    if obj.status == "cancelled":
        raise ApiError("Opération déjà annulée")
    old = {"status": obj.status, "amount": obj.amount}
    obj.status, obj.cancelled_by, obj.cancel_reason = "cancelled", g.user.id, reason
    from .models import utcnow
    obj.cancelled_at = utcnow()
    audit(g.user, action, perm_obj, obj.id, old=old, new={"status": "cancelled"}, reason=reason)
    return obj


@bp.post("/payments/<int:pid>/cancel")
@require("payments.cancel")
def payments_cancel(pid):
    p = _cancel(Payment, pid, "payment", "payment_cancel")
    db.session.commit()
    return jsonify(serialize(p))


# ---------- dépenses ----------
@bp.get("/expenses")
@require()
def expenses_list():
    out, sectors = [], {x.id: x.name for x in Sector.query}
    for e in Expense.query.order_by(Expense.spent_at.desc()).limit(500):
        f = db.session.get(Fund, e.fund_id)
        if fund_visible(g.user, f) and flows_allowed(g.user, f) and (not request.args.get("fund_id") or f.id == int(request.args["fund_id"])):
            out.append({**serialize(e), "fund_name": f.name, "sector_name": sectors.get(e.sector_id)})
    return jsonify(out)


@bp.post("/expenses")
@require("expenses.write")
def expenses_create():
    d = request.get_json(silent=True) or {}
    f = get_fund_or_404(g.user, int(d.get("fund_id") or 0))
    if not flows_allowed(g.user, f):
        raise ApiError("Caisse introuvable", 404)
    reason = str(d.get("reason", "")).strip()
    if not reason:
        raise ApiError("Motif obligatoire")
    amount = D(d.get("amount"))
    sector_id = int(d["sector_id"]) if d.get("sector_id") not in (None, "", 0, "0") else None
    if sector_id:  # dépense rattachée à un secteur : uniquement pour une caisse par secteur, secteur concerné
        if f.scope != "sectors" or not FundSector.query.filter_by(fund_id=f.id, sector_id=sector_id).first():
            raise ApiError("Ce secteur n'est pas concerné par cette caisse")
    st = finance.fund_stats(f)
    if amount > st["available"]:
        raise ApiError(f"Solde insuffisant ({int(st['available'])} FCFA disponibles)")
    e = Expense(fund_id=f.id, sector_id=sector_id, amount=amount, reason=reason, spent_at=to_utc(d.get("spent_at")),
                responsible=d.get("responsible"), created_by=g.user.id)
    db.session.add(e)
    db.session.flush()
    audit(g.user, "expense_create", "expense", e.id, new={"fund": f.id, "sector": sector_id, "amount": amount, "reason": reason})
    db.session.commit()
    return jsonify(serialize(e)), 201


@bp.post("/expenses/<int:eid>/receipt")
@require("expenses.write")
def expenses_receipt(eid):
    e = db.session.get(Expense, eid) or (_ for _ in ()).throw(ApiError("Dépense introuvable", 404))
    f = get_fund_or_404(g.user, e.fund_id)
    if not flows_allowed(g.user, f):
        raise ApiError("Dépense introuvable", 404)
    sf = save_image(request.files.get("file"), "receipt", 1600, g.user, allow_pdf=True)
    db.session.add(sf)
    db.session.flush()
    e.receipt_file_id = sf.id
    audit(g.user, "expense_receipt", "expense", e.id, new={"file": sf.id})
    db.session.commit()
    return jsonify(serialize(e))


@bp.post("/expenses/<int:eid>/cancel")
@require("expenses.write")
def expenses_cancel(eid):
    e = _cancel(Expense, eid, "expense", "expense_cancel")
    db.session.commit()
    return jsonify(serialize(e))


# ---------- retraits / fonds confiés ----------
def transfer_dict(t):
    js = TransferJustification.query.filter_by(transfer_id=t.id).order_by(TransferJustification.occurred_at).all()
    spent = sum((j.amount for j in js if j.kind == "expense"), 0)
    ret = sum((j.amount for j in js if j.kind == "return"), 0)
    left = t.amount - spent - ret
    state = "cancelled" if t.status == "cancelled" else ("justified" if left == 0 else "partial" if spent + ret > 0 else "unjustified")
    return {**serialize(t), "spent": spent, "returned": ret, "remaining": left, "state": state,
            "justifications": [serialize(j) for j in js]}


@bp.get("/transfers")
@require()
def transfers_list():
    out = []
    for t in FundTransfer.query.order_by(FundTransfer.transferred_at.desc()).limit(500):
        f = db.session.get(Fund, t.fund_id)
        if fund_visible(g.user, f) and flows_allowed(g.user, f) and (not request.args.get("fund_id") or f.id == int(request.args["fund_id"])):
            out.append({**transfer_dict(t), "fund_name": f.name})
    return jsonify(out)


@bp.post("/transfers")
@require("transfers.write")
def transfers_create():
    d = request.get_json(silent=True) or {}
    f = get_fund_or_404(g.user, int(d.get("fund_id") or 0))
    if not flows_allowed(g.user, f):
        raise ApiError("Caisse introuvable", 404)
    if not str(d.get("beneficiary", "")).strip() or not str(d.get("reason", "")).strip():
        raise ApiError("Bénéficiaire et motif obligatoires")
    amount = D(d.get("amount"))
    st = finance.fund_stats(f)
    if amount > st["available"]:
        raise ApiError(f"Solde insuffisant ({int(st['available'])} FCFA disponibles)")
    t = FundTransfer(fund_id=f.id, amount=amount, beneficiary=d["beneficiary"].strip(), reason=d["reason"].strip(),
                     transferred_at=to_utc(d.get("transferred_at")), created_by=g.user.id)
    db.session.add(t)
    db.session.flush()
    audit(g.user, "transfer_create", "transfer", t.id, new={"fund": f.id, "amount": amount, "beneficiary": t.beneficiary})
    db.session.commit()
    return jsonify(transfer_dict(t)), 201


@bp.post("/transfers/<int:tid>/justifications")
@require("transfers.write")
def transfers_justify(tid):
    t = db.session.get(FundTransfer, tid) or (_ for _ in ()).throw(ApiError("Retrait introuvable", 404))
    f = get_fund_or_404(g.user, t.fund_id)
    if not flows_allowed(g.user, f) or t.status != "active":
        raise ApiError("Retrait introuvable ou annulé", 404)
    d = request.get_json(silent=True) or {}
    if d.get("kind") not in ("expense", "return"):
        raise ApiError("Type invalide (expense ou return)")
    amount = D(d.get("amount"))
    cur = transfer_dict(t)
    if amount > cur["remaining"]:
        raise ApiError(f"Montant supérieur au solde non justifié ({int(cur['remaining'])} FCFA)")
    j = TransferJustification(transfer_id=t.id, kind=d["kind"], amount=amount, reason=d.get("reason"),
                              occurred_at=to_utc(d.get("occurred_at")), created_by=g.user.id)
    db.session.add(j)
    db.session.flush()
    audit(g.user, "transfer_return" if d["kind"] == "return" else "transfer_justify", "transfer", t.id,
          new={"kind": d["kind"], "amount": amount, "reason": d.get("reason")})
    db.session.commit()
    return jsonify(transfer_dict(t)), 201


@bp.post("/transfers/<int:tid>/cancel")
@require("transfers.write")
def transfers_cancel(tid):
    t = db.session.get(FundTransfer, tid)
    if t and TransferJustification.query.filter_by(transfer_id=t.id).first():
        raise ApiError("Ce retrait a déjà des justifications : corrigez-les d'abord auprès de l'administrateur")
    t = _cancel(FundTransfer, tid, "transfer", "transfer_cancel")
    db.session.commit()
    return jsonify(transfer_dict(t))


# ---------- suppression définitive de pièces (administrateur, motif obligatoire, instantané conservé dans l'audit) ----------
def _del_reason():
    r = str((request.get_json(silent=True) or {}).get("reason", "")).strip()
    if len(r) < 5:
        raise ApiError("Un motif (5 caractères minimum) est obligatoire pour une suppression définitive")
    return r


def _get_or_404(model, oid, label):
    o = db.session.get(model, oid)
    if not o:
        raise ApiError(f"{label} introuvable", 404)
    return o


@bp.delete("/payments/<int:pid>")
@require("records.delete")
def payments_delete(pid):
    p = _get_or_404(Payment, pid, "Versement")
    reason = _del_reason()
    allocs = [serialize(a) for a in PaymentAllocation.query.filter_by(payment_id=p.id)]
    snap = {**serialize(p), "allocations": allocs}
    PaymentAllocation.query.filter_by(payment_id=p.id).delete(synchronize_session=False)
    db.session.delete(p)
    audit(g.user, "payment_delete", "payment", pid, old=snap, reason=reason)
    db.session.commit()
    return jsonify({"deleted": pid})


@bp.delete("/expenses/<int:eid>")
@require("records.delete")
def expenses_delete(eid):
    e = _get_or_404(Expense, eid, "Dépense")
    reason = _del_reason()
    snap, fid = serialize(e), e.receipt_file_id
    db.session.delete(e)
    db.session.flush()
    if fid:
        StoredFile.query.filter_by(id=fid).delete(synchronize_session=False)
    audit(g.user, "expense_delete", "expense", eid, old=snap, reason=reason)
    db.session.commit()
    return jsonify({"deleted": eid})


@bp.delete("/expenses/<int:eid>/receipt")
@require("records.delete")
def expenses_receipt_delete(eid):
    e = _get_or_404(Expense, eid, "Dépense")
    reason = _del_reason()
    fid, e.receipt_file_id = e.receipt_file_id, None
    db.session.flush()
    if fid:
        StoredFile.query.filter_by(id=fid).delete(synchronize_session=False)
    audit(g.user, "expense_receipt_delete", "expense", eid, old={"file": fid}, reason=reason)
    db.session.commit()
    return jsonify(serialize(e))


@bp.delete("/transfers/<int:tid>")
@require("records.delete")
def transfers_delete(tid):
    t = _get_or_404(FundTransfer, tid, "Retrait")
    reason = _del_reason()
    snap = transfer_dict(t)
    TransferJustification.query.filter_by(transfer_id=t.id).delete(synchronize_session=False)
    db.session.delete(t)
    audit(g.user, "transfer_delete", "transfer", tid, old=snap, reason=reason)
    db.session.commit()
    return jsonify({"deleted": tid})


@bp.delete("/transfers/<int:tid>/justifications/<int:jid>")
@require("records.delete")
def justification_delete(tid, jid):
    j = _get_or_404(TransferJustification, jid, "Justification")
    if j.transfer_id != tid:
        raise ApiError("Justification introuvable", 404)
    reason = _del_reason()
    snap = serialize(j)
    db.session.delete(j)
    audit(g.user, "justification_delete", "transfer", tid, old=snap, reason=reason)
    db.session.commit()
    return jsonify({"deleted": jid})


# ---------- caisses par secteur : contributions de chaque secteur ----------
def _sector_fund(fid):
    f = get_fund_or_404(g.user, fid)
    if f.scope != "sectors":
        raise ApiError("Cette caisse n'est pas une caisse par secteur", 400)
    return f


def _sector_rows(f, only=None):
    q = (db.session.query(Sector).join(FundSector, FundSector.sector_id == Sector.id).filter(FundSector.fund_id == f.id))
    if only:
        q = q.filter(Sector.id == only)
    flows = flows_allowed(g.user, f)
    return [finance.sector_statement(f, s, flows=flows) for s in q.order_by(Sector.name)]


@bp.get("/funds/<int:fid>/sectors")
@require()
def funds_sectors(fid):
    return jsonify(_sector_rows(_sector_fund(fid)))


@bp.get("/funds/<int:fid>/sectors/<int:sid>/statement")
@require()
def funds_sector_statement(fid, sid):
    """Relevé complet d'un secteur : mois par mois, contributions avec cumul, dépenses et solde du secteur."""
    f = _sector_fund(fid)
    rows = _sector_rows(f, only=sid)
    if not rows:
        raise ApiError("Secteur non concerné par cette caisse", 404)
    return jsonify(rows[0])


@bp.post("/funds/<int:fid>/sectors")
@require("funds.write")
def funds_add_sectors(fid):
    f = _sector_fund(fid)
    d = request.get_json(silent=True) or {}
    existing = {r[0] for r in db.session.query(FundSector.sector_id).filter_by(fund_id=f.id)}
    new_ids = finance.select_sectors(d.get("selection") or {"sector_ids": d.get("sector_ids")}) - existing
    tot = D(d["total_amount"]) if d.get("total_amount") else None
    for sid in new_ids:
        db.session.add(FundSector(fund_id=f.id, sector_id=sid, total_amount=tot))
    audit(g.user, "fund_sectors_add", "fund", f.id, new={"sectors": sorted(new_ids)})
    db.session.commit()
    return jsonify({"added": len(new_ids)})


@bp.patch("/funds/<int:fid>/sectors/<int:sid>")
@require("funds.write")
def funds_sector_total(fid, sid):
    f = _sector_fund(fid)
    fs = FundSector.query.filter_by(fund_id=f.id, sector_id=sid).first() or (_ for _ in ()).throw(ApiError("Secteur non concerné", 404))
    new = D((request.get_json(silent=True) or {}).get("total_amount"), "Total attendu")
    paid = finance.sector_statement(f, db.session.get(Sector, sid))["total_paid"]
    if new < paid:
        raise ApiError(f"Le total ne peut pas être inférieur à ce qui est déjà versé ({int(paid)} FCFA)")
    old = fs.total_amount
    fs.total_amount = new
    audit(g.user, "sector_total_update", "fund", f.id, old={"sector": sid, "total": old}, new={"sector": sid, "total": new})
    db.session.commit()
    return jsonify({"total_amount": new})


def _spay_dict(p, names, sectors):
    return {**serialize(p), "sector_name": sectors.get(p.sector_id), "created_by_name": names.get(p.created_by)}


@bp.get("/sector-payments")
@require()
def sector_payments_list():
    a = request.args
    q = SectorPayment.query
    for k, col in (("fund_id", SectorPayment.fund_id), ("sector_id", SectorPayment.sector_id)):
        if a.get(k):
            q = q.filter(col == int(a[k]))
    if a.get("status"):
        q = q.filter(SectorPayment.status == a["status"])
    q = _range(q, SectorPayment.paid_at)
    names, sectors, funds = _names(), {s.id: s.name for s in Sector.query}, {f.id: f for f in Fund.query}
    return jsonify([{**_spay_dict(p, names, sectors), "fund_name": funds[p.fund_id].name}
                    for p in q.order_by(SectorPayment.paid_at.desc()).limit(500) if fund_visible(g.user, funds[p.fund_id])])


@bp.post("/sector-payments")
@require("payments.write")
def sector_payments_create():
    d = request.get_json(silent=True) or {}
    f = _sector_fund(int(d.get("fund_id") or 0))
    sector = db.session.get(Sector, int(d.get("sector_id") or 0)) or (_ for _ in ()).throw(ApiError("Secteur introuvable", 404))
    fs = FundSector.query.filter_by(fund_id=f.id, sector_id=sector.id).with_for_update().first()
    if not fs:
        raise ApiError("Ce secteur n'est pas concerné par cette caisse")
    amount = D(d.get("amount"))
    paid_at = to_utc_paid(d.get("paid_at"))
    dates = [x for x, _, _ in finance.schedule(f)]
    if d.get("period_date"):
        period = parse_date(d["period_date"], "Période")
        if period not in dates:
            raise ApiError("Période inconnue pour cette caisse")
    else:
        period = finance.period_for(f, from_utc_date(paid_at))
    st = finance.sector_statement(f, sector)
    if st["total_expected"] > 0 and amount > st["remaining"]:
        raise ApiError(f"Montant supérieur au reliquat du secteur ({int(st['remaining'])} FCFA). "
                       "Pour une contribution plus élevée, l'administrateur peut augmenter le total attendu du secteur.")
    p = SectorPayment(fund_id=f.id, sector_id=sector.id, amount=amount, paid_at=paid_at, period_date=period,
                      payer_name=(d.get("payer_name") or "").strip() or None, method=d.get("method"),
                      reference=d.get("reference"), comment=d.get("comment"), created_by=g.user.id)
    db.session.add(p)
    db.session.flush()
    audit(g.user, "sector_payment_create", "sector_payment", p.id,
          new={"fund": f.id, "sector": sector.id, "amount": amount, "paid_at": paid_at, "period": period})
    db.session.commit()
    s2 = finance.sector_statement(f, sector)
    return jsonify({**_spay_dict(p, _names(), {sector.id: sector.name}), "fund_name": f.name,
                    "total_expected": s2["total_expected"], "total_paid": s2["total_paid"], "remaining": s2["remaining"]}), 201


def from_utc_date(dt):
    from .utils import local
    return local(dt).date()


@bp.post("/sector-payments/<int:pid>/cancel")
@require("payments.cancel")
def sector_payments_cancel(pid):
    p = _cancel(SectorPayment, pid, "sector_payment", "sector_payment_cancel")
    db.session.commit()
    return jsonify(serialize(p))


@bp.delete("/sector-payments/<int:pid>")
@require("records.delete")
def sector_payments_delete(pid):
    p = _get_or_404(SectorPayment, pid, "Contribution")
    reason = _del_reason()
    snap = serialize(p)
    db.session.delete(p)
    audit(g.user, "sector_payment_delete", "sector_payment", pid, old=snap, reason=reason)
    db.session.commit()
    return jsonify({"deleted": pid})
