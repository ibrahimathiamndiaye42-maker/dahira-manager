"""Génération PDF (ReportLab) : cartes de membres et rapports, avec logo officiel."""
from html import escape
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..models import StoredFile, db, utcnow
from ..utils import fmt_date, fmt_dt, get_settings


def _logo(settings):
    fid = settings.get("logo_file_id")
    f = db.session.get(StoredFile, int(fid)) if fid else None
    return ImageReader(BytesIO(f.data)) if f else None


def _photo(member):
    f = db.session.get(StoredFile, member.photo_file_id) if member.photo_file_id else None
    return ImageReader(BytesIO(f.data)) if f else None


def _signature(member):
    fid = getattr(member, "signature_file_id", None)
    f = db.session.get(StoredFile, fid) if fid else None
    return ImageReader(BytesIO(f.data)) if f else None


def _fit(c, text, font, size, max_w):
    """Réduit la taille de police pour que le texte tienne dans max_w (jamais en dessous de 4,5 pt)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    while size > 4.5 and stringWidth(text, font, size) > max_w:
        size -= 0.25
    c.setFont(font, size)


CARD_LAYOUT = 3  # 1 = ancien modèle recto seul ; 2 = recto-verso ; 3 = recto-verso avec signature du membre en image


def build_card(member):
    """Carte recto-verso au format CR80 (85,6 × 54 mm), sans QR code.
    Page 1 (recto) : logo de l'association. Page 2 (verso) : informations du membre."""
    s = get_settings()
    prim, sec = colors.HexColor(s["primary_color"]), colors.HexColor(s["secondary_color"])
    W, H = 85.6 * mm, 54 * mm
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Carte {member.number}")
    logo = _logo(s)
    name = s["association_name"]

    # ---------- RECTO : logo ----------
    c.setFillColor(prim)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setStrokeColor(sec)
    c.setLineWidth(0.8)
    c.roundRect(2.5 * mm, 2.5 * mm, W - 5 * mm, H - 5 * mm, 2 * mm, stroke=1, fill=0)
    c.setFillColor(colors.white)
    c.circle(W / 2, H / 2 + 7.5 * mm, 14 * mm, stroke=0, fill=1)
    if logo:
        c.drawImage(logo, W / 2 - 11.5 * mm, H / 2 + 7.5 * mm - 11.5 * mm, 23 * mm, 23 * mm, preserveAspectRatio=True, anchor="c", mask="auto")
    else:
        c.setFillColor(prim)
        c.setFont("Helvetica-Bold", 22)
        c.drawCentredString(W / 2, H / 2 + 5 * mm, "".join(w[0] for w in name.split()[:2]).upper() or "D")
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10 if len(name) < 28 else 8)
    c.drawCentredString(W / 2, 14 * mm, name[:46])
    if s["section_name"]:
        c.setFont("Helvetica", 7)
        c.drawCentredString(W / 2, 10.5 * mm, s["section_name"][:60])
    c.setFillColor(sec)
    c.setFont("Helvetica-Bold", 7)
    c.drawCentredString(W / 2, 6 * mm, "CARTE DE MEMBRE")
    c.showPage()

    # ---------- VERSO : informations ----------
    c.setFillColor(prim)
    c.rect(0, H - 9 * mm, W, 9 * mm, stroke=0, fill=1)
    c.setFillColor(sec)
    c.rect(0, H - 10 * mm, W, 1 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(4 * mm, H - 6 * mm, "CARTE DE MEMBRE")
    c.setFont("Helvetica", 6.5)
    c.drawRightString(W - 4 * mm, H - 6 * mm, name[:40])
    px, py, pw, ph = 4 * mm, 11 * mm, 22 * mm, 28 * mm
    ph_img = _photo(member)
    if ph_img:
        c.drawImage(ph_img, px, py, pw, ph, preserveAspectRatio=True, anchor="c", mask="auto")
    else:
        c.setFillColor(colors.HexColor("#EEF1EF"))
        c.rect(px, py, pw, ph, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#7B8782"))
        c.setFont("Helvetica", 6)
        c.drawCentredString(px + pw / 2, py + ph / 2, "PHOTO")
    c.setStrokeColor(colors.HexColor("#9AA5A0"))
    c.setLineWidth(0.5)
    c.rect(px, py, pw, ph, stroke=1, fill=0)
    tx = 30 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(tx, H - 15.5 * mm, member.last_name.upper()[:24])
    c.setFont("Helvetica", 8.5)
    c.drawString(tx, H - 20 * mm, member.first_name[:28])
    c.setFillColor(prim)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(tx, H - 26 * mm, member.number)
    c.setFont("Helvetica-Bold", 6.5)
    c.setFillColor(prim if member.is_active else colors.HexColor("#9B2C2C"))
    c.drawRightString(W - 4 * mm, H - 26 * mm, "STATUT : " + ("ACTIF" if member.is_active else "INACTIF"))
    c.setFillColor(colors.black)
    lines = [f"Secteur : {member.sector.name if member.sector else '-'}",
             f"Catégorie : {'Homme' if member.sex == 'H' else 'Femme'}",
             f"Adhésion : {fmt_date(member.joined_on)}"]
    if member.phone:
        lines.append(f"Tél. : {member.phone}")
    for i, t in enumerate(lines):
        y = H - (30 + 3.7 * i) * mm
        # les lignes basses laissent la place au cadre de signature à droite
        _fit(c, t[:42], "Helvetica", 7, (W - 4 * mm - tx) if i == 0 else 25 * mm)
        c.drawString(tx, y, t[:42])

    # cadre de signature (en bas à droite) : signature du membre importée en image, sinon cadre vide à signer
    sx, sy, sw, sh = W - 28.6 * mm, 5 * mm, 24.6 * mm, 13 * mm
    c.setStrokeColor(colors.HexColor("#9AA5A0"))
    c.setLineWidth(0.5)
    c.roundRect(sx, sy, sw, sh, 1 * mm, stroke=1, fill=0)
    c.setFillColor(colors.HexColor("#555555"))
    c.setFont("Helvetica", 4.5)
    c.drawCentredString(sx + sw / 2, sy + sh - 2.6 * mm, "Signature du titulaire")
    sig = _signature(member)
    if sig:
        c.drawImage(sig, sx + 1.5 * mm, sy + 1 * mm, sw - 3 * mm, sh - 4.4 * mm, preserveAspectRatio=True, anchor="c", mask="auto")

    # coordonnées de l'association (bas de carte)
    c.setFillColor(colors.HexColor("#555555"))
    contact = " · ".join(x for x in [s["phone"], s["address"], s["footer_text"]] if x)
    if contact:
        _fit(c, contact, "Helvetica", 5, W - 8 * mm)
        c.drawCentredString(W / 2, 2.4 * mm, contact)
    c.showPage()
    c.save()
    return buf.getvalue()


def money(n):
    from ..utils import fmt_money
    return fmt_money(n)


def _safe(x):
    """Texte venant des données (noms, secteurs, motifs…) : on échappe &, < et > pour que ReportLab ne les prenne pas
    pour du balisage, en conservant seulement <b>, </b> et <br/> que le code ajoute lui-même."""
    t = escape(str(x), quote=False)
    for tag in ("b", "/b", "br/"):
        t = t.replace(f"&lt;{tag}&gt;", f"<{tag}>")
    return t


def build_report(title, period, blocks, landscape_mode=False):
    """blocks : ('h', texte) | ('p', texte) | ('table', entêtes, lignes, {'weights': [...], 'total': ligne})."""
    s = get_settings()
    prim = colors.HexColor(s["primary_color"])
    sec = colors.HexColor(s["secondary_color"])
    size = landscape(A4) if landscape_mode else A4
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=36 * mm, bottomMargin=16 * mm, title=title, author=s["association_name"])
    logo, generated = _logo(s), fmt_dt(utcnow())

    def decorate(c, d):
        w, h = size
        c.saveState()
        if logo:
            c.drawImage(logo, 15 * mm, h - 28 * mm, 20 * mm, 20 * mm, preserveAspectRatio=True, mask="auto")
        c.setFillColor(prim)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(40 * mm if logo else 15 * mm, h - 17 * mm, s["association_name"])
        c.setFillColor(colors.HexColor("#555555"))
        c.setFont("Helvetica", 9)
        sub = " · ".join(x for x in [s["section_name"], s["phone"], s["address"]] if x)
        c.drawString(40 * mm if logo else 15 * mm, h - 23 * mm, sub[:110])
        c.setStrokeColor(sec)
        c.setLineWidth(1.5)
        c.line(15 * mm, h - 30 * mm, w - 15 * mm, h - 30 * mm)
        c.setFont("Helvetica", 8)
        c.drawString(15 * mm, 9 * mm, f"Généré le {generated} (Africa/Dakar)" + (f" - {s['footer_text']}" if s["footer_text"] else ""))
        c.drawRightString(w - 15 * mm, 9 * mm, f"Page {d.page}")
        c.restoreState()

    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=prim, fontSize=16, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=prim, fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9)
    cell = ParagraphStyle("c", parent=ss["BodyText"], fontSize=8, leading=10)
    cellb = ParagraphStyle("cb", parent=cell, fontName="Helvetica-Bold")
    story = [Paragraph(_safe(title), h1), Paragraph(_safe(period), body), Spacer(1, 4 * mm)]
    avail = size[0] - 30 * mm
    for b in blocks:
        if b[0] == "h":
            story.append(CondPageBreak(38 * mm))  # évite un titre seul en bas de page, sans laisser de grand vide
            story.append(Paragraph(_safe(b[1]), h2))
        elif b[0] == "p":
            story.append(Paragraph(_safe(b[1]), body))
        elif b[0] == "table":
            _, head, rows, opt = (b + ({},))[:4] if len(b) == 3 else b
            weights = opt.get("weights") or [1] * len(head)
            widths = [avail * w / sum(weights) for w in weights]
            data = [[Paragraph(f"<b>{_safe(h)}</b>", ParagraphStyle("th", parent=cell, textColor=colors.white)) for h in head]]
            data += [[Paragraph(_safe(x), cell) for x in r] for r in rows]
            if opt.get("total"):
                data.append([Paragraph(_safe(x), cellb) for x in opt["total"]])
            t = Table(data, colWidths=widths, repeatRows=1)
            style = [("BACKGROUND", (0, 0), (-1, 0), prim), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D1CD")),
                     ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6F5")])]
            if opt.get("total"):
                style.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E3EAE6")))
            t.setStyle(TableStyle(style))
            story += [t, Spacer(1, 3 * mm)]
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buf.getvalue()
