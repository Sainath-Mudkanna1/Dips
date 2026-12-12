import os
import sys

project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Trek, Batch

EXTRA_TREKS = [
    {
        "title": "Kedarkantha Winter Summit",
        "region": "Uttarakhand",
        "difficulty": "Moderate",
        "duration_days": 6,
        "altitude_ft": 12500,
        "price_inr": 11499,
        "summary": "Pine forests, snow-blanketed clearings, and a wide Himalayan summit ridge.",
        "itinerary": "Day 1: Drive from Dehradun to Sankri\nDay 2: Trek to Juda Ka Talab\nDay 3: Trek to Kedarkantha Base\nDay 4: Summit push and descend to Hargaon\nDay 5: Return to Sankri\nDay 6: Drive back to Dehradun",
        "inclusions": "Forest permits, alpine tents, meals during trek, trek leader, and first-aid support.",
        "batches": [("2027-01-10", 20), ("2027-01-24", 18)],
    },
    {
        "title": "Harishchandragad & Konkan Kada Trail",
        "region": "Maharashtra",
        "difficulty": "Easy-Moderate",
        "duration_days": 2,
        "altitude_ft": 4670,
        "price_inr": 3299,
        "summary": "Classic Sahyadri fort trail featuring rock-cut caves, temple ruins, and dramatic cliff views.",
        "itinerary": "Day 1: Base village ascent via Khireshwar or Pachnai and sunset at Konkan Kada\nDay 2: Sunrise at Taramati peak, cave exploration, and descent",
        "inclusions": "Local guide, camping/stay arrangement, trail meals, and safety briefing.",
        "batches": [("2027-01-09", 24), ("2027-01-16", 24)],
    },
]


def ensure_extra_treks():
    added = 0
    for item in EXTRA_TREKS:
        existing = Trek.query.filter_by(title=item["title"]).first()
        if existing:
            continue
        trek = Trek(
            title=item["title"],
            region=item["region"],
            difficulty=item["difficulty"],
            duration_days=item["duration_days"],
            altitude_ft=item["altitude_ft"],
            price_inr=item["price_inr"],
            summary=item["summary"],
            itinerary=item["itinerary"],
            inclusions=item["inclusions"],
        )
        db.session.add(trek)
        db.session.flush()
        for start_date, seats in item["batches"]:
            db.session.add(Batch(trek_id=trek.id, start_date=start_date, seats_left=seats))
        added += 1
    db.session.commit()
    return added


def main():
    with app.app_context():
        db.create_all()
        seed_sample_treks()
        added = ensure_extra_treks()
        print(f"Added {added} extra treks. Total treks: {Trek.query.count()}")


if __name__ == "__main__":
    main()
