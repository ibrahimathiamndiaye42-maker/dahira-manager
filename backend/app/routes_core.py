import re
import zipfile
from io import BytesIO

from flask import Response, g, jsonify, request, send_file
from flask_jwt_extended import create_access_token
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

from .api import bp
from .auth import ROLES, ALL_PERMS, get_member_or_404, members_query, perms_of, require, sex_scope
from .models import (AssociationSetting, Counter, Fund, FundMember, Installment, Member, MemberCard, Payment,
                     PaymentAllocation, Sector, StoredFile, User, UserPermission, db, utcnow)
from .services import finance, pdf
from .utils import (ApiError, SETTING_KEYS, audit, get_settings, parse_date, serialize)

# ---------- authentification ----------
def user_dict(u):
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role,
            "is_active": u.is_active, "permissions": sorted(perms_of(u)), "sex_scope": sex_scope(u)}


@bp.post("/auth/login")
def login():
    from datetime import timedelta
    from .models import AuditLog
    from .utils import client_ip
    data = request.get_json(silent=True) or {}
    uname = str(data.get("username", "")).strip().lower()[:60]
    ip = client_ip()
    # Limiteur stocké en base (le journal d'audit) : fonctionne même si plusieurs instances servent l'application.
    since = utcnow() - timedelta(minutes=5)
    recent = AuditLog.query.filter(AuditLog.action == "login_failed", AuditLog.username == uname,
                                   AuditLog.ip == ip, AuditLog.created_at >= since).count()
    if recent >= 5:
        raise ApiError("Trop de tentatives. Réessayez dans 5 minutes.", 429)
    user = User.query.filter(User.username == uname).first()
    if not user or not user.is_active or not check_password_hash(user.password_hash, str(data.get("password", ""))):
        db.session.add(AuditLog(action="login_failed", object_type="user", username=uname, ip=ip))
        db.session.commit()
        raise ApiError("Identifiants incorrects", 401)
    return jsonify({"token": create_access_token(identity=str(user.id)), "user": user_dict(user)})


@bp.get("/auth/me")
@require()
def me():
    return jsonify(user_dict(g.user))


@bp.post("/auth/change-password")
@require()
def change_password():
    d = request.get_json(silent=True) or {}
    if not check_password_hash(g.user.password_hash, str(d.get("old_password", ""))):
        raise ApiError("Ancien mot de passe incorrect", 400)
    _check_password(d.get("new_password"))
    g.user.password_hash = generate_password_hash(d["new_password"])
    audit(g.user, "password_change", "user", g.user.id)
    db.session.commit()
    return jsonify({"ok": True})


def _check_password(p):
    if not p or len(str(p)) < 8:
        raise ApiError("Le mot de passe doit contenir au moins 8 caractères")


# ---------- utilisateurs ----------
@bp.get("/users")
@require("users.manage")
def users_list():
    return jsonify([user_dict(u) for u in User.query.order_by(User.username)])


@bp.post("/users")
@require("users.manage")
def users_create():
    d = request.get_json(silent=True) or {}
    uname = str(d.get("username", "")).strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", uname):
        raise ApiError("Identifiant invalide (3 à 40 caractères : lettres, chiffres, . _ -)")
    if d.get("role") not in ROLES:
        raise ApiError("Rôle invalide")
    if not str(d.get("full_name", "")).strip():
        raise ApiError("Nom complet obligatoire")
    _check_password(d.get("password"))
    if User.query.filter_by(username=uname).first():
        raise ApiError("Identifiant déjà utilisé", 409)
    u = User(username=uname, full_name=d["full_name"].strip(), role=d["role"],
             password_hash=generate_password_hash(d["password"]))
    db.session.add(u)
    db.session.flush()
    audit(g.user, "user_create", "user", u.id, new={"username": uname, "role": u.role})
    db.session.commit()
    return jsonify(user_dict(u)), 201


