import os
import sys
from collections import Counter

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Trek, Batch, Booking


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()

        treks = Trek.query.all()
        batches = Batch.query.all()
        bookings = Booking.query.all()

        total_seats = sum(b.seats_left for b in batches)
        status_counts = Counter(b.status for b in bookings)

        print("=== Himyagiri Venture Status Report ===")
        print(f"Treks:    {len(treks)}")
        print(f"Batches:  {len(batches)} (Total open seats: {total_seats})")
        print(f"Bookings: {len(bookings)}")
        if status_counts:
            for status, count in sorted(status_counts.items()):
                print(f"  - {status}: {count}")


if __name__ == "__main__":
    main()
