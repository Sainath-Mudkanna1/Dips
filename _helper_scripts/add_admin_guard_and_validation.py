import os

base = os.path.dirname(os.path.abspath(__file__))

env_path = os.path.join(base, ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        env_text = f.read()
    if "ADMIN_KEY=" not in env_text:
        with open(env_path, "a", encoding="utf-8") as f:
            f.write("\nADMIN_KEY=himyagiri-admin-123\n")
        print("Appended ADMIN_KEY to .env (change it to your own secret before hosting).")

routes_code = """import csv
import io
import os
from flask import Blueprint, Response, current_app, render_template, request, jsonify, redirect, url_for
import razorpay
from models import db, Trek, Batch, Booking

main_bp = Blueprint("main", __name__)

def get_rzp():
    rzp_id = os.getenv("RAZORPAY_KEY_ID", "")
    rzp_secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    client = razorpay.Client(auth=(rzp_id, rzp_secret)) if rzp_id and rzp_secret else None
    return client, rzp_id

def is_admin_authorized():
    expected_key = os.getenv("ADMIN_KEY", "")
    if not expected_key:
        return True
    provided = request.args.get("key") or request.form.get("admin_key") or request.headers.get("X-Admin-Key") or ""
    return provided == expected_key

@main_bp.route("/")
def home():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    query = Trek.query
    if region:
        query = query.filter(Trek.region == region)
    if difficulty:
        query = query.filter(Trek.difficulty == difficulty)
    treks = query.all()
    regions = [r[0] for r in db.session.query(Trek.region).distinct().all()]
    return render_template(
        "index.html",
        brand=current_app.config["BRAND_NAME"],
        treks=treks,
        regions=regions,
        selected_region=region,
        selected_difficulty=difficulty
    )

@main_bp.route("/trek/<int:trek_id>")
def trek_detail(trek_id):
    trek = Trek.query.get_or_404(trek_id)
    days = [line.strip() for line in trek.itinerary.splitlines() if line.strip()]
    _, rzp_id = get_rzp()
    return render_template(
        "trek_detail.html",
        brand=current_app.config["BRAND_NAME"],
        trek=trek,
        days=days,
        rzp_key_id=rzp_id
    )

@main_bp.route("/suggest", methods=["GET", "POST"])
def suggest_trek():
    matches = []
    max_days = 7
    max_budget = 15000
    difficulty = ""
    if request.method == "POST":
        max_days = max(1, int(request.form.get("max_days", 7)))
        max_budget = max(500, int(request.form.get("max_budget", 15000)))
        difficulty = request.form.get("difficulty", "").strip()
        q = Trek.query.filter(Trek.duration_days <= max_days, Trek.price_inr <= max_budget)
        if difficulty:
            q = q.filter(Trek.difficulty == difficulty)
        matches = q.all()
    return render_template(
        "suggest.html",
        brand=current_app.config["BRAND_NAME"],
        matches=matches,
        max_days=max_days,
        max_budget=max_budget,
        difficulty=difficulty
    )

@main_bp.route("/my-bookings", methods=["GET", "POST"])
def my_bookings():
    phone = ""
    bookings = []
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        if phone:
            bookings = Booking.query.filter_by(trekker_phone=phone).order_by(Booking.id.desc()).all()
    return render_template(
        "my_bookings.html",
        brand=current_app.config["BRAND_NAME"],
        phone=phone,
        bookings=bookings
    )

@main_bp.route("/cancel-booking/<int:booking_id>", methods=["POST"])
def cancel_booking(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    if booking.status != "CANCELLED":
        booking.status = "CANCELLED"
        if booking.batch_id:
            batch = Batch.query.get(booking.batch_id)
            if batch:
                batch.seats_left += 1
        db.session.commit()
    return redirect(url_for("main.my_bookings"))

@main_bp.route("/admin", methods=["GET", "POST"])
def admin_panel():
    if not is_admin_authorized():
        return render_template(
            "error.html",
            brand=current_app.config["BRAND_NAME"],
            code=403,
            message="Admin access requires a valid ?key=... query parameter or admin_key field."
        ), 403

    if request.method == "POST" and request.form.get("form_type") == "add_trek":
        new_trek = Trek(
            title=request.form["title"].strip(),
            region=request.form["region"].strip(),
            difficulty=request.form["difficulty"].strip(),
            duration_days=max(1, int(request.form["duration_days"])),
            altitude_ft=max(0, int(request.form["altitude_ft"])),
            price_inr=max(1, int(request.form["price_inr"])),
            summary=request.form["summary"].strip(),
            itinerary=request.form["itinerary"].strip(),
            inclusions=request.form["inclusions"].strip()
        )
        db.session.add(new_trek)
        db.session.commit()
        return redirect(url_for("main.admin_panel", key=request.args.get("key", "")))

    if request.method == "POST" and request.form.get("form_type") == "add_batch":
        new_batch = Batch(
            trek_id=int(request.form["trek_id"]),
            start_date=request.form["start_date"].strip(),
            seats_left=max(1, int(request.form["seats_left"]))
        )
        db.session.add(new_batch)
        db.session.commit()
        return redirect(url_for("main.admin_panel", key=request.args.get("key", "")))

    treks = Trek.query.all()
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    return render_template("admin.html", brand=current_app.config["BRAND_NAME"], treks=treks, bookings=bookings)

@main_bp.route("/admin/export-bookings.csv")
def export_bookings_csv():
    if not is_admin_authorized():
        return jsonify({"error": "Unauthorized"}), 403
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["booking_id", "trek_id", "batch_id", "trekker_name", "trekker_phone", "razorpay_order_id", "status"])
    for b in bookings:
        writer.writerow([b.id, b.trek_id, b.batch_id or "", b.trekker_name, b.trekker_phone, b.razorpay_order_id or "", b.status])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=himyagiri_bookings.csv"}
    )

@main_bp.route("/api/create-order", methods=["POST"])
def create_order():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    phone = "".join(ch for ch in (data.get("phone") or "") if ch.isdigit())
    if not name or len(phone) < 10:
        return jsonify({"error": "Please provide a valid name and at least a 10-digit phone number."}), 400

    trek = Trek.query.get_or_404(int(data["trek_id"]))
    batch_id = int(data["batch_id"]) if data.get("batch_id") else None
    batch = Batch.query.get(batch_id) if batch_id else None

    if batch and batch.seats_left <= 0:
        return jsonify({"error": "Selected batch is sold out"}), 400

    booking = Booking(
        trek_id=trek.id,
        batch_id=batch.id if batch else None,
        trekker_name=name,
        trekker_phone=phone,
        status="ORDER_CREATED"
    )
    if batch:
        batch.seats_left -= 1
    db.session.add(booking)
    db.session.commit()

    rzp_client, rzp_id = get_rzp()
    if not rzp_client:
        return jsonify({
            "booking_id": booking.id,
            "test_mode": True,
            "message": "Booking logged in local test mode (add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to .env for live Razorpay checkout)"
        })

    order = rzp_client.order.create({
        "amount": trek.price_inr * 100,
        "currency": "INR",
        "receipt": f"himyagiri_{booking.id}"
    })
    booking.razorpay_order_id = order["id"]
    db.session.commit()
    return jsonify({
        "booking_id": booking.id,
        "order_id": order["id"],
        "amount": order["amount"],
        "key_id": rzp_id,
        "trek_title": trek.title
    })

@main_bp.route("/api/verify-payment", methods=["POST"])
def verify_payment():
    data = request.get_json(force=True)
    booking = Booking.query.get_or_404(int(data["booking_id"]))
    rzp_client, _ = get_rzp()
    if not rzp_client:
        booking.status = "CONFIRMED_LOCAL_TEST"
        db.session.commit()
        return jsonify({"status": booking.status})

    try:
        rzp_client.utility.verify_payment_signature({
            "razorpay_order_id": data["razorpay_order_id"],
            "razorpay_payment_id": data["razorpay_payment_id"],
            "razorpay_signature": data["razorpay_signature"]
        })
        booking.status = "PAID"
        db.session.commit()
        return jsonify({"status": "PAID"})
    except Exception:
        booking.status = "FAILED"
        if booking.batch_id:
            batch = Batch.query.get(booking.batch_id)
            if batch:
                batch.seats_left += 1
        db.session.commit()
        return jsonify({"error": "Payment signature verification failed"}), 400

@main_bp.app_errorhandler(404)
def not_found_error(e):
    return render_template("error.html", brand=current_app.config["BRAND_NAME"], code=404, message="The requested trek or page was not found."), 404

@main_bp.app_errorhandler(500)
def internal_error(e):
    db.session.rollback()
    return render_template("error.html", brand=current_app.config["BRAND_NAME"], code=500, message="An unexpected server error occurred."), 500
"""

with open(os.path.join(base, "routes.py"), "w", encoding="utf-8") as f:
    f.write(routes_code)

print("Saved admin key guard and booking validation to routes.py (server not started).")