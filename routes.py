import base64
import csv
from datetime import datetime
import io
import os
import re
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, render_template, request, jsonify, redirect, url_for, session
import razorpay
from sqlalchemy import text

from models import FAQ, db, Trek, Batch, Booking
from otp_api import verify_email_otp_challenge

main_bp = Blueprint("main", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ALLOWED_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_RAW_UPLOAD_BYTES = 512 * 1024  # 512 KB upload cap


def get_rzp():
    if current_app.config.get("TESTING"):
        return None, ""
    rzp_id = (os.getenv("RAZORPAY_KEY_ID") or "").strip()
    rzp_secret = (os.getenv("RAZORPAY_KEY_SECRET") or "").strip()
    if not rzp_id or not rzp_secret:
        return None, ""
    client = razorpay.Client(auth=(rzp_id, rzp_secret))
    return client, rzp_id


def is_admin_authorized():
    expected_key = os.getenv("ADMIN_KEY", "")
    if not expected_key:
        return True
    provided = request.args.get("key") or request.form.get("admin_key") or request.headers.get("X-Admin-Key") or ""
    return provided == expected_key


def _ensure_declaration_table():
    for ddl in (
        """
        CREATE TABLE IF NOT EXISTS self_declaration (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL UNIQUE,
            full_name VARCHAR(160) NOT NULL,
            address TEXT NOT NULL,
            phone VARCHAR(20) NOT NULL,
            blood_group VARCHAR(10) NOT NULL,
            place VARCHAR(100) DEFAULT '',
            emergency_name VARCHAR(160) DEFAULT '',
            emergency_relation VARCHAR(80) DEFAULT '',
            emergency_phone VARCHAR(20) DEFAULT '',
            passport_photo TEXT NOT NULL,
            signature_photo TEXT NOT NULL,
            submitted_on VARCHAR(64) NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS self_declaration (
            id SERIAL PRIMARY KEY,
            booking_id INTEGER NOT NULL UNIQUE,
            full_name VARCHAR(160) NOT NULL,
            address TEXT NOT NULL,
            phone VARCHAR(20) NOT NULL,
            blood_group VARCHAR(10) NOT NULL,
            place VARCHAR(100) DEFAULT '',
            emergency_name VARCHAR(160) DEFAULT '',
            emergency_relation VARCHAR(80) DEFAULT '',
            emergency_phone VARCHAR(20) DEFAULT '',
            passport_photo TEXT NOT NULL,
            signature_photo TEXT NOT NULL,
            submitted_on VARCHAR(64) NOT NULL
        )
        """,
    ):
        try:
            db.session.execute(text(ddl))
            db.session.commit()
            break
        except Exception:
            db.session.rollback()

    # Add new columns if upgrading an existing table
    for col, col_type in (
        ("place", "VARCHAR(100) DEFAULT ''"),
        ("emergency_name", "VARCHAR(160) DEFAULT ''"),
        ("emergency_relation", "VARCHAR(80) DEFAULT ''"),
        ("emergency_phone", "VARCHAR(20) DEFAULT ''"),
    ):
        try:
            db.session.execute(text(f"ALTER TABLE self_declaration ADD COLUMN {col} {col_type}"))
            db.session.commit()
        except Exception:
            db.session.rollback()


def _load_declaration(booking_id: int):
    _ensure_declaration_table()
    try:
        row = db.session.execute(
            text(
                """
                SELECT booking_id, full_name, address, phone, blood_group,
                       place, emergency_name, emergency_relation, emergency_phone,
                       passport_photo, signature_photo, submitted_on
                FROM self_declaration
                WHERE booking_id = :bid
                """
            ),
            {"bid": booking_id},
        ).mappings().first()
        return dict(row) if row else None
    except Exception:
        db.session.rollback()
        return None


def _save_declaration(payload: dict):
    _ensure_declaration_table()
    existing = _load_declaration(payload["booking_id"])
    if existing:
        db.session.execute(
            text(
                """
                UPDATE self_declaration
                SET full_name = :full_name,
                    address = :address,
                    phone = :phone,
                    blood_group = :blood_group,
                    place = :place,
                    emergency_name = :emergency_name,
                    emergency_relation = :emergency_relation,
                    emergency_phone = :emergency_phone,
                    passport_photo = :passport_photo,
                    signature_photo = :signature_photo,
                    submitted_on = :submitted_on
                WHERE booking_id = :booking_id
                """
            ),
            payload,
        )
    else:
        db.session.execute(
            text(
                """
                INSERT INTO self_declaration (
                    booking_id, full_name, address, phone, blood_group,
                    place, emergency_name, emergency_relation, emergency_phone,
                    passport_photo, signature_photo, submitted_on
                ) VALUES (
                    :booking_id, :full_name, :address, :phone, :blood_group,
                    :place, :emergency_name, :emergency_relation, :emergency_phone,
                    :passport_photo, :signature_photo, :submitted_on
                )
                """
            ),
            payload,
        )
    db.session.commit()


def _compress_image_to_data_uri(file_storage, max_size, quality=68):
    if not file_storage or not file_storage.filename:
        return None, "Please upload both passport-size photo and signature."
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in ALLOWED_IMG_EXTS:
        return None, "Only JPG, JPEG, PNG, or WEBP images are allowed."

    raw = file_storage.read()
    if not raw or len(raw) > MAX_RAW_UPLOAD_BYTES:
        return None, "Each image must be 512 KB or smaller."

    try:
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=quality, optimize=True)
        b64 = base64.b64encode(out.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}", None
    except Exception:
        mime = "image/png" if ext == ".png" else "image/jpeg"
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{b64}", None


