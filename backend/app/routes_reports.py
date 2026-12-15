import csv
import hashlib
import zipfile
from datetime import date, datetime, time as dtime
from io import BytesIO, StringIO

from flask import Response, g, jsonify, request
from openpyxl import Workbook

from .api import bp
from .auth import flows_allowed, fund_visible, get_fund_or_404, get_member_or_404, members_query, require, sex_scope
from .models import (AuditLog, BackupLog, Expense, Fund, FundMember, FundSector, FundTransfer, Member, Payment, Sector,
                     SectorPayment, User, db, utcnow)
from .services import backup as backup_svc
from .services import finance, pdf
from .utils import (ApiError, MONTHS_FR, audit, fmt_date, fmt_dt, fmt_money, local, parse_date, serialize, slug, to_utc)

STATUS_FR = {"paid": "Payé", "partial": "Partiellement payé", "unpaid": "Impayé", "pending": "En attente", "free": "Contribution libre"}


def _check_size(blob, what):
    """Sur Vercel, une réponse > 4,5 Mo est refusée par la plateforme : message clair plutôt qu'une erreur obscure."""
    from flask import current_app
    if current_app.config.get("SERVERLESS") and len(blob) > current_app.config["MAX_RESPONSE_BYTES"]:
        raise ApiError(f"{what} ({len(blob) // 1024} Ko) dépasse la limite de téléchargement de l'hébergement (4,5 Mo). "
                       "Utilisez la sauvegarde en ligne de commande depuis votre PC (voir le guide de maintenance).", 413)


