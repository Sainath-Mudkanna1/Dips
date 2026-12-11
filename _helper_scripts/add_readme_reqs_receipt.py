import os

base = os.path.dirname(os.path.abspath(__file__))

readme_md = """# Himyagiri Venture

Flask + SQLAlchemy trek booking and expedition platform with region/difficulty catalog filtering, day-by-day itineraries, departure batch seat tracking, `/suggest` trek matching, `/my-bookings` lookup/cancellation with seat release, CSV booking export, and Razorpay order/signature verification.

## Project Structure

- `app.py` — Flask app setup, database initialization, sample trek seeding, and `/health` endpoint.
- `models.py` — `Trek`, `Batch`, and `Booking` SQLAlchemy models.
- `routes.py` — Blueprint routes for catalog, trek details, trek matcher, bookings, receipt, CSV export, admin, and Razorpay endpoints.
- `templates/` — Jinja2 templates (`base.html`, `index.html`, `trek_detail.html`, `suggest.html`, `my_bookings.html`, `receipt.html`, `admin.html`, `error.html`).
- `static/` — CSS (`style.css`) and frontend script (`trek_ui.js`).
- `Procfile` & `render.yaml` — Gunicorn production process and Render service configuration.

## Environment Variables (`.env`)

```env
APP_NAME=Himyagiri Venture
SECRET_KEY=change-this-secret
ADMIN_KEY=himyagiri-admin-123
RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=