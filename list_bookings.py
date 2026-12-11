import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Booking


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()
        bookings = Booking.query.order_by(Booking.id.desc()).all()
        if not bookings:
            print("No bookings found in database.")
            return
        for b in bookings:
            print(
                f"#{b.id} | Name={b.trekker_name} | Phone={b.trekker_phone} | "
                f"Trek={b.trek_id} | Batch={b.batch_id or 'N/A'} | Status={b.status}"
            )


if __name__ == "__main__":
    main()