@bp.patch("/users/<int:uid>")
@require("users.manage")
def users_update(uid):
    u = db.session.get(User, uid) or (_ for _ in ()).throw(ApiError("Utilisateur introuvable", 404))
    d = request.get_json(silent=True) or {}
    old = {"role": u.role, "is_active": u.is_active, "overrides": {o.code: o.granted for o in u.overrides}}
    if "is_active" in d:
        if u.id == g.user.id and not d["is_active"]:
            raise ApiError("Vous ne pouvez pas désactiver votre propre compte")
        u.is_active = bool(d["is_active"])
    if "role" in d:
        if d["role"] not in ROLES:
            raise ApiError("Rôle invalide")
        u.role = d["role"]
    if d.get("password"):
        _check_password(d["password"])
        u.password_hash = generate_password_hash(d["password"])
    if "permissions" in d:  # {code: true|false|null}
        for code, val in (d["permissions"] or {}).items():
            if code not in ALL_PERMS:
                raise ApiError(f"Permission inconnue : {code}")
            cur = next((o for o in u.overrides if o.code == code), None)
            if val is None and cur:
                u.overrides.remove(cur)
            elif val is not None:
                if cur:
                    cur.granted = bool(val)
                else:
                    u.overrides.append(UserPermission(code=code, granted=bool(val)))
    audit(g.user, "user_update", "user", u.id, old=old,
          new={"role": u.role, "is_active": u.is_active, "overrides": {o.code: o.granted for o in u.overrides}})
    db.session.commit()
    return jsonify(user_dict(u))


# ---------- fichiers ----------
def save_image(file, kind, max_px, user, allow_pdf=False):
    if not file:
        raise ApiError("Fichier manquant")
    raw = file.read()
    if not raw or len(raw) > 4 * 1024 * 1024:
        raise ApiError("Fichier vide ou trop volumineux (max 4 Mo)")
    if allow_pdf and raw[:5] == b"%PDF-":
        return StoredFile(kind=kind, filename=(file.filename or "justificatif.pdf")[:200], mimetype="application/pdf",
                          size=len(raw), data=raw, created_by=user.id)
    try:
        img = Image.open(BytesIO(raw))
        fmt = img.format
        img.verify()
        img = Image.open(BytesIO(raw))
    except (UnidentifiedImageError, OSError):
        raise ApiError("Image invalide")
    if fmt not in ("JPEG", "PNG"):
        raise ApiError("Formats acceptés : JPG, JPEG, PNG")
    img.thumbnail((max_px, max_px))
    out = BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(out, "JPEG", quality=88)
    else:
        img.save(out, "PNG")
    data = out.getvalue()
    return StoredFile(kind=kind, filename=(file.filename or kind)[:200], size=len(data), data=data, created_by=user.id,
                      mimetype="image/jpeg" if fmt == "JPEG" else "image/png")


def save_signature(file, user):
    """Signature importée (photo ou scan sur papier blanc) : le fond clair devient transparent, l'image est
    recadrée sur le tracé et réduite ; elle s'imprime proprement sur la carte, quel que soit le fond."""
    if not file:
        raise ApiError("Fichier manquant")
    raw = file.read()
    if not raw or len(raw) > 4 * 1024 * 1024:
        raise ApiError("Fichier vide ou trop volumineux (max 4 Mo)")
    try:
        img = Image.open(BytesIO(raw))
        fmt = img.format
        img.verify()
        img = Image.open(BytesIO(raw))
    except (UnidentifiedImageError, OSError):
        raise ApiError("Image invalide")
    if fmt not in ("JPEG", "PNG"):
        raise ApiError("Formats acceptés : JPG, JPEG, PNG")
    img = img.convert("RGBA")
    img.thumbnail((1200, 1200))
    fond = Image.new("RGB", img.size, (255, 255, 255))
    fond.paste(img, mask=img.split()[3])  # une signature PNG déjà transparente est posée sur du blanc
    lum = fond.convert("L")
    alpha = lum.point(lambda v: 255 if v <= 140 else (0 if v >= 225 else int(255 * (225 - v) / 85)))
    box = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
    if not box:
        raise ApiError("Aucune signature détectée : signez à l'encre foncée sur une feuille blanche, bien éclairée")
    m = 12
    box = (max(0, box[0] - m), max(0, box[1] - m), min(img.width, box[2] + m), min(img.height, box[3] + m))
    out_img = fond.convert("RGBA")
    out_img.putalpha(alpha)
    out_img = out_img.crop(box)
    out_img.thumbnail((700, 280))
    out = BytesIO()
    out_img.save(out, "PNG", optimize=True)
    data = out.getvalue()
    return StoredFile(kind="signature", filename="signature.png", mimetype="image/png", size=len(data), data=data,
                      created_by=user.id)


