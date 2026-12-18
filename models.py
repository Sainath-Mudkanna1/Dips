from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

db = SQLAlchemy()


class Trek(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(140), nullable=False)
    category_type = db.Column(db.String(32), nullable=False, default="Trek")
    region = db.Column(db.String(80), nullable=False)
    difficulty = db.Column(db.String(40), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False)
    altitude_ft = db.Column(db.Integer, nullable=False, default=0)
    price_inr = db.Column(db.Integer, nullable=False)
    image_url = db.Column(db.String(300), nullable=True)
    gallery_images = db.Column(db.Text, nullable=True)
    summary = db.Column(db.Text, nullable=False)
    itinerary = db.Column(db.Text, nullable=False)
    inclusions = db.Column(db.Text, nullable=True)
    batches = db.relationship("Batch", backref="trek", cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="trek", cascade="all, delete-orphan")

    def gallery_list(self, fallback_url: str | None = None) -> list[str]:
        urls: list[str] = []
        raw_sources: list[str] = []
        if self.image_url:
            raw_sources.append(self.image_url)
        if self.gallery_images:
            raw_sources.extend(self.gallery_images.splitlines())
        for item in raw_sources:
            cleaned = (item or "").strip()
            if cleaned and cleaned not in urls:
                urls.append(cleaned)
        if not urls and fallback_url:
            urls.append(fallback_url)
        return urls


class Batch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.id"), nullable=False)
    start_date = db.Column(db.String(30), nullable=False)
    seats_left = db.Column(db.Integer, nullable=False, default=15)


class Booking(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.id"), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey("batch.id"), nullable=True)
    trekker_name = db.Column(db.String(120), nullable=False)
    trekker_phone = db.Column(db.String(20), nullable=False)
    trekker_email = db.Column(db.String(160), nullable=True)
    status = db.Column(db.String(40), nullable=False, default="ORDER_CREATED")
    razorpay_order_id = db.Column(db.String(100), nullable=True)
    razorpay_payment_id = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.id"), nullable=False)
    reviewer_name = db.Column(db.String(120), nullable=False)
    rating = db.Column(db.Integer, nullable=False, default=5)
    comment = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
class FAQ(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.String(300), nullable=False)
    answer = db.Column(db.Text, nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def ensure_trek_columns():
    engine = db.engine
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    dialect = engine.dialect.name
    created_type = "TIMESTAMP" if dialect == "postgresql" else "DATETIME"

    if "trek" in tables:
        existing_cols = {col["name"] for col in inspector.get_columns("trek")}
        with engine.begin() as conn:
            if "category_type" not in existing_cols:
                conn.execute(text("ALTER TABLE trek ADD COLUMN category_type VARCHAR(32) NOT NULL DEFAULT 'Trek'"))
            if "image_url" not in existing_cols:
                conn.execute(text("ALTER TABLE trek ADD COLUMN image_url VARCHAR(300)"))
            if "gallery_images" not in existing_cols:
                conn.execute(text("ALTER TABLE trek ADD COLUMN gallery_images TEXT"))

    if "booking" in tables:
        booking_cols = {col["name"] for col in inspector.get_columns("booking")}
        with engine.begin() as conn:
            if "trekker_email" not in booking_cols:
                conn.execute(text("ALTER TABLE booking ADD COLUMN trekker_email VARCHAR(160)"))
            if "razorpay_payment_id" not in booking_cols:
                conn.execute(text("ALTER TABLE booking ADD COLUMN razorpay_payment_id VARCHAR(100)"))
            if "created_at" not in booking_cols:
                conn.execute(text(f"ALTER TABLE booking ADD COLUMN created_at {created_type}"))