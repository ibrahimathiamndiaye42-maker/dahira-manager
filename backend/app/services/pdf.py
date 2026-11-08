"""Génération PDF (ReportLab) : cartes de membres et rapports, avec logo officiel."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..models import StoredFile, db, utcnow
from ..utils import fmt_date, fmt_dt, get_settings


def _logo(settings):
    fid = settings.get("logo_file_id")
    f = db.session.get(StoredFile, int(fid)) if fid else None
    return ImageReader(BytesIO(f.data)) if f else None


def _photo(member):
    f = db.session.get(StoredFile, member.photo_file_id) if member.photo_file_id else None
    return ImageReader(BytesIO(f.data)) if f else None


CARD_LAYOUT = 2  # 1 = ancien modèle recto seul ; 2 = recto-verso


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
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 7)
    lines = [f"Secteur : {member.sector.name if member.sector else '-'}",
             f"Catégorie : {'Homme' if member.sex == 'H' else 'Femme'}",
             f"Adhésion : {fmt_date(member.joined_on)}"]
    if member.phone:
        lines.append(f"Tél. : {member.phone}")
    for i, t in enumerate(lines):
        c.drawString(tx, H - (30.5 + 4 * i) * mm, t[:42])
    c.setFont("Helvetica-Bold", 6.5)
    c.setFillColor(prim if member.is_active else colors.HexColor("#9B2C2C"))
    c.drawRightString(W - 4 * mm, 3.2 * mm, "STATUT : " + ("ACTIF" if member.is_active else "INACTIF"))
    # contact + signature
    c.setFillColor(colors.HexColor("#555555"))
    c.setFont("Helvetica", 5.5)
    contact = " · ".join(x for x in [s["phone"], s["address"]] if x)
    if contact:
        c.drawString(4 * mm, 6.5 * mm, contact[:70])
    if s["footer_text"]:
        c.drawString(4 * mm, 3.8 * mm, s["footer_text"][:70])
    c.setStrokeColor(colors.HexColor("#9AA5A0"))
    c.rect(W - 28 * mm, 8 * mm, 24 * mm, 9 * mm, stroke=1, fill=0)
    c.setFont("Helvetica", 5)
    c.drawCentredString(W - 16 * mm, 9 * mm, "Signature / cachet")
    c.showPage()
    c.save()
    return buf.getvalue()


def money(n):
    from ..utils import fmt_money
    return fmt_money(n)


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
    story = [Paragraph(title, h1), Paragraph(period, body), Spacer(1, 4 * mm)]
    avail = size[0] - 30 * mm
    for b in blocks:
        if b[0] == "h":
            story.append(Paragraph(b[1], h2))
        elif b[0] == "p":
            story.append(Paragraph(b[1], body))
        elif b[0] == "table":
            _, head, rows, opt = (b + ({},))[:4] if len(b) == 3 else b
            weights = opt.get("weights") or [1] * len(head)
            widths = [avail * w / sum(weights) for w in weights]
            data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle("th", parent=cell, textColor=colors.white)) for h in head]]
            data += [[Paragraph(str(x), cell) for x in r] for r in rows]
            if opt.get("total"):
                data.append([Paragraph(str(x), cellb) for x in opt["total"]])
            t = Table(data, colWidths=widths, repeatRows=1)
            style = [("BACKGROUND", (0, 0), (-1, 0), prim), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D1CD")),
                     ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6F5")])]
            if opt.get("total"):
                style.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E3EAE6")))
            t.setStyle(TableStyle(style))
            story += [t, Spacer(1, 3 * mm)]
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buf.getvalue()