@bp.get("/files/<int:fid>")
@require()
def file_get(fid):
    f = db.session.get(StoredFile, fid) or (_ for _ in ()).throw(ApiError("Fichier introuvable", 404))
    if f.kind in ("photo", "signature", "card"):  # visible seulement pour un utilisateur autorisé à voir ce membre
        m = Member.query.filter_by(photo_file_id=f.id).first()
        if f.kind == "signature":
            m = Member.query.filter_by(signature_file_id=f.id).first()
        if f.kind == "card":
            mc = MemberCard.query.filter_by(file_id=f.id).first()
            m = db.session.get(Member, mc.member_id) if mc else None
        if m and sex_scope(g.user) and m.sex != sex_scope(g.user):
            raise ApiError("Fichier introuvable", 404)
    if f.kind == "receipt":
        from .models import Expense
        from .auth import flows_allowed, fund_visible
        e = Expense.query.filter_by(receipt_file_id=f.id).first()
        if e:
            fund = db.session.get(Fund, e.fund_id)
            if not (fund_visible(g.user, fund) and flows_allowed(g.user, fund)):
                raise ApiError("Fichier introuvable", 404)
    return send_file(BytesIO(f.data), mimetype=f.mimetype, download_name=f.filename)


@bp.get("/public/logo")
def public_logo():
    fid = get_settings().get("logo_file_id")
    f = db.session.get(StoredFile, int(fid)) if fid else None
    if not f:
        raise ApiError("Aucun logo", 404)
    return send_file(BytesIO(f.data), mimetype=f.mimetype)


# ---------- paramètres ----------
@bp.get("/settings")
@require()
def settings_get():
    return jsonify(get_settings())


@bp.put("/settings")
@require("settings.manage")
def settings_put():
    d = request.get_json(silent=True) or {}
    old = get_settings()
    for k, v in d.items():
        if k not in SETTING_KEYS or k == "logo_file_id":
            continue
        v = str(v or "").strip()
        if k.endswith("_color") and not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
            raise ApiError("Couleur invalide (format #RRGGBB)")
        row = db.session.get(AssociationSetting, k) or AssociationSetting(key=k)
        row.value = v
        db.session.add(row)
    audit(g.user, "settings_update", "settings", old={k: old[k] for k in d if k in old}, new=d)
    db.session.commit()
    return jsonify(get_settings())


def _set_logo(fid):
    row = db.session.get(AssociationSetting, "logo_file_id") or AssociationSetting(key="logo_file_id")
    row.value = str(fid) if fid else ""
    db.session.add(row)


@bp.post("/settings/logo")
@require("settings.manage")
def logo_upload():
    f = save_image(request.files.get("file"), "logo", 800, g.user)
    db.session.add(f)
    db.session.flush()
    old = get_settings().get("logo_file_id")
    _set_logo(f.id)  # les anciens fichiers (et PDF archivés) ne sont jamais modifiés
    audit(g.user, "logo_update", "settings", old={"logo_file_id": old}, new={"logo_file_id": f.id})
    db.session.commit()
    return jsonify({"logo_file_id": f.id})


@bp.delete("/settings/logo")
@require("settings.manage")
def logo_delete():
    audit(g.user, "logo_delete", "settings", old={"logo_file_id": get_settings().get("logo_file_id")})
    _set_logo(None)
    db.session.commit()
    return jsonify({"ok": True})


# ---------- secteurs ----------
@bp.get("/sectors")
@require()
def sectors_list():
    return jsonify([serialize(s) for s in Sector.query.order_by(Sector.name)])


@bp.post("/sectors")
@require("funds.write")
def sectors_create():
    name = str((request.get_json(silent=True) or {}).get("name", "")).strip()
    if not name:
        raise ApiError("Nom du secteur obligatoire")
    if Sector.query.filter(db.func.lower(Sector.name) == name.lower()).first():
        raise ApiError("Ce secteur existe déjà", 409)
    s = Sector(name=name)
    db.session.add(s)
    db.session.flush()
    audit(g.user, "sector_create", "sector", s.id, new={"name": name})
    db.session.commit()
    return jsonify(serialize(s)), 201


@bp.patch("/sectors/<int:sid>")
@require("funds.write")
def sectors_update(sid):
    s = db.session.get(Sector, sid) or (_ for _ in ()).throw(ApiError("Secteur introuvable", 404))
    d = request.get_json(silent=True) or {}
    old = serialize(s)
    if d.get("name"):
        s.name = d["name"].strip()
    if "is_active" in d:
        s.is_active = bool(d["is_active"])
    audit(g.user, "sector_update", "sector", s.id, old=old, new=serialize(s))
    db.session.commit()
    return jsonify(serialize(s))


