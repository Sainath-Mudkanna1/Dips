import argparse
import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Trek, Batch


def main():
    parser = argparse.ArgumentParser(description="Add a trek and optional batch to Himyagiri Venture.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--difficulty", default="Moderate")
    parser.add_argument("--days", type=int, default=5)
    parser.add_argument("--altitude", type=int, default=10000)
    parser.add_argument("--price", type=int, default=8999)
    parser.add_argument("--summary", default="Guided mountain expedition with experienced trail leaders.")
    parser.add_argument("--itinerary", default="Day 1: Arrival & briefing\nDay 2: Trail ascent\nDay 3: Return")
    parser.add_argument("--inclusions", default="Trek guide, permits, stay, and trail meals.")
    parser.add_argument("--batch-date", default="")
    parser.add_argument("--seats", type=int, default=18)
    args = parser.parse_args()

    with app.app_context():
        db.create_all()
        seed_sample_treks()

        trek = Trek.query.filter_by(title=args.title.strip()).first()
        if not trek:
            trek = Trek(
                title=args.title.strip(),
                region=args.region.strip(),
                difficulty=args.difficulty.strip(),
                duration_days=max(1, args.days),
                altitude_ft=max(0, args.altitude),
                price_inr=max(1, args.price),
                summary=args.summary.strip(),
                itinerary=args.itinerary.strip(),
                inclusions=args.inclusions.strip(),
            )
            db.session.add(trek)
            db.session.flush()
            print(f"Created trek #{trek.id}: {trek.title}")
        else:
            print(f"Found existing trek #{trek.id}: {trek.title}")

        if args.batch_date.strip():
            batch = Batch(
                trek_id=trek.id,
                start_date=args.batch_date.strip(),
                seats_left=max(1, args.seats),
            )
            db.session.add(batch)
            db.session.flush()
            print(f"Added batch #{batch.id} on {batch.start_date} with {batch.seats_left} seats.")

        db.session.commit()


if __name__ == "__main__":
    main()
