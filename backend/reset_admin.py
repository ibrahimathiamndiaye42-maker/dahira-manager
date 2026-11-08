from dotenv import load_dotenv
load_dotenv()
from werkzeug.security import generate_password_hash
from app import create_app
from app.models import db, User

app = create_app()
with app.app_context():
    print("Base utilisée :", db.engine.url)
    print("Comptes existants :", [(u.username, u.role, u.is_active) for u in User.query.all()])
    u = User.query.filter_by(username="admin").first()
    if u:
        u.role, u.is_active = "admin", True
        u.password_hash = generate_password_hash("Admin12345")
    else:
        db.session.add(User(username="admin", full_name="Administrateur", role="admin",
                            password_hash=generate_password_hash("Admin12345")))
    db.session.commit()
    print("OK -> identifiant : admin | mot de passe : Admin12345")