@bp.get("/sectors/<int:sid>/stats")
@require("reports.read")
def sectors_stats(sid):
    from .auth import flows_allowed, fund_visible
    s = db.session.get(Sector, sid) or (_ for _ in ()).throw(ApiError("Secteur introuvable", 404))
    sx = sex_scope(g.user)
    out = []
    for f in Fund.query.order_by(Fund.name):
        if fund_visible(g.user, f) and (not request.args.get("fund_id") or f.id == int(request.args["fund_id"])):
            st = finance.fund_stats(f, sex=sx, sector_id=sid, include_flows=False)
            if st["members_total"]:
                out.append(st)
    return jsonify({"sector": serialize(s), "members": members_query(g.user).filter_by(sector_id=sid).count(), "funds": out})


# ---------- membres ----------
def member_dict(m):
    d = serialize(m)
    d["sector_name"] = m.sector.name if m.sector else None
    return d


def next_number(year):
    row = db.session.query(Counter).filter_by(key=f"member-{year}").with_for_update().first()
    if not row:
        row = Counter(key=f"member-{year}", value=0)
        db.session.add(row)
    row.value += 1
    db.session.flush()
    return f"DAH-{year}-{row.value:04d}"


def make_card(member, user, reason):
    blob = pdf.build_card(member)
    f = StoredFile(kind="card", filename=f"CARTE_{member.number}.pdf", mimetype="application/pdf",
                   size=len(blob), data=blob, created_by=user.id)
    db.session.add(f)
    db.session.flush()
    c = MemberCard(member_id=member.id, file_id=f.id, generated_by=user.id, reason=reason,
                   layout_version=pdf.CARD_LAYOUT)
    db.session.add(c)
    return f


def latest_card(member, user):
    c = MemberCard.query.filter_by(member_id=member.id).order_by(MemberCard.id.desc()).first()
    if not c:
        return make_card(member, user, "première génération")
    if (c.layout_version or 1) < pdf.CARD_LAYOUT:  # ancien modèle : on génère le nouveau (l'ancien reste archivé)
        return make_card(member, user, "nouveau modèle recto-verso")
    return db.session.get(StoredFile, c.file_id)


