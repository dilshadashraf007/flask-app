from getpass import getpass
from app import app
from models import db, User
with app.app_context():
    db.create_all()
    name=input("Admin name (e.g. Ajay): ").strip()
    email=input("Admin email: ").strip().lower()
    password=getpass("Admin password (minimum 6 characters): ")
    if len(password)<6: raise SystemExit("Password must be at least 6 characters.")
    user=User.query.filter_by(email=email).first()
    if not user: user=User(name=name,email=email); db.session.add(user)
    user.name=name; user.role="admin"; user.active=True; user.student_id=None; user.teacher_id=None; user.set_password(password)
    db.session.commit()
    print("Admin account is ready.")