@main_bp.route("/")
def home():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    duration_band = request.args.get("duration", "").strip()
    query = Trek.query
    if region:
        query = query.filter(Trek.region == region)
    if difficulty:
        query = query.filter(Trek.difficulty == difficulty)
    if duration_band == "short":
        query = query.filter(Trek.duration_days <= 4)
    elif duration_band == "medium":
        query = query.filter(Trek.duration_days >= 5, Trek.duration_days <= 7)
    elif duration_band == "long":
        query = query.filter(Trek.duration_days >= 8)
    treks = query.all()
    regions = [r[0] for r in db.session.query(Trek.region).distinct().all()]
    return render_template(
        "index.html",
        brand=current_app.config["BRAND_NAME"],
        treks=treks,
        regions=regions,
        selected_region=region,
        selected_difficulty=difficulty,
        selected_duration=duration_band,
    )


@main_bp.route("/trek/<int:trek_id>")
def trek_detail(trek_id):
    trek = db.get_or_404(Trek, trek_id)
    days = [line.strip() for line in trek.itinerary.splitlines() if line.strip()]
    _, rzp_id = get_rzp()
    return render_template(
        "trek_detail.html",
        brand=current_app.config["BRAND_NAME"],
        trek=trek,
        days=days,
        rzp_key_id=rzp_id,
    )


@main_bp.route("/book/<int:trek_id>", methods=["POST"])
def book_trek(trek_id):
    trek = db.get_or_404(Trek, trek_id)
    days = [line.strip() for line in trek.itinerary.splitlines() if line.strip()]
    _, rzp_id = get_rzp()
    name = (request.form.get("trekker_name") or "").strip()
    phone = "".join(ch for ch in (request.form.get("trekker_phone") or "") if ch.isdigit())
    email = (request.form.get("trekker_email") or "").strip().lower()
    otp = "".join(ch for ch in (request.form.get("otp") or "") if ch.isdigit())
    batch_id = int(request.form["batch_id"]) if request.form.get("batch_id") else None
    if not name or len(phone) != 10 or not EMAIL_RE.fullmatch(email):
        return render_template(
            "trek_detail.html",
            brand=current_app.config["BRAND_NAME"],
            trek=trek,
            days=days,
            rzp_key_id=rzp_id,
            otp_error="Please enter your full name, a valid 10-digit mobile number, and a valid email address.",
        ), 400
    ok, err = verify_email_otp_challenge(email, otp, "booking")
    if not ok:
        return render_template(
            "trek_detail.html",
            brand=current_app.config["BRAND_NAME"],
            trek=trek,
            days=days,
            rzp_key_id=rzp_id,
            otp_error=err,
        ), 401
    batch = db.session.get(Batch, batch_id) if batch_id else None
    if batch and batch.seats_left <= 0:
        return render_template(
            "trek_detail.html",
            brand=current_app.config["BRAND_NAME"],
            trek=trek,
            days=days,
            rzp_key_id=rzp_id,
            otp_error="Selected batch is sold out.",
        ), 400
    booking = Booking(
        trek_id=trek.id,
        batch_id=batch.id if batch else None,
        trekker_name=name,
        trekker_phone=phone,
        trekker_email=email,
        status="OTP_VERIFIED",
    )
    if batch:
        batch.seats_left -= 1
    db.session.add(booking)
    db.session.commit()
    return redirect(url_for("main.booking_receipt", booking_id=booking.id))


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
        difficulty=difficulty,
    )