def _pdf_response(blob, name):
    return Response(blob, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _period():
    a = request.args
    df = parse_date(a.get("date_from"), required=False)
    dt = parse_date(a.get("date_to"), required=False)
    f = datetime.combine(df, dtime.min) if df else None
    t = datetime.combine(dt, dtime.max) if dt else None
    label = "Situation à ce jour" if not (df or dt) else f"Période : {fmt_date(df) if df else '…'} au {fmt_date(dt) if dt else '…'}"
    suffix = f"{MONTHS_FR[df.month - 1].upper()}_{df.year}" if df else f"{MONTHS_FR[date.today().month - 1].upper()}_{date.today().year}"
    return f, t, label, suffix


def _fund_rows(user, funds, flows=True):
    rows = []
    for f in funds:
        s = finance.fund_stats(f, sex=sex_scope(user), include_flows=flows and flows_allowed(user, f))
        rows.append(s)
    return rows


def general_pdf(user, f, t, label):
    funds = [x for x in Fund.query.order_by(Fund.name) if fund_visible(user, x)]
    sts = _fund_rows(user, funds)
    mq = members_query(user)
    blocks = [("h", "Membres"), ("p", f"Total : {mq.count()} — Hommes : {mq.filter(Member.sex == 'H').count()} — "
                                      f"Femmes : {mq.filter(Member.sex == 'F').count()} — Secteurs actifs : {Sector.query.filter_by(is_active=True).count()}"),
              ("h", "Situation générale des caisses")]
    rows = [[s["name"], fmt_money(s["expected"]), fmt_money(s["collected"]), fmt_money(s["remaining"]),
             fmt_money(s.get("expenses_definitive", 0)), fmt_money(s.get("transfers", 0)),
             fmt_money(s.get("unjustified", 0)), fmt_money(s.get("available", 0)), f"{s['rate']} %"] for s in sts]
    tot = lambda k: fmt_money(sum((s.get(k, 0) for s in sts), 0))
    blocks.append(("table", ["Caisse", "Attendu", "Encaissé", "Reste", "Dépenses déf.", "Transferts", "Non justifié", "Solde", "Taux"],
                   rows, {"weights": [2.2, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, 1.3, .8],
                          "total": ["TOTAL", tot("expected"), tot("collected"), tot("remaining"), tot("expenses_definitive"),
                                    tot("transfers"), tot("unjustified"), tot("available"), ""]}))
    if f or t:
        prow = []
        for x in funds:
            if flows_allowed(user, x):
                fl = finance.fund_flows(x, f, t)
                prow.append([x.name, fmt_money(fl["collected"]), fmt_money(fl["expenses_direct"]), fmt_money(fl["transfers"]),
                             fmt_money(fl["expenses_from_transfers"]), fmt_money(fl["returns"])])
        blocks += [("h", "Mouvements de la période"),
                   ("table", ["Caisse", "Encaissements", "Dépenses directes", "Transferts", "Dépenses sur fonds confiés", "Retours"], prow)]
    blocks.append(("p", "Les dépenses payées avec des fonds déjà retirés ne sont pas déduites deux fois : "
                        "solde = encaissements − dépenses directes − transferts + retours."))
    return pdf.build_report("Rapport financier général", label, blocks, landscape_mode=True)


def sector_fund_pdf(user, fund, f, t, label, sector_id=None):
    flows = flows_allowed(user, fund)
    st = finance.fund_stats(fund, sector_id=sector_id, include_flows=flows and not sector_id)
    q = db.session.query(Sector).join(FundSector, FundSector.sector_id == Sector.id).filter(FundSector.fund_id == fund.id)
    if sector_id:
        q = q.filter(Sector.id == sector_id)
    stmts = [finance.sector_statement(fund, s, flows=flows) for s in q.order_by(Sector.name)]
    if sector_id and stmts:  # relevé d'UN secteur : sa situation, ses dépenses et son solde
        x = stmts[0]
        rows_ind = [["Secteur", x["sector"]["name"]], ["Montant attendu", fmt_money(x["total_expected"]) if x["total_expected"] else "Contribution libre"],
                    ["Total versé depuis le début", fmt_money(x["total_paid"])],
                    ["Reste à verser (reliquat)", fmt_money(x["remaining"]) if x["total_expected"] else "-"],
                    ["Taux de réalisation", f"{x['rate']} %" if x["total_expected"] else "-"]]
        if flows:
            rows_ind += [["Dépenses faites pour ce secteur", fmt_money(x["expenses_total"])],
                         ["Solde du secteur (versé − dépenses)", fmt_money(x["balance"])]]
    else:
        rows_ind = [["Secteurs concernés", st["members_total"]], ["Montant attendu", fmt_money(st["expected"])],
                    ["Montant encaissé", fmt_money(st["collected"])], ["Reste à collecter", fmt_money(st["remaining"])],
                    ["Taux de réalisation", f"{st['rate']} %"]]
        if "available" in st:
            rows_ind += [["Dépenses directes", fmt_money(st["expenses_direct"])], ["Transferts (fonds confiés)", fmt_money(st["transfers"])],
                         ["Fonds non justifiés", fmt_money(st["unjustified"])], ["Solde disponible", fmt_money(st["available"])]]
    blocks = [("h", f"Caisse par secteur : {fund.name}"), ("table", ["Indicateur", "Valeur"], rows_ind, {"weights": [3, 2]})]
    if not sector_id:
        blocks += [("h", "Situation par secteur"), ("table", ["Secteur", "Attendu", "Versé", "Reste", "Taux", "Statut"],
                   [[x["sector"]["name"], fmt_money(x["total_expected"]), fmt_money(x["total_paid"]), fmt_money(x["remaining"]),
                     f"{x['rate']} %", STATUS_FR[x["status"]]] for x in stmts], {"weights": [2.4, 1.4, 1.4, 1.4, 1, 1.6]})]
    elif stmts:  # historique mois par mois du secteur
        x = stmts[0]
        blocks += [("h", "Historique mois par mois" if fund.frequency == "monthly" else "Historique période par période"),
                   ("table", ["Période", "Date", "Objectif cumulé", "Versé dans la période", "Cumul versé", "Écart"],
                    [[r["label"], fmt_date(r["date"]), fmt_money(r["target"]) if x["total_expected"] else "-", fmt_money(r["paid_period"]),
                      fmt_money(r["paid"]), ((("+" if r["gap"] >= 0 else "−") + fmt_money(abs(r["gap"]))) if x["total_expected"] else "-")]
                     for r in x["reference"]],
                    {"weights": [1.6, 1.2, 1.4, 1.5, 1.4, 1.2],
                     "total": ["TOTAL", "", fmt_money(x["total_expected"]) if x["total_expected"] else "-",
                               fmt_money(sum((r["paid_period"] for r in x["reference"]), 0)), fmt_money(x["total_paid"]), ""]})]
    names = {u.id: u.full_name for u in User.query}
    sectors = {s.id: s.name for s in Sector.query}
    pq = SectorPayment.query.filter_by(fund_id=fund.id, status="active")
    if sector_id:
        pq = pq.filter_by(sector_id=sector_id)
    if f:
        pq = pq.filter(SectorPayment.paid_at >= f)
    if t:
        pq = pq.filter(SectorPayment.paid_at <= t)
    labels = {d: lb for d, lb, _ in finance.schedule(fund)}
    plist = pq.order_by(SectorPayment.paid_at).all()
    if sector_id and stmts:  # avec le cumul versé et le reste à verser après chaque contribution
        led = {p["id"]: p for p in stmts[0]["payments"]}
        blocks += [("h", "Contributions du secteur (date et heure précises)"),
                   ("table", ["Date et heure", "Période", "Montant", "Cumul versé", "Reste à verser", "Remis par", "Enregistré par"],
                    [[fmt_dt(p.paid_at), labels.get(p.period_date, ""), fmt_money(p.amount), fmt_money(led[p.id]["cumul"]),
                      fmt_money(led[p.id]["remaining_after"]) if led[p.id]["remaining_after"] is not None else "-",
                      p.payer_name or "", f"{names.get(p.created_by, '')} le {fmt_dt(p.created_at)}"] for p in plist],
                    {"weights": [1.5, 1.3, 1.1, 1.2, 1.2, 1.3, 2.1],
                     "total": ["TOTAL", "", fmt_money(sum((p.amount for p in plist), 0)), "", "", "", ""]})]
    else:
        blocks += [("h", "Contributions des secteurs (date et heure précises)"),
                   ("table", ["Date et heure", "Secteur", "Période", "Montant", "Remis par", "Enregistré par"],
                    [[fmt_dt(p.paid_at), sectors.get(p.sector_id), labels.get(p.period_date, ""), fmt_money(p.amount),
                      p.payer_name or "", f"{names.get(p.created_by, '')} le {fmt_dt(p.created_at)}"] for p in plist],
                    {"weights": [1.5, 1.6, 1.4, 1.2, 1.4, 2.2]})]
    if flows and sector_id and stmts:
        ex = [e for e in stmts[0]["expenses"] if e["status"] == "active"
              and (not f or e["spent_at"] >= f) and (not t or e["spent_at"] <= t)]
        blocks += [("h", "Dépenses faites pour ce secteur"),
                   ("table", ["Date", "Motif", "Responsable", "Montant"],
                    [[fmt_dt(e["spent_at"]), e["reason"], e["responsible"] or "", fmt_money(e["amount"])] for e in ex],
                    {"weights": [1.6, 3, 1.8, 1.3], "total": ["TOTAL", "", "", fmt_money(sum((e["amount"] for e in ex), 0))]})]
    elif flows:
        ex = Expense.query.filter_by(fund_id=fund.id, status="active").order_by(Expense.spent_at).all()
        tr = FundTransfer.query.filter_by(fund_id=fund.id, status="active").order_by(FundTransfer.transferred_at).all()
        blocks += [("h", "Dépenses"), ("table", ["Date", "Secteur", "Motif", "Responsable", "Montant"],
                                       [[fmt_dt(e.spent_at), sectors.get(e.sector_id, "Caisse (général)"), e.reason, e.responsible or "", fmt_money(e.amount)] for e in ex],
                                       {"weights": [1.5, 1.6, 2.6, 1.6, 1.2]}),
                   ("h", "Retraits / transferts"), ("table", ["Date", "Bénéficiaire", "Motif", "Montant"],
                                                    [[fmt_dt(x.transferred_at), x.beneficiary, x.reason, fmt_money(x.amount)] for x in tr])]
    title = "Rapport par secteur" if sector_id else "Rapport de caisse"
    return pdf.build_report(f"{title} — {fund.name}", label, blocks, landscape_mode=True)


def fund_pdf(user, fund, f, t, label, sector_id=None):
    if fund.scope == "sectors":
        return sector_fund_pdf(user, fund, f, t, label, sector_id)
    sx = sex_scope(user)
    st = finance.fund_stats(fund, sex=sx, sector_id=sector_id, include_flows=flows_allowed(user, fund) and not sector_id)
    blocks = [("h", f"Caisse : {fund.name}"),
              ("table", ["Indicateur", "Valeur"], [
                  ["Membres concernés", st["members_total"]], ["Montant attendu", fmt_money(st["expected"])],
                  ["Montant encaissé", fmt_money(st["collected"])], ["Impayés / reste à collecter", fmt_money(st["remaining"])],
                  ["Taux de réalisation", f"{st['rate']} %"],
                  ["Membres soldés / partiels / impayés / en attente",
                   f"{st['members_paid']} / {st['members_partial']} / {st['members_unpaid']} / {st['members_pending']}"]]
                  + ([["Dépenses directes", fmt_money(st["expenses_direct"])], ["Transferts (fonds confiés)", fmt_money(st["transfers"])],
                      ["Dépenses sur fonds confiés", fmt_money(st["expenses_from_transfers"])], ["Fonds rendus", fmt_money(st["returns"])],
                      ["Fonds non justifiés", fmt_money(st["unjustified"])], ["Solde disponible", fmt_money(st["available"])]]
                     if "available" in st else []), {"weights": [3, 2]})]
    q = db.session.query(Member).join(FundMember, FundMember.member_id == Member.id).filter(FundMember.fund_id == fund.id)
    if sx:
        q = q.filter(Member.sex == sx)
    if sector_id:
        q = q.filter(Member.sector_id == sector_id)
    rows, by_sector = [], {}
    for m in q.order_by(Member.last_name, Member.first_name):
        s = finance.member_statement(fund, m)
        stt = "paid" if s["total_expected"] and s["total_paid"] >= s["total_expected"] else "partial" if s["total_paid"] > 0 else (
            "unpaid" if any(r["status"] == "unpaid" for r in s["rows"]) else "pending")
        sname = m.sector.name if m.sector else "Sans secteur"
        acc = by_sector.setdefault(sname, {"n": 0, "expected": 0, "paid": 0})
        acc["n"] += 1
        acc["expected"] += s["total_expected"]
        acc["paid"] += s["total_paid"]
        rows.append((sname, [m.number, f"{m.last_name} {m.first_name}", sname, fmt_money(s["total_expected"]),
                             fmt_money(s["total_paid"]), fmt_money(s["remaining"]), STATUS_FR[stt]]))
    rows = [r for _, r in sorted(rows, key=lambda x: x[0].lower())]  # regroupés par secteur, puis par nom
    # Totaux pour chaque secteur (caisse individuelle : on additionne les versements de ses membres)
    srows = []
    for sname in sorted(by_sector, key=str.lower):
        a = by_sector[sname]
        rest = max(a["expected"] - a["paid"], 0)
        srows.append([sname, a["n"], fmt_money(a["expected"]), fmt_money(a["paid"]), fmt_money(rest),
                      f"{round(float(a['paid'] / a['expected'] * 100), 1) if a['expected'] else 0.0} %"])
    te, tp = sum((a["expected"] for a in by_sector.values()), 0), sum((a["paid"] for a in by_sector.values()), 0)
    blocks += [("h", "Total par secteur"),
               ("table", ["Secteur", "Membres", "Attendu", "Versé", "Reste", "Taux"], srows,
                {"weights": [2.4, 1, 1.4, 1.4, 1.4, 1],
                 "total": ["TOTAL", sum(a["n"] for a in by_sector.values()), fmt_money(te), fmt_money(tp),
                           fmt_money(max(te - tp, 0)), f"{round(float(tp / te * 100), 1) if te else 0.0} %"]}),
               ("h", "Situation par membre"),
               ("table", ["N°", "Membre", "Secteur", "Attendu", "Payé", "Reste", "Statut"], rows,
                {"weights": [1.4, 2.4, 1.4, 1.2, 1.2, 1.2, 1.4]})]
    if flows_allowed(user, fund) and not sector_id:
        pays = Payment.query.filter_by(fund_id=fund.id, status="active")
        if f:
            pays = pays.filter(Payment.paid_at >= f)
        if t:
            pays = pays.filter(Payment.paid_at <= t)
        blocks += [("h", "Versements"), ("table", ["Date", "Membre", "Montant", "Mode"],
                   [[fmt_dt(p.paid_at), (lambda m: f"{m.last_name} {m.first_name}")(db.session.get(Member, p.member_id)), fmt_money(p.amount), p.method or ""]
                    for p in pays.order_by(Payment.paid_at) if sx is None or db.session.get(Member, p.member_id).sex == sx])]
        ex = Expense.query.filter_by(fund_id=fund.id, status="active").order_by(Expense.spent_at).all()
        tr = FundTransfer.query.filter_by(fund_id=fund.id, status="active").order_by(FundTransfer.transferred_at).all()
        blocks += [("h", "Dépenses"), ("table", ["Date", "Motif", "Responsable", "Montant"],
                                       [[fmt_dt(e.spent_at), e.reason, e.responsible or "", fmt_money(e.amount)] for e in ex]),
                   ("h", "Retraits / transferts"), ("table", ["Date", "Bénéficiaire", "Motif", "Montant"],
                                                    [[fmt_dt(x.transferred_at), x.beneficiary, x.reason, fmt_money(x.amount)] for x in tr])]
    title = "Rapport par secteur" if sector_id else "Rapport de caisse"
    return pdf.build_report(f"{title} — {fund.name}", label, blocks, landscape_mode=True)


@bp.get("/reports/general")
@require("reports.read")
def report_general():
    f, t, label, suffix = _period()
    audit(g.user, "report_general", "report")
    db.session.commit()
    return _pdf_response(general_pdf(g.user, f, t, label), f"RAPPORT_GENERAL_{suffix}.pdf")


@bp.get("/reports/fund/<int:fid>")
@require("reports.read")
def report_fund(fid):
    fund = get_fund_or_404(g.user, fid)
    f, t, label, suffix = _period()
    return _pdf_response(fund_pdf(g.user, fund, f, t, label), f"RAPPORT_CAISSE_{slug(fund.name)}_{suffix}.pdf")


@bp.get("/reports/sector/<int:sid>")
@require("reports.read")
def report_sector(sid):
    s = db.session.get(Sector, sid) or (_ for _ in ()).throw(ApiError("Secteur introuvable", 404))
    fund = get_fund_or_404(g.user, int(request.args.get("fund_id") or 0))
    f, t, label, suffix = _period()
    return _pdf_response(fund_pdf(g.user, fund, f, t, f"{label} — Secteur {s.name}", sector_id=sid),
                         f"RAPPORT_SECTEUR_{slug(s.name)}_{slug(fund.name)}_{suffix}.pdf")


@bp.get("/reports/member/<int:mid>/fund/<int:fid>")
@require("reports.read")
def report_member(mid, fid):
    m = get_member_or_404(g.user, mid)
    fund = get_fund_or_404(g.user, fid)
    if not FundMember.query.filter_by(fund_id=fund.id, member_id=m.id).first():
        raise ApiError("Ce membre n'est pas concerné par cette caisse", 404)
    s = finance.member_statement(fund, m)
    blocks = [("h", "Identité"), ("table", ["N° membre", "Nom et prénom", "Secteur", "Catégorie"],
                                  [[m.number, f"{m.last_name} {m.first_name}", m.sector.name if m.sector else "-", "Homme" if m.sex == "H" else "Femme"]]),
              ("h", f"Synthèse — caisse : {fund.name}"),
              ("table", ["Indicateur", "Valeur"],
               [["Total à cotiser (objectif)", fmt_money(s["total_expected"])], ["Total versé depuis le début de la caisse", fmt_money(s["total_paid"])],
                ["Reliquat (reste à verser)", fmt_money(s["remaining"])], ["Taux de réalisation", f"{s['rate']} %"]],
               {"weights": [3, 2]}),
              ("h", "Détail par échéance"),
              ("table", ["Échéance", "Date limite", "Attendu", "Payé", "Reste", "Statut", "Versements (date et heure)"],
               [[r["label"], fmt_date(r["due_date"]), fmt_money(r["expected"]), fmt_money(r["paid"]), fmt_money(r["remaining"]),
                 STATUS_FR[r["status"]], "<br/>".join(f"{fmt_dt(p['paid_at'])} : {fmt_money(p['amount'])}" for p in r["payments"])] for r in s["rows"]],
               {"weights": [1.4, 1.1, 1.1, 1.1, 1.1, 1.3, 2.6],
                "total": ["TOTAL", "", fmt_money(s["total_expected"]), fmt_money(s["total_paid"]), fmt_money(s["remaining"]), f"{s['rate']} %", ""]})]
    act = [p for p in s["payments"] if p["status"] == "active"]
    ledger_blocks = [("h", "Historique chronologique des versements"),
               ("table", ["Date et heure", "Montant versé", "Mode / référence", "Cumul versé", "Reste à verser"],
                [[fmt_dt(p["paid_at"]), fmt_money(p["amount"]), " ".join(x for x in (p["method"], p["reference"]) if x) or "-",
                  fmt_money(p["cumul"]), fmt_money(p["remaining_after"])] for p in act],
                {"weights": [1.8, 1.4, 2, 1.4, 1.4],
                 "total": ["TOTAL VERSÉ", fmt_money(s["total_paid"]), "", fmt_money(s["total_paid"]), fmt_money(s["remaining"])]})]
    pos = next(i for i, b in enumerate(blocks) if b[0] == "h" and b[1] == "Détail par échéance")
    blocks[pos:pos] = ledger_blocks  # l'historique chronologique vient avant le détail par échéance
    if s["mode"] == "flexible":
        blocks += [("p", "Cotisation à rythme libre : aucun versement n'est obligatoire à chaque période ; le membre cotise "
                         "progressivement jusqu'au total attendu. Le tableau ci-dessous est un repère indicatif."),
                   ("table", ["Période", "Date", "Objectif cumulé (indicatif)", "Versé à cette date", "Écart"],
                    [[r["label"], fmt_date(r["date"]), fmt_money(r["target"]), fmt_money(r["paid"]),
                      ("+" if r["gap"] >= 0 else "−") + fmt_money(abs(r["gap"]))] for r in s["reference"]])]
    audit(g.user, "report_member", "member", m.id, new={"fund": fund.id})
    db.session.commit()
    return _pdf_response(pdf.build_report("Relevé individuel", f"Établi le {fmt_dt(utcnow())}", blocks, True),
                         f"RELEVE_{m.number}_{slug(fund.name)}.pdf")


# ---------- reçus de versement ----------
def _receipt_pdf(number, rows, status, note=None):
    blocks = [("table", ["Rubrique", "Détail"], rows, {"weights": [1.4, 3]})]
    if status == "cancelled":
        blocks.insert(0, ("p", "<b>VERSEMENT ANNULÉ</b> — ce reçu n'a plus de valeur."))
    if note:
        blocks.append(("p", note))
    return pdf.build_report(f"Reçu de versement n° {number}", f"Édité le {fmt_dt(utcnow())}", blocks)


@bp.get("/payments/<int:pid>/receipt")
@require("reports.read")
def payment_receipt(pid):
    p = db.session.get(Payment, pid) or (_ for _ in ()).throw(ApiError("Versement introuvable", 404))
    m = get_member_or_404(g.user, p.member_id)
    fund = get_fund_or_404(g.user, p.fund_id)
    s = finance.member_statement(fund, m)
    by = db.session.get(User, p.created_by)
    num = f"P-{p.id:06d}"
    rows = [["Membre", f"{m.last_name} {m.first_name} ({m.number})"], ["Secteur", m.sector.name if m.sector else "-"],
            ["Caisse", fund.name], ["Montant versé", fmt_money(p.amount)], ["Date et heure du versement", fmt_dt(p.paid_at)],
            ["Mode de paiement", p.method or "-"], ["Référence", p.reference or "-"],
            ["Enregistré par", f"{by.full_name if by else '-'} le {fmt_dt(p.created_at)}"],
            ["Total déjà versé dans cette caisse", fmt_money(s["total_paid"])], ["Reste à verser", fmt_money(s["remaining"])]]
    audit(g.user, "receipt_download", "payment", p.id)
    db.session.commit()
    return _pdf_response(_receipt_pdf(num, rows, p.status), f"RECU_{num}_{m.number}.pdf")


@bp.get("/sector-payments/<int:pid>/receipt")
@require("reports.read")
def sector_payment_receipt(pid):
    p = db.session.get(SectorPayment, pid) or (_ for _ in ()).throw(ApiError("Contribution introuvable", 404))
    fund = get_fund_or_404(g.user, p.fund_id)
    sector = db.session.get(Sector, p.sector_id)
    s = finance.sector_statement(fund, sector)
    by = db.session.get(User, p.created_by)
    labels = {d: lb for d, lb, _ in finance.schedule(fund)}
    num = f"S-{p.id:06d}"
    rows = [["Secteur", sector.name], ["Caisse", fund.name], ["Période", labels.get(p.period_date, "")],
            ["Montant versé", fmt_money(p.amount)], ["Date et heure du versement", fmt_dt(p.paid_at)],
            ["Remis par", p.payer_name or "-"], ["Mode de paiement", p.method or "-"], ["Référence", p.reference or "-"],
            ["Enregistré par", f"{by.full_name if by else '-'} le {fmt_dt(p.created_at)}"],
            ["Total déjà versé par le secteur", fmt_money(s["total_paid"])],
            ["Reste à verser", fmt_money(s["remaining"]) if s["total_expected"] else "Contribution libre"]]
    audit(g.user, "receipt_download", "sector_payment", p.id)
    db.session.commit()
    return _pdf_response(_receipt_pdf(num, rows, p.status), f"RECU_{num}_{slug(sector.name)}.pdf")


# ---------- exports ----------
def _dataset(user, kind):
    if kind == "members":
        head = ["Numéro", "Nom", "Prénom", "Téléphone", "Sexe", "Secteur", "Adhésion", "Statut"]
        rows = [[m.number, m.last_name, m.first_name, m.phone or "", m.sex, m.sector.name if m.sector else "", fmt_date(m.joined_on),
                 "Actif" if m.is_active else "Inactif"] for m in members_query(user).order_by(Member.number)]
    elif kind == "payments":
        head = ["ID", "Date et heure du versement", "Caisse", "Numéro membre", "Membre", "Montant", "Mode", "Référence", "Statut", "Motif annulation", "Enregistré le", "Enregistré par"]
        rows = []
        for p in Payment.query.order_by(Payment.paid_at):
            fnd, m = db.session.get(Fund, p.fund_id), db.session.get(Member, p.member_id)
            if fund_visible(user, fnd) and (sex_scope(user) is None or m.sex == sex_scope(user)):
                rows.append([p.id, fmt_dt(p.paid_at), fnd.name, m.number, f"{m.last_name} {m.first_name}", p.amount, p.method or "",
                             p.reference or "", p.status, p.cancel_reason or "", fmt_dt(p.created_at),
                             (db.session.get(User, p.created_by).full_name if p.created_by else "")])
    elif kind == "sector_payments":
        head = ["ID", "Date et heure", "Caisse", "Secteur", "Période", "Montant", "Remis par", "Mode", "Référence",
                "Enregistré le", "Enregistré par", "Statut", "Motif annulation"]
        rows = []
        names, sectors = {u.id: u.full_name for u in User.query}, {s.id: s.name for s in Sector.query}
        for p in SectorPayment.query.order_by(SectorPayment.paid_at):
            fnd = db.session.get(Fund, p.fund_id)
            if fund_visible(user, fnd):
                rows.append([p.id, fmt_dt(p.paid_at), fnd.name, sectors.get(p.sector_id), fmt_date(p.period_date), p.amount,
                             p.payer_name or "", p.method or "", p.reference or "", fmt_dt(p.created_at), names.get(p.created_by, ""),
                             p.status, p.cancel_reason or ""])
    elif kind in ("expenses", "transfers"):
        M = Expense if kind == "expenses" else FundTransfer
        head = ["ID", "Date", "Caisse", "Montant", "Motif", "Responsable/Bénéficiaire", "Statut"] + (["Secteur"] if kind == "expenses" else [])
        rows = []
        sec_names = {x.id: x.name for x in Sector.query}
        for e in M.query.order_by(M.id):
            fnd = db.session.get(Fund, e.fund_id)
            if fund_visible(user, fnd) and flows_allowed(user, fnd):
                rows.append([e.id, fmt_dt(getattr(e, "spent_at", None) or e.transferred_at), fnd.name, e.amount, e.reason,
                             getattr(e, "responsible", None) or getattr(e, "beneficiary", ""), e.status]
                            + ([sec_names.get(e.sector_id, "")] if kind == "expenses" else []))
    else:
        raise ApiError("Type d'export inconnu", 404)
    return head, rows


def _file(head, rows, fmt, name):
    if fmt == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.append(head)
        for r in rows:
            ws.append([float(c) if hasattr(c, "quantize") else c for c in r])
        buf = BytesIO()
        wb.save(buf)
        return buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{name}.xlsx"
    out = StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(head)
    w.writerows(rows)
    return out.getvalue().encode("utf-8-sig"), "text/csv", f"{name}.csv"


@bp.get("/exports/<kind>")
@require("reports.read")
def export(kind):
    head, rows = _dataset(g.user, kind)
    data, mime, name = _file(head, rows, "xlsx" if request.args.get("format") == "xlsx" else "csv", f"EXPORT_{kind.upper()}")
    audit(g.user, "export", "export", new={"kind": kind, "rows": len(rows)})
    db.session.commit()
    return Response(data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- audit ----------
@bp.get("/audit")
@require("audit.read")
def audit_list():
    q = AuditLog.query
    if request.args.get("action"):
        q = q.filter(AuditLog.action == request.args["action"])
    if request.args.get("object_type"):
        q = q.filter(AuditLog.object_type == request.args["object_type"])
    return jsonify([serialize(a) for a in q.order_by(AuditLog.id.desc()).limit(min(int(request.args.get("limit", 200)), 1000))])


# ---------- sauvegardes et archives ----------
@bp.get("/backups")
@require("backups.manage")
def backups_list():
    return jsonify([serialize(b) for b in BackupLog.query.order_by(BackupLog.id.desc()).limit(100)])


@bp.post("/backups")
@require("backups.manage")
def backups_run():
    try:
        blob, manifest = backup_svc.make_backup()
        backup_svc.verify_backup(blob)  # relecture immédiate : une sauvegarde non vérifiée n'est pas fiable
        _check_size(blob, "La sauvegarde")
        name = f"SAUVEGARDE_DAHIRA_{local(utcnow()).strftime('%Y%m%d_%H%M%S')}.zip"
        db.session.add(BackupLog(kind="full", status="success", filename=name, size=len(blob),
                                 sha256=hashlib.sha256(blob).hexdigest(), details=str(manifest["tables"]), user_id=g.user.id))
        audit(g.user, "backup_run", "backup", new={"filename": name, "size": len(blob)})
        db.session.commit()
        return Response(blob, mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})
    except ApiError as exc:
        db.session.rollback()
        db.session.add(BackupLog(kind="full", status="error", details=exc.message[:500], user_id=g.user.id))
        db.session.commit()
        raise
    except Exception as exc:  # noqa
        db.session.rollback()
        db.session.add(BackupLog(kind="full", status="error", details=str(exc)[:500], user_id=g.user.id))
        db.session.commit()
        raise ApiError("Échec de la sauvegarde : " + str(exc)[:200], 500)


@bp.post("/backups/verify")
@require("backups.manage")
def backups_verify():
    file = request.files.get("file")
    if not file:
        raise ApiError("Fichier manquant")
    try:
        manifest = backup_svc.verify_backup(file.read())
        status, det = "success", str(manifest["tables"])
    except Exception as exc:  # noqa
        status, det = "error", str(exc)[:300]
    db.session.add(BackupLog(kind="verify", status=status, filename=file.filename, details=det, user_id=g.user.id))
    db.session.commit()
    if status == "error":
        raise ApiError("Sauvegarde invalide : " + det)
    return jsonify({"ok": True, "tables": manifest["tables"], "created_at": manifest["created_at"]})


@bp.get("/archives/<int:year>/<int:month>")
@require("backups.manage")
def archives(year, month):
    if not 1 <= month <= 12:
        raise ApiError("Mois invalide")
    f = datetime(year, month, 1)
    t = datetime.combine(date(year + (month == 12), month % 12 + 1, 1), dtime.min)
    label = f"Archive de {MONTHS_FR[month - 1]} {year}"
    base = f"ARCHIVES_DAHIRA/{year}/{MONTHS_FR[month - 1].upper().replace('É', 'E').replace('Û', 'U')}"
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{base}/RAPPORT_GENERAL.pdf", general_pdf(g.user, f, t, label))
        for fund in Fund.query.order_by(Fund.name):
            z.writestr(f"{base}/RAPPORT_CAISSE_{slug(fund.name)}.pdf", fund_pdf(g.user, fund, f, t, label))
        for kind in ("members", "payments", "sector_payments", "expenses", "transfers"):
            head, rows = _dataset(g.user, kind)
            data, _, name = _file(head, rows, "csv", kind.upper())
            z.writestr(f"{base}/{name}", data)
    _check_size(buf.getvalue(), "L'archive")
    db.session.add(BackupLog(kind="archive", status="success", filename=f"ARCHIVE_{year}_{month:02d}.zip", size=buf.tell(), user_id=g.user.id))
    audit(g.user, "archive_download", "backup", new={"year": year, "month": month})
    db.session.commit()
    return Response(buf.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="ARCHIVES_DAHIRA_{year}_{month:02d}.zip"'})