def _norm(text):
    """Minuscules sans accents : « Ibrâhima » = « ibrahima »."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "").casefold()) if not unicodedata.combining(c))


@bp.get("/members")
@require("members.read")
def members_list():
    q = members_query(g.user)
    a = request.args
    if a.get("sector_id"):
        q = q.filter(Member.sector_id == int(a["sector_id"]))
    if a.get("sex") in ("H", "F"):
        q = q.filter(Member.sex == a["sex"])
    if a.get("is_active") in ("true", "false"):
        q = q.filter(Member.is_active.is_(a["is_active"] == "true"))
    q = q.order_by(Member.last_name, Member.first_name)
    words = _norm(a.get("q", "")).split()
    if words:
        # Recherche tolérante : tous les mots saisis doivent se trouver (dans n'importe quel ordre) dans
        # « nom prénom numéro », sans tenir compte des majuscules ni des accents. « Fatou Sow » et « Sow Fatou » marchent.
        found = [m for m in q if all(w in _norm(f"{m.last_name} {m.first_name} {m.number}") for w in words)]
        return jsonify([member_dict(m) for m in found[:1000]])
    return jsonify([member_dict(m) for m in q.limit(1000)])


def _member_fields(d, m, partial=False):
    for k in ("last_name", "first_name"):
        if k in d or not partial:
            if not str(d.get(k, "")).strip():
                raise ApiError("Nom et prénom obligatoires")
            setattr(m, k, d[k].strip())
    if "sex" in d or not partial:
        if d.get("sex") not in ("H", "F"):
            raise ApiError("Sexe invalide (H ou F)")
        m.sex = d["sex"]
    if "sector_id" in d:
        if d["sector_id"] and not db.session.get(Sector, d["sector_id"]):
            raise ApiError("Secteur inconnu")
        m.sector_id = d["sector_id"] or None
    for k in ("phone", "notes"):
        if k in d:
            setattr(m, k, (d[k] or "").strip() or None)
    if "joined_on" in d or not partial:
        m.joined_on = parse_date(d.get("joined_on") or utcnow().date().isoformat(), "Date d'adhésion")


@bp.post("/members")
@require("members.write")
def members_create():
    d = request.get_json(silent=True) or {}
    m = Member(created_by=g.user.id, number="TMP")
    _member_fields(d, m)
    m.number = next_number(m.joined_on.year)
    db.session.add(m)
    db.session.flush()
    make_card(m, g.user, "inscription")
    skipped = []
    funds = finance.auto_enroll(m, skipped=skipped)  # inscrit d'office dans les caisses dont il remplit les critères
    audit(g.user, "member_create", "member", m.id, new={**member_dict(m), "auto_funds": [f.name for f in funds], "auto_skipped": skipped})
    db.session.commit()
    return jsonify({**member_dict(m), "auto_funds": [f.name for f in funds], "auto_skipped": skipped}), 201


@bp.get("/members/<int:mid>")
@require("members.read")
def members_get(mid):
    return jsonify(member_dict(get_member_or_404(g.user, mid)))


@bp.patch("/members/<int:mid>")
@require("members.write")
def members_update(mid):
    m = get_member_or_404(g.user, mid)
    d = request.get_json(silent=True) or {}
    old = member_dict(m)
    old_sex = m.sex
    _member_fields(d, m, partial=True)
    if m.sex != old_sex:
        bad = (db.session.query(Fund.name).join(FundMember, FundMember.fund_id == Fund.id)
               .filter(FundMember.member_id == m.id, Fund.gender_scope != "mixed",
                       Fund.gender_scope != ("men" if m.sex == "H" else "women")).first())
        if bad:
            raise ApiError(f"Impossible de changer la catégorie : le membre participe à la caisse réservée « {bad[0]} ».")
    if "is_active" in d:
        m.is_active = bool(d["is_active"])
    db.session.flush()
    make_card(m, g.user, "modification des informations")
    skipped = []
    funds = finance.auto_enroll(m, skipped=skipped)  # réactivation ou changement de secteur : inscription dans les caisses concernées
    audit(g.user, "member_update", "member", m.id, old=old, new={**member_dict(m), "auto_funds": [f.name for f in funds], "auto_skipped": skipped})
    db.session.commit()
    return jsonify({**member_dict(m), "auto_funds": [f.name for f in funds], "auto_skipped": skipped})


@bp.post("/members/<int:mid>/photo")
@require("members.write")
def members_photo(mid):
    m = get_member_or_404(g.user, mid)
    f = save_image(request.files.get("file"), "photo", 800, g.user)
    db.session.add(f)
    db.session.flush()
    old = m.photo_file_id
    m.photo_file_id = f.id
    db.session.flush()
    make_card(m, g.user, "nouvelle photo")
    audit(g.user, "member_photo", "member", m.id, old={"photo": old}, new={"photo": f.id})
    db.session.commit()
    return jsonify(member_dict(m))


@bp.post("/members/<int:mid>/signature")
@require("members.write")
def members_signature(mid):
    m = get_member_or_404(g.user, mid)
    f = save_signature(request.files.get("file"), g.user)
    db.session.add(f)
    db.session.flush()
    old = m.signature_file_id
    m.signature_file_id = f.id
    db.session.flush()
    if old:  # l'ancienne signature n'est plus utilisée : on ne la garde pas
        StoredFile.query.filter_by(id=old).delete(synchronize_session=False)
    make_card(m, g.user, "nouvelle signature")
    audit(g.user, "member_signature", "member", m.id, old={"signature": old}, new={"signature": f.id})
    db.session.commit()
    return jsonify(member_dict(m))


@bp.delete("/members/<int:mid>/signature")
@require("members.write")
def members_signature_delete(mid):
    m = get_member_or_404(g.user, mid)
    old = m.signature_file_id
    if not old:
        raise ApiError("Ce membre n'a pas de signature enregistrée", 404)
    m.signature_file_id = None
    db.session.flush()
    StoredFile.query.filter_by(id=old).delete(synchronize_session=False)
    make_card(m, g.user, "signature retirée")
    audit(g.user, "member_signature_delete", "member", m.id, old={"signature": old})
    db.session.commit()
    return jsonify(member_dict(m))


@bp.get("/members/<int:mid>/card")
@require("members.read")
def members_card(mid):
    m = get_member_or_404(g.user, mid)
    f = latest_card(m, g.user)
    db.session.commit()
    return send_file(BytesIO(f.data), mimetype="application/pdf", download_name=f.filename)


@bp.post("/members/<int:mid>/card")
@require("members.write")
def members_card_regen(mid):
    m = get_member_or_404(g.user, mid)
    f = make_card(m, g.user, "régénération manuelle")
    audit(g.user, "card_generate", "member", m.id)
    db.session.commit()
    return send_file(BytesIO(f.data), mimetype="application/pdf", download_name=f.filename)


@bp.get("/members/<int:mid>/cards")
@require("members.read")
def members_cards_history(mid):
    m = get_member_or_404(g.user, mid)
    return jsonify([serialize(c) for c in MemberCard.query.filter_by(member_id=m.id).order_by(MemberCard.id.desc())])


@bp.post("/members/cards/batch")
@require("members.read")
def members_cards_batch():
    ids = (request.get_json(silent=True) or {}).get("ids") or []
    if not ids:
        raise ApiError("Aucun membre sélectionné")
    members = members_query(g.user).filter(Member.id.in_(ids)).all()
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for m in members:
            f = latest_card(m, g.user)
            z.writestr(f"CARTE_{m.number}_{m.last_name}.pdf", f.data)
    audit(g.user, "card_batch", "member", new={"count": len(members)})
    db.session.commit()
    return Response(buf.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": "attachment; filename=CARTES_MEMBRES.zip"})


@bp.get("/members/<int:mid>/funds")
@require("members.read")
def members_funds(mid):
    from .auth import fund_visible
    m = get_member_or_404(g.user, mid)
    out = []
    for fm in FundMember.query.filter_by(member_id=m.id).all():
        f = db.session.get(Fund, fm.fund_id)
        if fund_visible(g.user, f):
            s = finance.member_statement(f, m)
            out.append({"fund_id": f.id, "name": f.name, "frequency": f.frequency,
                        **{k: s[k] for k in ("total_expected", "total_paid", "remaining", "rate")}})
    return jsonify(out)


# ---------- suppression définitive d'un membre (administrateur) ----------
def _member_impact(m):
    insts = Installment.query.filter_by(member_id=m.id).all()
    pays = Payment.query.filter_by(member_id=m.id).all()
    active = [p for p in pays if p.status == "active"]
    return {"member": member_dict(m), "funds": FundMember.query.filter_by(member_id=m.id).count(),
            "installments": len(insts), "payments": len(pays), "active_payments": len(active),
            "active_payments_total": sum((p.amount for p in active), 0),
            "cards": MemberCard.query.filter_by(member_id=m.id).count()}


@bp.get("/members/<int:mid>/delete-impact")
@require("members.delete")
def members_delete_impact(mid):
    return jsonify(_member_impact(get_member_or_404(g.user, mid)))


@bp.delete("/members/<int:mid>")
@require("members.delete")
def members_delete(mid):
    m = get_member_or_404(g.user, mid)
    d = request.get_json(silent=True) or {}
    if m.is_active:
        raise ApiError("Désactivez d'abord le membre avant de le supprimer définitivement")
    if str(d.get("confirm_number", "")).strip() != m.number:
        raise ApiError("Saisissez exactement le numéro du membre pour confirmer")
    reason = str(d.get("reason", "")).strip()
    if len(reason) < 5:
        raise ApiError("Un motif (5 caractères minimum) est obligatoire")
    snapshot = _member_impact(m)
    snapshot["payments_detail"] = [serialize(p) for p in Payment.query.filter_by(member_id=m.id)]
    inst_ids = [i.id for i in Installment.query.filter_by(member_id=m.id)]
    pay_ids = [p.id for p in Payment.query.filter_by(member_id=m.id)]
    card_files = [c.file_id for c in MemberCard.query.filter_by(member_id=m.id)]
    photo_id = m.photo_file_id
    signature_id = m.signature_file_id
    q = PaymentAllocation.query
    if inst_ids:
        q.filter(PaymentAllocation.installment_id.in_(inst_ids)).delete(synchronize_session=False)
    if pay_ids:
        q.filter(PaymentAllocation.payment_id.in_(pay_ids)).delete(synchronize_session=False)
    Payment.query.filter_by(member_id=m.id).delete(synchronize_session=False)
    Installment.query.filter_by(member_id=m.id).delete(synchronize_session=False)
    FundMember.query.filter_by(member_id=m.id).delete(synchronize_session=False)
    MemberCard.query.filter_by(member_id=m.id).delete(synchronize_session=False)
    number = m.number
    db.session.delete(m)
    db.session.flush()
    files = [x for x in card_files + [photo_id, signature_id] if x]
    if files:
        StoredFile.query.filter(StoredFile.id.in_(files)).delete(synchronize_session=False)
    # le compteur de numéros n'est jamais décrémenté : le numéro supprimé ne sera pas réattribué
    audit(g.user, "member_delete", "member", mid, old=snapshot, reason=reason)
    db.session.commit()
    return jsonify({"deleted": number})