@main_bp.route("/my-bookings", methods=["GET", "POST"])
def my_bookings():
    lookup_query = ""
    bookings = []
    if request.method == "POST":
        lookup_query = (request.form.get("email") or request.form.get("phone") or "").strip()
        if lookup_query:
            clean_digits = "".join(ch for ch in lookup_query if ch.isdigit())
            if "@" in lookup_query:
                bookings = Booking.query.filter(
                    Booking.trekker_email.ilike(lookup_query.lower())
                ).order_by(Booking.id.desc()).all()
            elif clean_digits:
                bookings = Booking.query.filter_by(trekker_phone=clean_digits).order_by(Booking.id.desc()).all()
    return render_template(
        "my_bookings.html",
        brand=current_app.config["BRAND_NAME"],
        phone=lookup_query,
        bookings=bookings,
    )


@main_bp.route("/cancel-booking/<int:booking_id>", methods=["POST"])
def cancel_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.status != "CANCELLED":
        booking.status = "CANCELLED"
        if booking.batch_id:
            batch = db.session.get(Batch, booking.batch_id)
            if batch:
                batch.seats_left += 1
        db.session.commit()
    return redirect(url_for("main.my_bookings"))


@main_bp.route("/receipt/<int:booking_id>")
def booking_receipt(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    trek = db.get_or_404(Trek, booking.trek_id)
    batch = db.session.get(Batch, booking.batch_id) if booking.batch_id else None
    return render_template(
        "receipt.html",
        brand=current_app.config["BRAND_NAME"],
        booking=booking,
        trek=trek,
        batch=batch,
    )


@main_bp.route("/declaration/<int:booking_id>", methods=["GET", "POST"])
def self_declaration(booking_id):
    place = (request.form.get("place") or "").strip()
    emergency_name = (request.form.get("emergency_name") or "").strip()
    emergency_relation = (request.form.get("emergency_relation") or "").strip()
    emergency_phone = "".join(ch for ch in (request.form.get("emergency_phone") or "") if ch.isdigit())
    booking = db.get_or_404(Booking, booking_id)
    trek = db.get_or_404(Trek, booking.trek_id)
    batch = db.session.get(Batch, booking.batch_id) if booking.batch_id else None

    saved = _load_declaration(booking.id)
    mode = request.args.get("mode", "document" if saved else "form")
    error = None

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        address = (request.form.get("address") or "").strip()
        phone = "".join(ch for ch in (request.form.get("phone") or "") if ch.isdigit())
        blood_group = (request.form.get("blood_group") or "").strip()

        photo_file = request.files.get("passport_photo")
        sign_file = request.files.get("signature_photo")

        photo_uri = saved["passport_photo"] if saved else None
        sign_uri = saved["signature_photo"] if saved else None

        if photo_file and photo_file.filename:
            photo_uri, err = _compress_image_to_data_uri(photo_file, (240, 300), quality=68)
            if err:
                error = f"Passport photo: {err}"

        if not error and sign_file and sign_file.filename:
            sign_uri, err = _compress_image_to_data_uri(sign_file, (360, 120), quality=68)
            if err:
                error = f"Signature: {err}"

        if not error and (not full_name or not address or len(phone) != 10 or not blood_group):
            error = "Please fill in full name, address, 10-digit mobile number, and blood group."

        if not error and (not photo_uri or not sign_uri):
            error = "Both a passport-size photo and a signature image are required."
        
        if not error and (not full_name or not address or len(phone) != 10 or not blood_group or not place or not emergency_name or not emergency_relation or len(emergency_phone) != 10):
            error = "Please fill in all personal and emergency contact fields (10-digit mobile numbers)."


        if not error:
            ist_now = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p IST")
            _save_declaration({
                "booking_id": booking.id,
                "full_name": full_name,
                "address": address,
                "phone": phone,
                "blood_group": blood_group,
                "place": place,
                "emergency_name": emergency_name,
                "emergency_relation": emergency_relation,
                "emergency_phone": emergency_phone,
                "passport_photo": photo_uri,
                "signature_photo": sign_uri,
                "submitted_on": ist_now,
            })
            return redirect(url_for("main.self_declaration", booking_id=booking.id, mode="document"))

        mode = "form"

    form_data = saved or {
        "full_name": booking.trekker_name or "",
        "address": "",
        "phone": booking.trekker_phone or "",
        "blood_group": "O+",
        "submitted_on": datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y"),
    }

    return render_template(
        "self_declaration.html",
        brand=current_app.config["BRAND_NAME"],
        booking=booking,
        trek=trek,
        batch=batch,
        mode=mode,
        decl=saved,
        form_data=form_data,
        error=error,
    )


@main_bp.route("/faq")
def faq():
    try:
        db_faqs = FAQ.query.order_by(FAQ.sort_order.asc(), FAQ.id.desc()).all()
    except Exception:
        db.session.rollback()
        db_faqs = []
    faqs = [
        {
            "category": "Community FAQ",
            "q": f.question,
            "a": f.answer,
            "link_text": "",
            "link_url": "",
        }
        for f in db_faqs
    ] + [
        {
            "category": "Trekking Basics",
            "q": "How fit do I need to be for a moderate trek?",
            "a": "You do not need extreme athletic training, but building cardiovascular stamina for 3 to 4 weeks before departure helps a lot. Aim to jog or briskly walk 4 to 5 km in under 35 to 40 minutes and climb stairs steadily.",
            "link_text": "Explore Treks",
            "link_url": "/#treks",
        },
        {
            "category": "Trekking Basics",
            "q": "Can beginners join Himalayan or Sahyadri treks?",
            "a": "Yes. Choose a trek that matches your current stamina and experience level, check the altitude and daily walking hours on the trek page, and use the Trek Suggester if you want options filtered by days, budget, and difficulty.",
            "link_text": "Open Trek Suggester",
            "link_url": "/suggest",
        },
        {
            "category": "Altitude & Safety",
            "q": "What is Acute Mountain Sickness (AMS) and how can trekkers lower the risk?",
            "a": "AMS is altitude sickness caused by ascending faster than your body can acclimatize at higher elevations. Gradual itinerary pacing, drinking water regularly, reporting headaches or nausea early to your trek leader, and avoiding alcohol or sleeping pills help reduce risk.",
            "link_text": "Read Our Story",
            "link_url": "/our-story",
        },
        {
            "category": "Gear & Packing",
            "q": "What shoes and clothing should I pack for mountain treks?",
            "a": "Carry broken-in trekking shoes with reliable sole grip, moisture-wicking base layers, a warm fleece or insulated jacket, a windproof/waterproof outer layer, wool socks, a headlamp, and a daypack with a rain cover.",
            "link_text": "View Booking & Cancellation Policies",
            "link_url": "/policies",
        },
        {
            "category": "Bookings & Batches",
            "q": "How do I check my booking status or cancel a trek booking?",
            "a": "Go to My Bookings, look up your bookings by your email or mobile number, and review or cancel an active booking if your plans change. Available batch seats update automatically when a booking is cancelled.",
            "link_text": "Go to My Bookings",
            "link_url": "/my-bookings",
        },
    ]
    return render_template(
        "faq.html",
        brand=current_app.config["BRAND_NAME"],
        faqs=faqs,
    )


@main_bp.route("/admin/export-bookings.csv")
def export_bookings_csv():
    if session.get("admin_authed") is not True:
        return jsonify({"error": "Unauthorized"}), 403
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["booking_id", "trek_id", "batch_id", "trekker_name", "trekker_email", "trekker_phone", "razorpay_order_id", "status"])
    for b in bookings:
        writer.writerow([
            b.id,
            b.trek_id,
            b.batch_id or "",
            b.trekker_name,
            b.trekker_email or "",
            b.trekker_phone,
            b.razorpay_order_id or "",
            b.status,
        ])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=himyagiri_bookings.csv"},
    )


