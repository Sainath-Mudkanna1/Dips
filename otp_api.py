import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import time
import urllib.error
import urllib.request
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import inspect, text
from models import db

otp_bp = Blueprint("otp_bp", __name__)

OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", "300"))  # 5 minutes
MAX_OTP_ATTEMPTS = int(os.getenv("MAX_OTP_ATTEMPTS", "5"))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def ensure_otp_table():
    pk_col = (
        "id INTEGER PRIMARY KEY AUTOINCREMENT"
        if db.engine.dialect.name == "sqlite"
        else "id SERIAL PRIMARY KEY"
    )
    try:
        db.session.execute(
            text(
                f"""
                CREATE TABLE IF NOT EXISTS otp_challenges (
                    {pk_col},
                    email TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    purpose TEXT NOT NULL,
                    otp_hash TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    verified INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                )
                """
            )
        )
        inspector = inspect(db.engine)
        if "otp_challenges" in inspector.get_table_names():
            cols = {c["name"] for c in inspector.get_columns("otp_challenges")}
            if "email" not in cols:
                db.session.execute(text("ALTER TABLE otp_challenges ADD COLUMN email TEXT NOT NULL DEFAULT ''"))
            if "phone" not in cols:
                db.session.execute(text("ALTER TABLE otp_challenges ADD COLUMN phone TEXT NOT NULL DEFAULT ''"))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def hash_otp(identifier: str, code: str) -> str:
    secret = current_app.config.get("SECRET_KEY", "dev-secret")
    raw = f"{secret}:{identifier.lower().strip()}:{code}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _send_via_brevo(to_email: str, phone: str, code: str, purpose: str, brand: str) -> bool:
    api_key = (os.getenv("BREVO_API_KEY") or "").strip()
    sender_email = (os.getenv("OTP_SENDER_EMAIL") or os.getenv("SMTP_USER") or "").strip()
    sender_name = (os.getenv("OTP_SENDER_NAME") or brand).strip()
    if not (api_key and sender_email and to_email):
        return False

    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email}],
        "replyTo": {"email": sender_email},
        "subject": f"{brand} — Your Verification OTP ({code})",
        "textContent": (
            f"Hello,\n\n"
            f"Your one-time password (OTP) for {brand} ({purpose}) is: {code}\n"
            f"Mobile number recorded: {phone or 'N/A'}\n\n"
            f"This code expires in {OTP_TTL_SECONDS // 60} minutes.\n"
            f"If you did not request this code, you can safely ignore this email."
        ),
    }

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": api_key,
            "content-type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        current_app.logger.error("Brevo OTP API failed (%s): %s", exc.code, body)
        return False
    except Exception:
        current_app.logger.exception("Brevo OTP request failed")
        return False


def _send_via_smtp(to_email: str, phone: str, code: str, purpose: str, brand: str) -> bool:
    smtp_host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = (os.getenv("SMTP_USER") or "").strip()
    smtp_pass = (os.getenv("SMTP_PASS") or "").replace(" ", "").strip()

    if not (smtp_host and smtp_user and smtp_pass and to_email):
        return False

    msg = EmailMessage()
    msg["Subject"] = f"{brand} — Your Verification OTP ({code})"
    msg["From"] = f"{brand} <{smtp_user}>"
    msg["To"] = to_email
    msg["Reply-To"] = smtp_user
    msg.set_content(
        f"Hello,\n\n"
        f"Your one-time password (OTP) for {brand} ({purpose}) is: {code}\n"
        f"Mobile number recorded: {phone or 'N/A'}\n\n"
        f"This code expires in {OTP_TTL_SECONDS // 60} minutes.\n"
        f"If you did not request this code, you can safely ignore this email."
    )
    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    return True


def deliver_email_otp(email: str, phone: str, code: str, purpose: str) -> bool:
    brand = current_app.config.get("BRAND_NAME", "Himyagiri Ventures")
    if (os.getenv("BREVO_API_KEY") or "").strip():
        return _send_via_brevo(email, phone, code, purpose, brand)
    return _send_via_smtp(email, phone, code, purpose, brand)


