import os

base = os.path.dirname(os.path.abspath(__file__))

readme_md = """# Himyagiri Venture

Flask + SQLAlchemy trek booking platform featuring catalog filtering, itinerary detail pages, batch seat counts, /suggest trek matching, /my-bookings lookup and cancellation with seat release, /receipt/<int:booking_id> booking summaries, CSV exports, and Razorpay signature verification.

## Quick Run (Windows PowerShell)

1. Open PowerShell in: D:\\Desktop\\Himyagiri Venture\\himyagiri_venture
2. Run project check:
   & "C:\\Users\\Sainath\\AppData\\Local\\Python\\pythoncore-3.15-64\\python.exe" check_project.py
3. Start Flask app:
   & "C:\\Users\\Sainath\\AppData\\Local\\Python\\pythoncore-3.15-64\\python.exe" app.py

## Production Start

gunicorn app:app
"""

requirements_txt = """flask
flask-sqlalchemy
python-dotenv
razorpay
gunicorn
"""

receipt_html = """{% extends "base.html" %}
{% block title %}Booking #{{ booking.id }} - {{ brand }}{% endblock %}
{% block content %}
  <div class="card" style="max-width:640px;">
    <h2>Booking Summary &mdash; #{{ booking.id }}</h2>
    <p><strong>Trekker Name:</strong> {{ booking.trekker_name }}</p>
    <p><strong>Phone:</strong> {{ booking.trekker_phone }}</p>
    <p><strong>Trek:</strong> {{ trek.title }} ({{ trek.region }})</p>
    {% if batch %}
      <p><strong>Departure Batch:</strong> {{ batch.start_date }}</p>
    {% endif %}
    <p><strong>Amount:</strong> &#8377;{{ trek.price_inr }}</p>
    <p><strong>Status:</strong> <strong>{{ booking.status }}</strong></p>
    {% if booking.razorpay_order_id %}
      <p><strong>Razorpay Order ID:</strong> {{ booking.razorpay_order_id }}</p>
    {% endif %}
    <div style="margin-top:16px; display:flex; gap:12px; flex-wrap:wrap;">
      <button type="button" onclick="window.print()">Print / Save PDF</button>
      <a href="/my-bookings" style="align-self:center; text-decoration:none; font-weight:600; color:#0f766e;">Go to My Bookings &rarr;</a>
    </div>
  </div>
{% endblock %}
"""

receipt_route = """
@main_bp.route("/receipt/<int:booking_id>")
def booking_receipt(booking_id):
    booking = Booking.query.get_or_404(booking_id)
    trek = Trek.query.get_or_404(booking.trek_id)
    batch = Batch.query.get(booking.batch_id) if booking.batch_id else None
    return render_template(
        "receipt.html",
        brand=current_app.config["BRAND_NAME"],
        booking=booking,
        trek=trek,
        batch=batch
    )
"""

routes_path = os.path.join(base, "routes.py")
if os.path.exists(routes_path):
    with open(routes_path, "r", encoding="utf-8") as f:
        routes_text = f.read()
    if "/receipt/<int:booking_id>" not in routes_text:
        marker = '@main_bp.app_errorhandler(404)'
        if marker in routes_text:
            routes_text = routes_text.replace(marker, receipt_route + "\n" + marker, 1)
        else:
            routes_text = routes_text + receipt_route
        with open(routes_path, "w", encoding="utf-8") as f:
            f.write(routes_text)

os.makedirs(os.path.join(base, "templates"), exist_ok=True)
with open(os.path.join(base, "README.md"), "w", encoding="utf-8") as f:
    f.write(readme_md)
with open(os.path.join(base, "requirements.txt"), "w", encoding="utf-8") as f:
    f.write(requirements_txt)
with open(os.path.join(base, "templates", "receipt.html"), "w", encoding="utf-8") as f:
    f.write(receipt_html)

print("Saved README.md, requirements.txt, templates/receipt.html, and /receipt/<int:booking_id> route.")