@main_bp.route("/admin/export-batches.csv")
def export_batches_csv():
    if session.get("admin_authed") is not True:
        return jsonify({"error": "Unauthorized"}), 403
    batches = Batch.query.order_by(Batch.id.asc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["batch_id", "trek_id", "start_date", "seats_left"])
    for b in batches:
        writer.writerow([b.id, b.trek_id, b.start_date, b.seats_left])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=himyagiri_batches.csv"},
    )


@main_bp.route("/api/treks")
def api_treks():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    q = Trek.query
    if region:
        q = q.filter(Trek.region == region)
    if difficulty:
        q = q.filter(Trek.difficulty == difficulty)
    payload = []
    for t in q.all():
        payload.append({
            "id": t.id,
            "title": t.title,
            "region": t.region,
            "difficulty": t.difficulty,
            "duration_days": t.duration_days,
            "altitude_ft": t.altitude_ft,
            "price_inr": t.price_inr,
            "batches": [
                {"id": b.id, "start_date": b.start_date, "seats_left": b.seats_left}
                for b in t.batches
            ],
        })
    return jsonify({"count": len(payload), "treks": payload})


@main_bp.route("/api/create-order", methods=["POST"])
def create_order():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    phone = "".join(ch for ch in (data.get("phone") or "") if ch.isdigit())
    email = (data.get("email") or "").strip().lower()
    if not name or len(phone) < 10:
        return jsonify({"error": "Please provide a valid name and at least a 10-digit phone number."}), 400
    trek = db.get_or_404(Trek, int(data["trek_id"]))
    batch_id = int(data["batch_id"]) if data.get("batch_id") else None
    batch = db.session.get(Batch, batch_id) if batch_id else None
    if batch and batch.seats_left <= 0:
        return jsonify({"error": "Selected batch is sold out"}), 400
    booking = Booking(
        trek_id=trek.id,
        batch_id=batch.id if batch else None,
        trekker_name=name,
        trekker_phone=phone,
        trekker_email=email or None,
        status="ORDER_CREATED",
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
            "message": "Booking logged in local test mode (add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to .env for live Razorpay checkout)",
        })
    order = rzp_client.order.create({
        "amount": trek.price_inr * 100,
        "currency": "INR",
        "receipt": f"himyagiri_{booking.id}",
    })
    booking.razorpay_order_id = order["id"]
    db.session.commit()
    return jsonify({
        "booking_id": booking.id,
        "order_id": order["id"],
        "amount": order["amount"],
        "key_id": rzp_id,
        "trek_title": trek.title,
    })


