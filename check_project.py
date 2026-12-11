import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

required_files = [
    "app.py",
    "models.py",
    "routes.py",
    "requirements.txt",
    ".env",
    ".gitignore",
    "Procfile",
    "render.yaml",
    "static/css/style.css",
    "static/js/trek_ui.js",
    "templates/base.html",
    "templates/index.html",
    "templates/trek_detail.html",
    "templates/suggest.html",
    "templates/my_bookings.html",
    "templates/admin.html",
    "templates/error.html",
]

missing = [f for f in required_files if not os.path.exists(os.path.join(project_dir, f))]
if missing:
    print("Missing files:", missing)
    sys.exit(1)

from app import app, seed_sample_treks
from models import db, Trek, Batch, Booking

with app.app_context():
    db.create_all()
    seed_sample_treks()
    trek_count = Trek.query.count()
    batch_count = Batch.query.count()
    booking_count = Booking.query.count()

client = app.test_client()
routes_to_check = ["/", "/suggest", "/my-bookings", "/admin", "/health", "/trek/1"]
statuses = {path: client.get(path).status_code for path in routes_to_check}

print(f"Files check: OK ({len(required_files)} core files present)")
print(f"DB counts: Treks={trek_count}, Batches={batch_count}, Bookings={booking_count}")
print("Route statuses:", statuses)