import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import time
import urllib.request
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text
from models import db

otp_bp = Blueprint("otp_bp", __name__)

OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", "300"))  # 5 minutes
MAX_OTP_ATTEMPTS = int(os.getenv("MAX_OTP_ATTEMPTS", "5"))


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
                    phone TEXT NOT NULL,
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
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def hash_otp(phone: str, code: str) -> str:
    secret = current_app.config.get("SECRET_KEY", "dev-secret")
    raw = f"{secret}:{phone}:{code}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def deliver_otp(phone: str, email: str, code: str, purpose: str) -> bool:
    sent = False

    webhook_url = os.getenv("OTP_WEBHOOK_URL", "").strip()
    if webhook_url:
        payload = json.dumps({"phone": phone, "otp": code, "purpose": purpose}).encode("utf-8")
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            if 200 <= resp.status < 300:
                sent = True

    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    if smtp_host and smtp_user and smtp_pass and email:
        brand = current_app.config.get("BRAND_NAME", "Himyagiri Ventures")
        msg = EmailMessage()
        msg["Subject"] = f"{brand} — Your Verification OTP ({code})"
        msg["From"] = smtp_user
        msg["To"] = email
        msg.set_content(
            f"Your one-time password (OTP) for {brand} ({purpose}) is: {code}\n"
            f"This code expires in {OTP_TTL_SECONDS // 60} minutes."
        )
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        sent = True

    return sent


def verify_otp_challenge(phone: str, code: str, purpose: str) -> tuple[bool, str]:
    ensure_otp_table()
    clean_phone = re.sub(r"\D", "", str(phone or ""))
    clean_code = re.sub(r"\D", "", str(code or ""))

    if not re.fullmatch(r"[0-9]{10}", clean_phone) or not re.fullmatch(r"[0-9]{6}", clean_code):
        return False, "Valid 10-digit phone number and 6-digit OTP are required."

    now = int(time.time())
    row = db.session.execute(
        text(
            """
            SELECT id, otp_hash, expires_at, attempts
            FROM otp_challenges
            WHERE phone = :phone AND purpose = :purpose AND verified = 0
            ORDER BY id DESC LIMIT 1
            """
        ),
        {"phone": clean_phone, "purpose": purpose},
    ).mappings().first()

    if not row:
        return False, "No active OTP request found. Please click Send OTP first."
    if now > int(row["expires_at"]):
        return False, "OTP expired. Please request a new OTP."
    if int(row["attempts"]) >= MAX_OTP_ATTEMPTS:
        return False, "Too many wrong OTP attempts. Please request a new OTP."

    expected_hash = row["otp_hash"]
    actual_hash = hash_otp(clean_phone, clean_code)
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
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    email = str(data.get("email") or "").strip()
    purpose = str(data.get("purpose") or "booking").strip()[:32]

    if not re.fullmatch(r"[0-9]{10}", phone):
        return jsonify({"error": "Please enter a valid 10-digit phone number."}), 400

    now = int(time.time())
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    code_hash = hash_otp(phone, code)

    db.session.execute(
        text("UPDATE otp_challenges SET verified = 1 WHERE phone = :p AND purpose = :pur AND verified = 0"),
        {"p": phone, "pur": purpose},
    )
    db.session.execute(
        text(
            """
            INSERT INTO otp_challenges (phone, purpose, otp_hash, expires_at, attempts, verified, created_at)
            VALUES (:phone, :purpose, :otp_hash, :expires_at, 0, 0, :created_at)
            """
        ),
        {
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
        delivered = deliver_otp(phone, email, code, purpose)
    except Exception as exc:
        current_app.logger.warning("OTP delivery failed: %s", exc)

    dev_mode = os.getenv("OTP_DEV_MODE", "0") == "1"
    if not delivered and not dev_mode:
        return jsonify({
            "error": "OTP provider not configured. Set SMTP_* or OTP_WEBHOOK_URL (or OTP_DEV_MODE=1 for testing)."
        }), 503

    res = {
        "message": f"6-digit OTP sent for {phone}. Expires in {OTP_TTL_SECONDS // 60} min.",
        "expires_in": OTP_TTL_SECONDS,
    }
    if dev_mode and not delivered:
        res["dev_otp"] = code
    return jsonify(res), 200


@otp_bp.post("/api/bookings/verify-otp")
def api_verify_bookings_otp():
    data = request.get_json(silent=True) or {}
    phone = re.sub(r"\D", "", str(data.get("phone") or ""))
    otp = re.sub(r"\D", "", str(data.get("otp") or ""))

    ok, reason = verify_otp_challenge(phone, otp, "my_bookings")
    if not ok:
        return jsonify({"error": reason}), 401

    from models import Booking, Trek

    rows = Booking.query.filter_by(trekker_phone=phone).order_by(Booking.id.desc()).all()
    bookings_data = []
    for b in rows:
        trek = db.session.get(Trek, b.trek_id) if getattr(b, "trek_id", None) else None
        bookings_data.append(
            {
                "id": b.id,
                "trekker_name": getattr(b, "trekker_name", ""),
                "phone": getattr(b, "trekker_phone", ""),
                "status": getattr(b, "status", "CONFIRMED"),
                "trek_title": trek.title if trek else "",
            }
        )

    return jsonify({"bookings": bookings_data}), 200