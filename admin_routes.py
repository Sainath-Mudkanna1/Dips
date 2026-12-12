import hmac
import os
import secrets
import time
from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from models import db, Trek, Batch, Booking, Review

admin_bp = Blueprint("admin_bp", __name__)

# Generate an ephemeral secret if ADMIN_PASS is omitted so there is no hardcoded default
_EPHEMERAL_PASS = secrets.token_urlsafe(24)
_FAILED_ATTEMPTS = {}
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 300


def _client_key():
    forwarded = request.headers.get("X-Forwarded-For", "")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.remote_addr or "unknown")
    return ip


def _is_locked_out(key):
    record = _FAILED_ATTEMPTS.get(key)
    if not record:
        return False, 0
    lock_until = record.get("lock_until", 0)
    now = time.time()
    if lock_until > now:
        return True, int(lock_until - now)
    if lock_until and lock_until <= now:
        _FAILED_ATTEMPTS.pop(key, None)
    return False, 0


def _record_failure(key):
    now = time.time()
    record = _FAILED_ATTEMPTS.get(key, {"count": 0, "lock_until": 0})
    record["count"] += 1
    if record["count"] >= _MAX_ATTEMPTS:
        record["lock_until"] = now + _LOCKOUT_SECONDS
        record["count"] = 0
    _FAILED_ATTEMPTS[key] = record


def _clear_failures(key):
    _FAILED_ATTEMPTS.pop(key, None)


def is_admin_logged_in():
    return session.get("admin_authed") is True


@admin_bp.before_app_request
def configure_session_security():
    is_prod = os.getenv("FLASK_DEBUG", "false").lower() not in ("1", "true", "yes") or bool(os.getenv("RENDER"))
    current_app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    current_app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    if is_prod:
        current_app.config["SESSION_COOKIE_SECURE"] = True


@admin_bp.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    expected_pass = os.getenv("ADMIN_PASS") or _EPHEMERAL_PASS
    key = _client_key()

    if request.method == "POST" and request.form.get("action") == "login":
        locked, remaining = _is_locked_out(key)
        if locked:
            return render_template(
                "admin.html",
                brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
                authed=False,
                error=f"Too many failed attempts. Try again in {remaining} seconds.",
            ), 429

        submitted = request.form.get("password", "")
        if hmac.compare_digest(submitted.encode("utf-8"), expected_pass.encode("utf-8")):
            _clear_failures(key)
            session.clear()
            session["admin_authed"] = True
            session.permanent = True
            return redirect(url_for("admin_bp.admin_dashboard"))

        _record_failure(key)
        return render_template(
            "admin.html",
            brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
            authed=False,
            error="Incorrect password.",
        ), 401

    if request.form.get("action") == "logout":
        session.clear()
        return redirect(url_for("admin_bp.admin_dashboard"))

    if not is_admin_logged_in():
        return render_template(
            "admin.html",
            brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
            authed=False,
            error=None,
        )

    treks = Trek.query.order_by(Trek.id.desc()).all()
    batches = Batch.query.order_by(Batch.id.desc()).all()
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    reviews = Review.query.order_by(Review.id.desc()).all()
    trek_names = {t.id: t.title for t in Trek.query.all()}

    info = {
        "brand": current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
        "db_uri": current_app.config.get("SQLALCHEMY_DATABASE_URI", "sqlite:///himyagiri.db"),
        "instance_path": current_app.instance_path,
        "trek_count": len(treks),
        "batch_count": len(batches),
        "booking_count": len(bookings),
        "review_count": len(reviews),
    }

    return render_template(
        "admin.html",
        brand=info["brand"],
        authed=True,
        error=None,
        info=info,
        treks=treks,
        batches=batches,
        bookings=bookings,
        reviews=reviews,
        trek_names=trek_names,
    )
