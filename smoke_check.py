import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Batch


def main():
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    client = app.test_client()

    with app.app_context():
        db.create_all()
        seed_sample_treks()
        batch = Batch.query.first()
        batch_id = batch.id if batch else None
        trek_id = batch.trek_id if batch else 1

    r_home = client.get("/")
    r_api = client.get("/api/treks")
    r_order = client.post(
        "/api/create-order",
        json={"trek_id": trek_id, "batch_id": batch_id, "name": "Smoke Tester", "phone": "9876543210"},
    )
    booking_id = r_order.get_json().get("booking_id") if r_order.status_code == 200 else None
    r_verify = client.post("/api/verify-payment", json={"booking_id": booking_id}) if booking_id else None
    r_receipt = client.get(f"/receipt/{booking_id}") if booking_id else None

    print("GET /               ->", r_home.status_code)
    print("GET /api/treks      ->", r_api.status_code, "count=", r_api.get_json().get("count"))
    print("POST /api/create-order ->", r_order.status_code, "booking_id=", booking_id)
    if r_verify:
        print("POST /api/verify-payment ->", r_verify.status_code, "status=", r_verify.get_json().get("status"))
    if r_receipt:
        print("GET /receipt/<id>   ->", r_receipt.status_code)

    with app.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


if __name__ == "__main__":
    main()
