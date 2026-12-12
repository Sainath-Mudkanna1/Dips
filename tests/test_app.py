import os
import sys
import unittest

project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app, seed_sample_treks
from models import db, Trek, Batch, Booking


class HimyagiriVentureTestCase(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        self.client = app.test_client()
        with app.app_context():
            db.drop_all()
            db.create_all()
            seed_sample_treks()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def test_pages_load(self):
        for path in ["/", "/suggest", "/my-bookings", "/policies", "/health", "/trek/1"]:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Failed on {path}")

    def test_health_endpoint_json(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIsInstance(data, dict)
        self.assertEqual(data.get("status"), "ok")

    def test_404_handled(self):
        res = self.client.get("/trek/999999")
        self.assertEqual(res.status_code, 404)

    def test_duration_filter_query(self):
        for band in ["short", "medium", "long"]:
            res = self.client.get(f"/?duration={band}")
            self.assertEqual(res.status_code, 200)

    def test_region_filter_query(self):
        res = self.client.get("/?region=Himachal+Pradesh")
        self.assertEqual(res.status_code, 200)
        self.assertIn("Hampta Pass Expedition", res.get_data(as_text=True))

    def test_suggest_post_filtering(self):
        res = self.client.post(
            "/suggest",
            data={"max_days": 5, "max_budget": 10000, "difficulty": ""},
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Matching", res.get_data(as_text=True))

    def test_invalid_order_input_rejected(self):
        with app.app_context():
            trek_id = Trek.query.first().id
        bad_res = self.client.post(
            "/api/create-order",
            json={"trek_id": trek_id, "name": "Test User", "phone": "12345"},
        )
        self.assertEqual(bad_res.status_code, 400)

    def test_sold_out_batch_rejected(self):
        with app.app_context():
            batch = Batch.query.first()
            batch.seats_left = 0
            db.session.commit()
            batch_id = batch.id
            trek_id = batch.trek_id

        res = self.client.post(
            "/api/create-order",
            json={"trek_id": trek_id, "batch_id": batch_id, "name": "Rohan Joshi", "phone": "9876543210"},
        )
        self.assertEqual(res.status_code, 400)

    def test_api_treks_endpoint(self):
        res = self.client.get("/api/treks")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertGreaterEqual(data["count"], 3)
        self.assertIn("batches", data["treks"][0])

        filtered = self.client.get("/api/treks?region=Himachal+Pradesh")
        f_data = filtered.get_json()
        self.assertEqual(f_data["count"], 1)
        self.assertEqual(f_data["treks"][0]["title"], "Hampta Pass Expedition")

        diff_filtered = self.client.get("/api/treks?difficulty=Moderate")
        self.assertEqual(diff_filtered.status_code, 200)
        self.assertGreaterEqual(diff_filtered.get_json()["count"], 1)

        combined = self.client.get("/api/treks?region=Himachal+Pradesh&difficulty=Moderate")
        self.assertEqual(combined.status_code, 200)
        self.assertEqual(combined.get_json()["count"], 1)

    def test_admin_add_trek_guard_csv_and_seat_update(self):
        os.environ["ADMIN_KEY"] = "test-secret-key"
        denied = self.client.get("/admin")
        self.assertEqual(denied.status_code, 403)

        allowed = self.client.get("/admin?key=test-secret-key")
        self.assertEqual(allowed.status_code, 200)

        add_t = self.client.post(
            "/admin?key=test-secret-key",
            data={
                "form_type": "add_trek",
                "title": "Valley of Flowers Trail",
                "region": "Uttarakhand",
                "difficulty": "Easy-Moderate",
                "duration_days": 6,
                "altitude_ft": 11500,
                "price_inr": 10999,
                "summary": "Alpine flower valley trek in Garhwal.",
                "itinerary": "Day 1: Govindghat to Ghangaria\nDay 2: Valley of Flowers",
                "inclusions": "Permits, guide, and stay.",
            },
        )
        self.assertEqual(add_t.status_code, 302)

        home_res = self.client.get("/")
        self.assertIn("Valley of Flowers Trail", home_res.get_data(as_text=True))

        with app.app_context():
            trek_id = Trek.query.first().id
            batch_id = Batch.query.first().id

        add_b = self.client.post(
            "/admin?key=test-secret-key",
            data={"form_type": "add_batch", "trek_id": trek_id, "start_date": "2027-02-14", "seats_left": 15},
        )
        self.assertEqual(add_b.status_code, 302)

        upd = self.client.post(
            "/admin?key=test-secret-key",
            data={"form_type": "update_batch_seats", "batch_id": batch_id, "seats_left": 25},
        )
        self.assertEqual(upd.status_code, 302)

        with app.app_context():
            self.assertEqual(db.session.get(Batch, batch_id).seats_left, 25)
            added = Batch.query.filter_by(start_date="2027-02-14").first()
            self.assertIsNotNone(added)
            self.assertEqual(added.seats_left, 15)

        csv_res = self.client.get("/admin/export-bookings.csv?key=test-secret-key")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("booking_id", csv_res.get_data(as_text=True))

        batch_csv = self.client.get("/admin/export-batches.csv?key=test-secret-key")
        self.assertEqual(batch_csv.status_code, 200)
        self.assertIn("batch_id", batch_csv.get_data(as_text=True))

    def test_booking_lookup_receipt_and_idempotent_cancel(self):
        with app.app_context():
            batch = Batch.query.first()
            batch_id = batch.id
            trek_id = batch.trek_id
            initial_seats = batch.seats_left

        order_res = self.client.post(
            "/api/create-order",
            json={
                "trek_id": trek_id,
                "batch_id": batch_id,
                "name": "Aarav Kulkarni",
                "phone": "9876543210",
            },
        )
        self.assertEqual(order_res.status_code, 200)
        booking_id = order_res.get_json()["booking_id"]

        verify_res = self.client.post("/api/verify-payment", json={"booking_id": booking_id})
        self.assertEqual(verify_res.status_code, 200)
        self.assertEqual(verify_res.get_json()["status"], "CONFIRMED_LOCAL_TEST")

        with app.app_context():
            self.assertEqual(db.session.get(Batch, batch_id).seats_left, initial_seats - 1)

        lookup_res = self.client.post("/my-bookings", data={"phone": "9876543210"})
        self.assertEqual(lookup_res.status_code, 200)
        self.assertIn(f"#{booking_id}", lookup_res.get_data(as_text=True))

        receipt_res = self.client.get(f"/receipt/{booking_id}")
        self.assertEqual(receipt_res.status_code, 200)
        self.assertIn("Aarav Kulkarni", receipt_res.get_data(as_text=True))

        cancel_res = self.client.post(f"/cancel-booking/{booking_id}")
        self.assertEqual(cancel_res.status_code, 302)

        repeat_cancel = self.client.post(f"/cancel-booking/{booking_id}")
        self.assertEqual(repeat_cancel.status_code, 302)

        cancelled_lookup = self.client.post("/my-bookings", data={"phone": "9876543210"})
        self.assertIn("CANCELLED", cancelled_lookup.get_data(as_text=True))

        with app.app_context():
            self.assertEqual(db.session.get(Booking, booking_id).status, "CANCELLED")
            self.assertEqual(db.session.get(Batch, batch_id).seats_left, initial_seats)


if __name__ == "__main__":
    unittest.main()
