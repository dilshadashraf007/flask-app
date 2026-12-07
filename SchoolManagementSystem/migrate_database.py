"""Safe additive migration for the School Management System database.
Back up instance/school.db before running against valuable data.
"""
from app import app
from models import db
from sqlalchemy import text

with app.app_context():
    db.create_all()
    with db.engine.begin() as conn:
        user_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(user)")).fetchall()}
        if user_cols and "student_id" not in user_cols:
            conn.execute(text("ALTER TABLE user ADD COLUMN student_id INTEGER REFERENCES student(id)"))
            print("Added user.student_id")
        if user_cols and "teacher_id" not in user_cols:
            conn.execute(text("ALTER TABLE user ADD COLUMN teacher_id INTEGER REFERENCES teacher(id)"))
            print("Added user.teacher_id")
    print("Database migration complete. Existing records were not intentionally deleted.")
