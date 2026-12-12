import argparse
import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Booking


def main():
    parser = argparse.ArgumentParser(description="Search bookings by phone or status.")
    parser.add_argument("--phone", default="")
    parser.add_argument("--status", default="")
    args = parser.parse_args()

    with app.app_context():
        db.create_all()
        seed_sample_treks()
        q = Booking.query
        if args.phone.strip():
            q = q.filter(Booking.trekker_phone.contains(args.phone.strip()))
        if args.status.strip():
            q = q.filter(Booking.status == args.status.strip())
        rows = q.order_by(Booking.id.desc()).all()
        print(f"Matched {len(rows)} bookings:")
        for b in rows:
            print(
                f"  #{b.id} | {b.trekker_name} | {b.trekker_phone} | "
                f"Trek={b.trek_id} | Batch={b.batch_id or 'N/A'} | Status={b.status}"
            )


if __name__ == "__main__":
    main()
