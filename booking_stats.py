import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Booking, Trek


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()
        bookings = Booking.query.all()
        treks = {t.id: t for t in Trek.query.all()}

        by_status = {}
        active_revenue = 0
        for b in bookings:
            by_status[b.status] = by_status.get(b.status, 0) + 1
            if b.status in {"CONFIRMED_LOCAL_TEST", "PAID"} and b.trek_id in treks:
                active_revenue += int(treks[b.trek_id].price_inr or 0)

        print(f"Total bookings: {len(bookings)}")
        for status, cnt in sorted(by_status.items()):
            print(f"  {status:22s}: {cnt}")
        print(f"Confirmed/Paid Value (INR): {active_revenue}")


if __name__ == "__main__":
    main()
