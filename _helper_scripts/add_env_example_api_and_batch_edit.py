import os

base = os.path.dirname(os.path.abspath(__file__))

env_example_content = """APP_NAME=Himyagiri Venture
SECRET_KEY=replace-with-a-strong-random-key
ADMIN_KEY=replace-with-your-admin-key
RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
DATABASE_URL=sqlite:///himyagiri.db
"""

routes_path = os.path.join(base, "routes.py")
if os.path.exists(routes_path):
    with open(routes_path, "r", encoding="utf-8") as f:
        routes_text = f.read()

    if 'form_type == "update_batch_seats"' not in routes_text:
        seat_update_block = """    if request.method == "POST" and request.form.get("form_type") == "update_batch_seats":
        batch = Batch.query.get_or_404(int(request.form["batch_id"]))
        batch.seats_left = max(0, int(request.form["seats_left"]))
        db.session.commit()
        return redirect(url_for("main.admin_panel", key=request.args.get("key", "")))

"""
        target = '    treks = Trek.query.all()'
        if target in routes_text:
            routes_text = routes_text.replace(target, seat_update_block + target, 1)

    if "/api/treks" not in routes_text:
        api_treks_route = """
@main_bp.route("/api/treks")
def api_treks():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    q = Trek.query
    if region:
        q = q.filter(Trek.region == region)
    if difficulty:
        q = q.filter(Trek.difficulty == difficulty)
    payload = []
    for t in q.all():
        payload.append({
            "id": t.id,
            "title": t.title,
            "region": t.region,
            "difficulty": t.difficulty,
            "duration_days": t.duration_days,
            "altitude_ft": t.altitude_ft,
            "price_inr": t.price_inr,
            "batches": [
                {"id": b.id, "start_date": b.start_date, "seats_left": b.seats_left}
                for b in t.batches
            ]
        })
    return jsonify({"count": len(payload), "treks": payload})
"""
        marker = '@main_bp.app_errorhandler(404)'
        if marker in routes_text:
            routes_text = routes_text.replace(marker, api_treks_route + "\n" + marker, 1)
        else:
            routes_text = routes_text + api_treks_route

    with open(routes_path, "w", encoding="utf-8") as f:
        f.write(routes_text)

admin_html = """{% extends "base.html" %}
{% block title %}Admin - {{ brand }}{% endblock %}
{% block content %}
  <div class="card" style="margin-bottom:24px;">
    <h2>Add New Trek</h2>
    <form method="post" style="display:grid; gap:10px; max-width:600px;">
      <input type="hidden" name="form_type" value="add_trek" />
      <input name="title" placeholder="Trek Title" required />
      <input name="region" placeholder="Region (e.g., Himachal Pradesh)" required />
      <input name="difficulty" placeholder="Difficulty (Easy-Moderate / Moderate / Challenging)" required />
      <input name="duration_days" type="number" placeholder="Duration in Days" required />
      <input name="altitude_ft" type="number" placeholder="Max Altitude (ft)" required />
      <input name="price_inr" type="number" placeholder="Price in INR" required />
      <textarea name="summary" rows="2" placeholder="Short summary"></textarea>
      <textarea name="itinerary" rows="4" placeholder="One day per line (Day 1: ...)"></textarea>
      <textarea name="inclusions" rows="2" placeholder="What is included"></textarea>
      <button type="submit">Publish Trek</button>
    </form>
  </div>

  <div class="card" style="margin-bottom:24px;">
    <h2>Add Departure Batch</h2>
    <form method="post" style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
      <input type="hidden" name="form_type" value="add_batch" />
      <select name="trek_id">
        {% for t in treks %}
          <option value="{{ t.id }}">{{ t.title }}</option>
        {% endfor %}
      </select>
      <input name="start_date" type="date" required />
      <input name="seats_left" type="number" value="15" min="1" required />
      <button type="submit">Add Batch</button>
    </form>
  </div>

  <div class="card" style="margin-bottom:24px;">
    <h2>Update Existing Batch Seats</h2>
    <form method="post" style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
      <input type="hidden" name="form_type" value="update_batch_seats" />
      <select name="batch_id">
        {% for t in treks %}
          {% for b in t.batches %}
            <option value="{{ b.id }}">{{ t.title }} &mdash; {{ b.start_date }} (Current: {{ b.seats_left }} seats)</option>
          {% endfor %}
        {% endfor %}
      </select>
      <input name="seats_left" type="number" value="15" min="0" required />
      <button type="submit">Save Seats</button>
    </form>
  </div>

  <div class="card">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
      <h2>Recent Booking Enquiries ({{ bookings|length }})</h2>
      <a href="/admin/export-bookings.csv" style="text-decoration:none; font-weight:600; color:#0f766e;">Download CSV</a>
    </div>
    <ul>
      {% for b in bookings %}
        <li>#{{ b.id }} &mdash; {{ b.trekker_name }} ({{ b.trekker_phone }}) &mdash; Trek ID: {{ b.trek_id }} &mdash; Batch ID: {{ b.batch_id or "N/A" }} &mdash; {{ b.status }}</li>
      {% endfor %}
    </ul>
  </div>
{% endblock %}
"""

os.makedirs(os.path.join(base, "templates"), exist_ok=True)
with open(os.path.join(base, ".env.example"), "w", encoding="utf-8") as f:
    f.write(env_example_content)
with open(os.path.join(base, "templates", "admin.html"), "w", encoding="utf-8") as f:
    f.write(admin_html)

print("Saved .env.example, /api/treks route, and batch seat update form.")