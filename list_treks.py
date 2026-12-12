import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Trek


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()
        treks = Trek.query.order_by(Trek.id.asc()).all()
        for t in treks:
            print(f"[{t.id}] {t.title} ({t.region} | {t.difficulty} | {t.duration_days}d | INR {t.price_inr})")
            for b in t.batches:
                print(f"    Batch #{b.id}: {b.start_date} -> {b.seats_left} seats left")


if __name__ == "__main__":
    main()
