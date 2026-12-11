import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Batch


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()
        batches = Batch.query.order_by(Batch.id.asc()).all()
        issues = 0
        for b in batches:
            if b.seats_left < 0:
                print(f"[ALERT] Batch #{b.id} (Trek {b.trek_id}, {b.start_date}) has negative seats: {b.seats_left}")
                issues += 1
            else:
                print(f"[OK] Batch #{b.id} (Trek {b.trek_id}, {b.start_date}): {b.seats_left} seats left")
        print(f"Audit complete. Total batches: {len(batches)}, Issues: {issues}")


if __name__ == "__main__":
    main()
