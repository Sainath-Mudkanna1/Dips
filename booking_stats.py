import argparse
import os
import sys

from sqlalchemy import inspect, text

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Booking, Trek


def ensure_booking_columns() -> None:
    inspector = inspect(db.engine)
    if "booking" not in inspector.get_table_names():
        return

    existing_cols = {col["name"] for col in inspector.get_columns("booking")}
    dialect = db.engine.dialect.name
    created_type = "TIMESTAMP" if dialect == "postgresql" else "DATETIME"

    missing_ddl = []
    if "trekker_email" not in existing_cols:
        missing_ddl.append("ALTER TABLE booking ADD COLUMN trekker_email VARCHAR(160)")
    if "razorpay_payment_id" not in existing_cols:
        missing_ddl.append("ALTER TABLE booking ADD COLUMN razorpay_payment_id VARCHAR(100)")
    if "created_at" not in existing_cols:
        missing_ddl.append(f"ALTER TABLE booking ADD COLUMN created_at {created_type}")

    if missing_ddl:
        with db.engine.begin() as conn:
            for stmt in missing_ddl:
                conn.execute(text(stmt))


def print_stats() -> None:
    db.create_all()
    ensure_booking_columns()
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


def print_recent_bookings(limit: int = 10) -> None:
    db.create_all()
    ensure_booking_columns()
    seed_sample_treks()

    rows = Booking.query.order_by(Booking.id.desc()).limit(max(1, int(limit))).all()
    treks = {t.id: t for t in Trek.query.all()}

    if not rows:
        print("No bookings found.")
        return

    print(f"\nLatest {len(rows)} booking(s):")
    for b in rows:
        trek_title = treks[b.trek_id].title if b.trek_id in treks else f"Trek #{b.trek_id}"
        email_val = getattr(b, "trekker_email", None) or "-"
        print(
            f"  #{b.id} | {b.trekker_name} | phone={b.trekker_phone} | "
            f"email={email_val} | trek={trek_title} | status={b.status}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Himyagiri Ventures booking stats CLI")
    parser.add_argument("--recent", type=int, default=0, help="Show N most recent bookings with email & phone")
    args = parser.parse_args()

    with app.app_context():
        print_stats()
        if args.recent > 0:
            print_recent_bookings(args.recent)


if __name__ == "__main__":
    main()