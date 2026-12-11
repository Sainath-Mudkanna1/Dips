import os
import shutil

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

    def test_admin_guard_csv_and_seat_update(self):
        os.environ["ADMIN_KEY"] = "test-secret-key"
        denied = self.client.get("/admin")
        self.assertEqual(denied.status_code, 403)

        allowed = self.client.get("/admin?key=test-secret-key")
        self.assertEqual(allowed.status_code, 200)

        with app.app_context():
            batch_id = Batch.query.first().id

        upd = self.client.post(
            "/admin?key=test-secret-key",
            data={"form_type": "update_batch_seats", "batch_id": batch_id, "seats_left": 25},
        )
        self.assertEqual(upd.status_code, 302)

        with app.app_context():
            self.assertEqual(Batch.query.get(batch_id).seats_left, 25)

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

index_html = """{% extends "base.html" %}
{% block title %}Trek Catalog - {{ brand }}{% endblock %}
{% block content %}
  <div class="card" style="margin-bottom:20px;">
    <form method="get" style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
      <input id="trekSearch" type="search" placeholder="Quick filter treks on page..." />
      <select name="region">
        <option value="">All Regions</option>
        {% for r in regions %}
          <option value="{{ r }}" {% if r == selected_region %}selected{% endif %}>{{ r }}</option>
        {% endfor %}
      </select>
      <select name="difficulty">
        <option value="">All Difficulties</option>
        {% for d in ["Easy-Moderate", "Moderate", "Challenging"] %}
          <option value="{{ d }}" {% if d == selected_difficulty %}selected{% endif %}>{{ d }}</option>
        {% endfor %}
      </select>
      <button type="submit">Filter</button>
      {% if selected_region or selected_difficulty %}
        <a href="/" style="text-decoration:none; font-weight:600; color:#0f766e;">Reset</a>
      {% endif %}
    </form>
  </div>

  {% if treks %}
    <div style="display:grid; gap:16px;">
      {% for t in treks %}
        <div class="card trek-card">
          <div style="display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; align-items:baseline;">
            <h2 style="margin:0;">{{ t.title }}</h2>
            <strong>&#8377;{{ t.price_inr }}</strong>
          </div>
          <p class="meta">{{ t.region }} &bull; {{ t.difficulty }} &bull; {{ t.duration_days }} Days &bull; {{ t.altitude_ft }} ft</p>
          <p>{{ t.summary }}</p>
          <a href="/trek/{{ t.id }}" style="text-decoration:none; font-weight:600; color:#0f766e;">View Itinerary &amp; Batches &rarr;</a>
        </div>
      {% endfor %}
    </div>
  {% else %}
    <div class="card">
      <p>No treks match the selected filters.</p>
      <a href="/" style="text-decoration:none; font-weight:600; color:#0f766e;">Show All Treks</a>
    </div>
  {% endif %}
{% endblock %}
"""

os.makedirs(os.path.join(base, "tests"), exist_ok=True)
os.makedirs(os.path.join(base, "templates"), exist_ok=True)

with open(os.path.join(base, "tests", "test_app.py"), "w", encoding="utf-8") as f:
    f.write(test_app_py)
with open(os.path.join(base, "templates", "index.html"), "w", encoding="utf-8") as f:
    f.write(index_html)

helper_dir = os.path.join(base, "_helper_scripts")
os.makedirs(helper_dir, exist_ok=True)
for fname in os.listdir(base):
    if fname.startswith(("add_", "restore_", "write_")) and fname.endswith(".py"):
        shutil.move(os.path.join(base, fname), os.path.join(helper_dir, fname))

print("Saved tests/test_app.py, updated templates/index.html, and archived generator scripts.")