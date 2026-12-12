from app import app, seed_sample_treks
from models import db

print("DB URI:", app.config.get("SQLALCHEMY_DATABASE_URI"))
with app.app_context():
    db.create_all()
    seed_sample_treks()
    print("Tables created and seeded successfully.")
