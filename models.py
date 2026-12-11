from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class Trek(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(140), nullable=False)
    region = db.Column(db.String(80), nullable=False)
    difficulty = db.Column(db.String(40), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False)
    altitude_ft = db.Column(db.Integer, nullable=False)
    price_inr = db.Column(db.Integer, nullable=False)
    summary = db.Column(db.Text, nullable=False)
    itinerary = db.Column(db.Text, nullable=False)
    inclusions = db.Column(db.Text, nullable=True)
    batches = db.relationship("Batch", backref="trek", cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="trek", cascade="all, delete-orphan")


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
