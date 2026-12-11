import os

base = os.path.dirname(os.path.abspath(__file__))

test_app_py = """import os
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

    def test_pages_load(self):
        for path in ["/", "/suggest", "/my-bookings", "/health", "/trek/1"]:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Failed on {path}")

    def test_admin_guard_and_csv(self):
        os.environ["ADMIN_KEY"] = "test-secret-key"
        denied = self.client.get("/admin")
        self.assertEqual(denied.status_code, 403)

        allowed = self.client.get("/admin?key=test-secret-key")
        self.assertEqual(allowed.status_code, 200)

        csv_res = self.client.get("/admin/export-bookings.csv?key=test-secret-key")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("booking_id", csv_res.get_data(as_text=True))

    def test_booking_receipt_and_cancel_releases_seat(self):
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

        with app.app_context():
            self.assertEqual(Batch.query.get(batch_id).seats_left, initial_seats - 1)

        receipt_res = self.client.get(f"/receipt/{booking_id}")
        self.assertEqual(receipt_res.status_code, 200)
        self.assertIn("Aarav Kulkarni", receipt_res.get_data(as_text=True))

        cancel_res = self.client.post(f"/cancel-booking/{booking_id}")
        self.assertEqual(cancel_res.status_code, 302)

        with app.app_context():
            self.assertEqual(Booking.query.get(booking_id).status, "CANCELLED")
            self.assertEqual(Batch.query.get(batch_id).seats_left, initial_seats)


if __name__ == "__main__":
    unittest.main()
"""

my_bookings_html = """{% extends "base.html" %}
{% block title %}My Bookings - {{ brand }}{% endblock %}
{% block content %}
  <div class="card" style="margin-bottom:20px;">
    <form method="post" style="display:flex; gap:10px; flex-wrap:wrap;">
      <input type="tel" name="phone" value="{{ phone }}" placeholder="Enter mobile number used during booking" required />
      <button type="submit">Find Bookings</button>
    </form>
  </div>

  {% for b in bookings %}
    <div class="card" style="margin-bottom:14px;">
      <strong>Booking #{{ b.id }}</strong> &mdash; Trek ID: {{ b.trek_id }} &bull; Status: <strong>{{ b.status }}</strong>
      <div class="meta">Trekker: {{ b.trekker_name }} ({{ b.trekker_phone }})</div>
      <div style="margin-top:10px; display:flex; gap:12px; align-items:center; flex-wrap:wrap;">
        <a href="/receipt/{{ b.id }}" style="text-decoration:none; font-weight:600; color:#0f766e;">View Receipt</a>
        {% if b.status != "CANCELLED" %}
          <form method="post" action="/cancel-booking/{{ b.id }}" style="margin:0;">
            <button type="submit">Cancel Booking &amp; Release Seat</button>
          </form>
        {% endif %}
      </div>
    </div>
  {% endfor %}
{% endblock %}
"""

gitignore_content = """__pycache__/
*.py[cod]
.env
instance/
.venv/
venv/
*.db
"""

os.makedirs(os.path.join(base, "tests"), exist_ok=True)
os.makedirs(os.path.join(base, "templates"), exist_ok=True)

with open(os.path.join(base, "tests", "test_app.py"), "w", encoding="utf-8") as f:
    f.write(test_app_py)
with open(os.path.join(base, "templates", "my_bookings.html"), "w", encoding="utf-8") as f:
    f.write(my_bookings_html)
with open(os.path.join(base, ".gitignore"), "w", encoding="utf-8") as f:
    f.write(gitignore_content)

print("Saved tests/test_app.py, updated templates/my_bookings.html, and updated .gitignore.")