import os
import secrets
from dotenv import load_dotenv
from flask import Flask, jsonify

load_dotenv()

from models import db, Trek, Batch, Review, ensure_trek_columns
from routes import main_bp
from admin_routes import admin_bp
from reviews_api import reviews_bp
from otp_api import otp_bp, ensure_otp_table


def _resolve_database_uri() -> str:
    raw_uri = (os.getenv("DATABASE_URL") or "sqlite:///himyagiri.db").strip()
    if raw_uri.startswith("postgres://"):
        raw_uri = raw_uri.replace("postgres://", "postgresql+psycopg2://", 1)
    elif raw_uri.startswith("postgresql://") and not raw_uri.startswith("postgresql+"):
        raw_uri = raw_uri.replace("postgresql://", "postgresql+psycopg2://", 1)
    return raw_uri


app = Flask(__name__)
app.config["BRAND_NAME"] = (os.getenv("APP_NAME") or "Himyagiri Ventures").strip()
app.config["SECRET_KEY"] = (os.getenv("SECRET_KEY") or "").strip() or secrets.token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = _resolve_database_uri()
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
if os.getenv("RENDER") or os.getenv("SESSION_COOKIE_SECURE", "").lower() in ("1", "true", "yes"):
    app.config["SESSION_COOKIE_SECURE"] = True

db.init_app(app)
app.register_blueprint(main_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(reviews_bp)
app.register_blueprint(otp_bp)


@app.route("/health")
def health_check():
    return jsonify({"status": "ok", "brand": app.config["BRAND_NAME"]}), 200


def seed_sample_treks():
    db.session.rollback()
    try:
        if Trek.query.count() == 0:
            t1 = Trek(
                title="Hampta Pass Expedition",
                category_type="Trek",
                region="Himachal Pradesh",
                difficulty="Moderate",
                duration_days=5,
                altitude_ft=14100,
                price_inr=8999,
                summary="Cross from Kullu green valleys to high-altitude Lahaul terrain with Himyagiri Venture.",
                itinerary="Day 1: Drive to Jobra and trek to Chika.\nDay 2: Chika to Balu Ka Ghera campsite.\nDay 3: Cross Hampta Pass (14,100 ft) to Shea Goru.\nDay 4: Descend to Chatru and drive to Chandratal.\nDay 5: Return drive to Manali.",
                inclusions="Tents, sleeping bags, alpine meals, certified trek leader, safety gear.",
            )
            t2 = Trek(
                title="Kedarkantha Summit Trek",
                category_type="Trek",
                region="Uttarakhand",
                difficulty="Easy-Moderate",
                duration_days=6,
                altitude_ft=12500,
                price_inr=9499,
                summary="Snow ridges, oak and pine forests, and high-altitude campsites.",
                itinerary="Day 1: Arrive at Sankri base village.\nDay 2: Sankri to Juda Ka Talab.\nDay 3: Juda Ka Talab to Kedarkantha base.\nDay 4: Early summit push and descend to Hargaon.\nDay 5: Hargaon back to Sankri.\nDay 6: Departure from Sankri.",
                inclusions="Stay, hot meals, trek leader, crampons (seasonal), forest permits.",
            )
            t3 = Trek(
                title="Harishchandragad Trail",
                category_type="Trek",
                region="Maharashtra (Sahyadri)",
                difficulty="Moderate",
                duration_days=2,
                altitude_ft=4670,
                price_inr=2499,
                summary="Weekend Sahyadri ridge trek and Konkan Kada viewpoint.",
                itinerary="Day 1: Reach base village, ascend to temple complex and Konkan Kada.\nDay 2: Sunrise views, Taramati peak option, and descent.",
                inclusions="Sahyadri trek guide, local meals, first-aid support.",
            )
            db.session.add_all([t1, t2, t3])
            db.session.flush()
            db.session.add_all([
                Batch(trek_id=t1.id, start_date="2027-05-10", seats_left=14),
                Batch(trek_id=t1.id, start_date="2027-05-24", seats_left=18),
                Batch(trek_id=t2.id, start_date="2027-01-15", seats_left=12),
                Batch(trek_id=t3.id, start_date="2027-01-09", seats_left=20),
            ])
            db.session.commit()
        if Review.query.count() == 0:
            first_trek = Trek.query.order_by(Trek.id.asc()).first()
            if first_trek:
                db.session.add_all([
                    Review(
                        trek_id=first_trek.id,
                        reviewer_name="Siddharth Kulkarni",
                        rating=5,
                        comment="Well-paced campsites, attentive trek leaders, and smooth batch coordination from start to finish.",
                    ),
                    Review(
                        trek_id=first_trek.id,
                        reviewer_name="Ananya Deshmukh",
                        rating=5,
                        comment="Clear briefings, warm meals at camp, and unforgettable ridge views.",
                    ),
                ])
                db.session.commit()
    except Exception:
        db.session.rollback()
        raise


with app.app_context():
    if os.getenv("RENDER") and app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        app.logger.warning("RENDER is set, but DATABASE_URL is missing/SQLite; data will NOT persist across restarts.")
    try:
        db.create_all()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning("db.create_all skipped: %s", exc)
    try:
        ensure_trek_columns()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning("ensure_trek_columns skipped: %s", exc)
    try:
        ensure_otp_table()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning("ensure_otp_table skipped: %s", exc)
    try:
        seed_sample_treks()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning("seed_sample_treks skipped: %s", exc)

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    app.run(host="0.0.0.0", port=port, debug=debug_mode)