def verify_email_otp_challenge(email: str, code: str, purpose: str) -> tuple[bool, str]:
    ensure_otp_table()
    clean_email = str(email or "").strip().lower()
    clean_code = re.sub(r"\D", "", str(code or ""))

    if not EMAIL_RE.fullmatch(clean_email) or not re.fullmatch(r"[0-9]{6}", clean_code):
        return False, "Valid email address and 6-digit OTP are required."

    now = int(time.time())
    row = db.session.execute(
        text(
            """
            SELECT id, otp_hash, expires_at, attempts
            FROM otp_challenges
            WHERE LOWER(email) = :email AND purpose = :purpose AND verified = 0
            ORDER BY id DESC LIMIT 1
            """
        ),
        {"email": clean_email, "purpose": purpose},
    ).mappings().first()

    if not row:
        return False, "No active Email OTP found. Please click Send OTP first."
    if now > int(row["expires_at"]):
        return False, "OTP expired. Please request a new Email OTP."
    if int(row["attempts"]) >= MAX_OTP_ATTEMPTS:
        return False, "Too many wrong OTP attempts. Please request a new OTP."

    expected_hash = row["otp_hash"]
    actual_hash = hash_otp(clean_email, clean_code)
    if not hmac.compare_digest(expected_hash, actual_hash):
        db.session.execute(
            text("UPDATE otp_challenges SET attempts = attempts + 1 WHERE id = :id"),
            {"id": row["id"]},
        )
        db.session.commit()
        return False, "Incorrect OTP."

    db.session.execute(
        text("UPDATE otp_challenges SET verified = 1 WHERE id = :id"),
        {"id": row["id"]},
    )
    db.session.commit()
    return True, "Verified."


@otp_bp.post("/api/otp/send")
def api_send_otp():
    ensure_otp_table()
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    purpose = str(data.get("purpose") or "booking").strip()[:32]

    if not EMAIL_RE.fullmatch(email):
        return jsonify({"error": "Please enter a valid email address for OTP."}), 400
    if phone and not re.fullmatch(r"[0-9]{10}", phone):
        return jsonify({"error": "Please enter a valid 10-digit mobile number."}), 400

    now = int(time.time())
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    code_hash = hash_otp(email, code)

    db.session.execute(
        text("UPDATE otp_challenges SET verified = 1 WHERE LOWER(email) = :e AND purpose = :pur AND verified = 0"),
        {"e": email, "pur": purpose},
    )
    db.session.execute(
        text(
            """
            INSERT INTO otp_challenges (email, phone, purpose, otp_hash, expires_at, attempts, verified, created_at)
            VALUES (:email, :phone, :purpose, :otp_hash, :expires_at, 0, 0, :created_at)
            """
        ),
        {
            "email": email,
            "phone": phone,
            "purpose": purpose,
            "otp_hash": code_hash,
            "expires_at": now + OTP_TTL_SECONDS,
            "created_at": now,
        },
    )
    db.session.commit()

    delivered = False
    try:
        delivered = deliver_email_otp(email, phone, code, purpose)
    except Exception:
        current_app.logger.exception("Email OTP delivery failed")

    dev_mode = os.getenv("OTP_DEV_MODE", "0") == "1"
    if not delivered and not dev_mode:
        return jsonify({
            "error": "Email OTP failed to send. Set BREVO_API_KEY + OTP_SENDER_EMAIL (recommended on Render), or verify SMTP_USER and your Gmail App Password in SMTP_PASS."
        }), 503

    res = {
        "message": f"6-digit OTP sent to {email}. Expires in {OTP_TTL_SECONDS // 60} min.",
        "expires_in": OTP_TTL_SECONDS,
    }
    if dev_mode and not delivered:
        res["dev_otp"] = code
    return jsonify(res), 200


@otp_bp.post("/api/bookings/verify-otp")
def api_verify_bookings_otp():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    otp = re.sub(r"\D", "", str(data.get("otp") or ""))

    ok, reason = verify_email_otp_challenge(email, otp, "my_bookings")
    if not ok:
        return jsonify({"error": reason}), 401

    from models import Booking, Trek

    q = Booking.query
    if email:
        q = q.filter(Booking.trekker_email.ilike(email))
    elif phone:
        q = q.filter_by(trekker_phone=phone)

    rows = q.order_by(Booking.id.desc()).all()
    bookings_data = []
    for b in rows:
        trek = db.session.get(Trek, b.trek_id) if getattr(b, "trek_id", None) else None
        bookings_data.append(
            {
                "id": b.id,
                "trekker_name": getattr(b, "trekker_name", ""),
                "email": getattr(b, "trekker_email", ""),
                "phone": getattr(b, "trekker_phone", ""),
                "status": getattr(b, "status", "CONFIRMED"),
                "trek_title": trek.title if trek else "",
            }
        )

    return jsonify({"bookings": bookings_data}), 200