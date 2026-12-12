from flask import Blueprint, current_app, jsonify, render_template, request
from models import db, Trek, Review

reviews_bp = Blueprint("reviews_bp", __name__)


@reviews_bp.route("/api/reviews", methods=["GET"])
def get_reviews():
    trek_id = request.args.get("trek_id", type=int)
    min_rating = request.args.get("rating", type=int)

    q = Review.query
    if trek_id:
        q = q.filter(Review.trek_id == trek_id)
    if min_rating:
        q = q.filter(Review.rating >= min_rating)

    trek_map = {t.id: t.title for t in Trek.query.all()}
    rows = q.order_by(Review.created_at.desc(), Review.id.desc()).all()

    return jsonify({
        "count": len(rows),
        "reviews": [
            {
                "id": r.id,
                "trek_id": r.trek_id,
                "trek_title": trek_map.get(r.trek_id, f"Trek #{r.trek_id}"),
                "reviewer_name": r.reviewer_name,
                "rating": r.rating,
                "comment": r.comment,
                "created_at": r.created_at.strftime("%Y-%m-%d") if r.created_at else "",
            }
            for r in rows
        ],
    }), 200


@reviews_bp.route("/api/reviews", methods=["POST"])
def create_review():
    payload = request.get_json(silent=True) or request.form
    trek_id = payload.get("trek_id")
    name = str(payload.get("reviewer_name", "")).strip()
    comment = str(payload.get("comment", "")).strip()
    try:
        trek_id_int = int(trek_id)
        rating_int = int(payload.get("rating", 5))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid trek or rating."}), 400

    if not name or len(name) < 2:
        return jsonify({"error": "Please enter your name."}), 400
    if not comment or len(comment) < 5:
        return jsonify({"error": "Please write at least 5 characters in your review."}), 400
    if rating_int < 1 or rating_int > 5:
        return jsonify({"error": "Rating must be between 1 and 5."}), 400

    trek = db.session.get(Trek, trek_id_int)
    if not trek:
        return jsonify({"error": "Selected trek was not found."}), 404

    review = Review(
        trek_id=trek.id,
        reviewer_name=name,
        rating=rating_int,
        comment=comment,
    )
    db.session.add(review)
    db.session.commit()

    return jsonify({
        "id": review.id,
        "trek_id": review.trek_id,
        "trek_title": trek.title,
        "reviewer_name": review.reviewer_name,
        "rating": review.rating,
        "comment": review.comment,
        "created_at": review.created_at.strftime("%Y-%m-%d") if review.created_at else "",
    }), 201
