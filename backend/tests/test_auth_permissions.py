from app.models import Member


def test_login_and_wrong_password(client, demo):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "mauvais"}).status_code == 401
    assert client.get("/api/members").status_code == 401


def test_accountant_men_cannot_see_women(client, demo):
    ms = client.get("/api/members", headers=demo["men"]).get_json()
    assert ms and all(m["sex"] == "H" for m in ms)
    woman = Member.query.filter_by(sex="F").first()
    # accès direct par URL / API : refusé côté serveur
    assert client.get(f"/api/members/{woman.id}", headers=demo["men"]).status_code == 404
    assert client.get(f"/api/members/{woman.id}/card", headers=demo["men"]).status_code == 404
    assert client.get(f"/api/members/{woman.id}/funds", headers=demo["men"]).status_code == 404
    r = client.post("/api/payments", headers=demo["men"], json={"fund_id": 1, "member_id": woman.id, "amount": 1000})
    assert r.status_code == 404
    assert client.get(f"/api/reports/member/{woman.id}/fund/1", headers=demo["men"]).status_code == 404


def test_accountant_cannot_manage(client, demo):
    assert client.get("/api/users", headers=demo["men"]).status_code == 403
    assert client.post("/api/funds", headers=demo["men"], json={"name": "x"}).status_code == 403
    assert client.post("/api/backups", headers=demo["women"]).status_code == 403
    assert client.get("/api/audit", headers=demo["men"]).status_code == 403
    assert client.put("/api/settings", headers=demo["men"], json={"association_name": "X"}).status_code == 403


def test_admin_creates_and_deactivates_user(client, demo):
    r = client.post("/api/users", headers=demo["admin"], json={"username": "nouveau", "full_name": "N N", "role": "accountant_men", "password": "Motdepasse1"})
    assert r.status_code == 201
    uid = r.get_json()["id"]
    assert client.patch(f"/api/users/{uid}", headers=demo["admin"], json={"is_active": False}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "nouveau", "password": "Motdepasse1"}).status_code == 401
    assert client.post("/api/users", headers=demo["admin"], json={"username": "ab", "full_name": "x", "role": "admin", "password": "court"}).status_code == 400


def test_permission_override(client, demo):
    from app.models import User
    uid = User.query.filter_by(username="compta_h").first().id
    client.patch(f"/api/users/{uid}", headers=demo["admin"], json={"permissions": {"payments.cancel": False}})
    # le jeton existant reste valable mais la permission est relue à chaque requête
    r = client.post("/api/payments/1/cancel", headers=demo["men"], json={"reason": "erreur de saisie"})
    assert r.status_code == 403
