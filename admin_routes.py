import os
from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from models import db, Trek, Batch, Booking, Review

admin_bp = Blueprint("admin_bp", __name__)


def is_admin_logged_in():
    return session.get("admin_authed") is True


@admin_bp.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    expected_pass = os.getenv("ADMIN_PASS", "admin123")

    if request.method == "POST" and request.form.get("action") == "login":
        if request.form.get("password", "") == expected_pass:
            session["admin_authed"] = True
            return redirect(url_for("admin_bp.admin_dashboard"))
        return render_template("admin.html", brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"), authed=False, error="Incorrect password."), 401

    if request.form.get("action") == "logout":
        session.pop("admin_authed", None)
        return redirect(url_for("admin_bp.admin_dashboard"))

    if not is_admin_logged_in():
        return render_template("admin.html", brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"), authed=False, error=None)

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