@main_bp.route("/api/verify-payment", methods=["POST"])
def verify_payment():
    data = request.get_json(force=True)
    booking = db.get_or_404(Booking, int(data["booking_id"]))
    rzp_client, _ = get_rzp()
    if not rzp_client:
        booking.status = "CONFIRMED_LOCAL_TEST"
        db.session.commit()
        return jsonify({"status": booking.status})
    try:
        rzp_client.utility.verify_payment_signature({
            "razorpay_order_id": data["razorpay_order_id"],
            "razorpay_payment_id": data["razorpay_payment_id"],
            "razorpay_signature": data["razorpay_signature"],
        })
        booking.status = "PAID"
        db.session.commit()
        return jsonify({"status": "PAID"})
    except Exception:
        booking.status = "FAILED"
        if booking.batch_id:
            batch = db.session.get(Batch, booking.batch_id)
            if batch:
                batch.seats_left += 1
        db.session.commit()
        return jsonify({"error": "Payment signature verification failed"}), 400


@main_bp.route("/policies")
def policies():
    return render_template("policies.html", brand=current_app.config["BRAND_NAME"])


@main_bp.route("/our-story")
def our_story():
    return render_template("our_story.html", brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"))


@main_bp.app_errorhandler(404)
def not_found_error(e):
    return render_template("error.html", brand=current_app.config["BRAND_NAME"], code=404, message="The requested trek or page was not found."), 404


@main_bp.app_errorhandler(500)
def internal_error(e):
    db.session.rollback()
    return render_template("error.html", brand=current_app.config["BRAND_NAME"], code=500, message="An unexpected server error occurred."), 500