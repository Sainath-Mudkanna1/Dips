from flask import Blueprint, current_app, redirect, render_template, request, url_for
from models import db, Trek, Batch, Booking, Review

admin_bp = Blueprint("admin_bp", __name__)


@admin_bp.route("/admin", methods=["GET"])
def admin_dashboard():
    treks = Trek.query.order_by(Trek.id.desc()).all()
    batches = Batch.query.order_by(Batch.id.desc()).all()
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    reviews = Review.query.order_by(Review.id.desc()).all()
    trek_names = {t.id: t.title for t in Trek.query.all()}

    backend_info = {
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
        brand=backend_info["brand"],
        info=backend_info,
        treks=treks,
        batches=batches,
        bookings=bookings,
        reviews=reviews,
        trek_names=trek_names,
    )


@admin_bp.route("/admin/treks/add", methods=["POST"])
def admin_add_trek():
    title = request.form.get("title", "").strip()
    region = request.form.get("region", "").strip()
    difficulty = request.form.get("difficulty", "Moderate").strip()
    summary = request.form.get("summary", "").strip()
    itinerary = request.form.get("itinerary", "").strip()
    inclusions = request.form.get("inclusions", "").strip()

    try:
        duration_days = max(1, int(request.form.get("duration_days", 4)))
        altitude_ft = max(0, int(request.form.get("altitude_ft", 8000)))
        price_inr = max(100, int(request.form.get("price_inr", 5999)))
    except ValueError:
        return redirect(url_for("admin_bp.admin_dashboard"))

    if title and region and summary:
        trek = Trek(
            title=title,
            region=region,
            difficulty=difficulty,
            duration_days=duration_days,
            altitude_ft=altitude_ft,
            price_inr=price_inr,
            summary=summary,
            itinerary=itinerary or "Day 1: Arrival at base and orientation.\nDay 2: Trail ascent and camp stay.\nDay 3: Return and departure.",
            inclusions=inclusions or "Trek leader, stay, meals during trek, and basic first-aid.",
        )
        db.session.add(trek)
        db.session.commit()

    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/treks/<int:trek_id>/delete", methods=["POST"])
def admin_delete_trek(trek_id):
    trek = db.session.get(Trek, trek_id)
    if trek:
        db.session.delete(trek)
        db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/add", methods=["POST"])
def admin_add_batch():
    start_date = request.form.get("start_date", "").strip()
    try:
        trek_id = int(request.form.get("trek_id", 0))
        seats_left = max(1, int(request.form.get("seats_left", 15)))
    except ValueError:
        return redirect(url_for("admin_bp.admin_dashboard"))

    if db.session.get(Trek, trek_id) and start_date:
        db.session.add(Batch(trek_id=trek_id, start_date=start_date, seats_left=seats_left))
        db.session.commit()

    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/<int:batch_id>/delete", methods=["POST"])
def admin_delete_batch(batch_id):
    batch = db.session.get(Batch, batch_id)
    if batch:
        db.session.delete(batch)
        db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/reviews/<int:review_id>/delete", methods=["POST"])
def admin_delete_review(review_id):
    review = db.session.get(Review, review_id)
    if review:
        db.session.delete(review)
        db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))
