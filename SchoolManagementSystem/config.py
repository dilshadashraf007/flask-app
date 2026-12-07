import os

class Config:
    # Set SECRET_KEY in the Windows environment before running outside local testing.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-this-secret-before-deployment")
    SQLALCHEMY_DATABASE_URI = "sqlite:///school.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
