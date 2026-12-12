import os

base = os.getcwd()
routes_path = os.path.join(base, "routes.py")
with open(routes_path, "r", encoding="utf-8") as f:
    routes_text = f.read()

batch_csv_route = """
@main_bp.route("/admin/export-batches.csv")
def export_batches_csv():
    if not is_admin_authorized():
        return jsonify({"error": "Unauthorized"}), 403
    batches = Batch.query.order_by(Batch.id.asc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["batch_id", "trek_id", "start_date", "seats_left"])
    for b in batches:
        writer.writerow([b.id, b.trek_id, b.start_date, b.seats_left])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=himyagiri_batches.csv"}
    )
"""

if "/admin/export-batches.csv" not in routes_text:
    marker = '@main_bp.route("/api/treks")'
    if marker in routes_text:
        routes_text = routes_text.replace(marker, batch_csv_route + "\n" + marker, 1)
    else:
        routes_text = routes_text + batch_csv_route
    with open(routes_path, "w", encoding="utf-8") as f:
        f.write(routes_text)

admin_path = os.path.join(base, "templates", "admin.html")
if os.path.exists(admin_path):
    with open(admin_path, "r", encoding="utf-8") as f:
        admin_text = f.read()
    old_link = '<a href="/admin/export-bookings.csv" style="text-decoration:none; font-weight:600; color:#0f766e;">Download CSV</a>'
    new_links = (
        '<div style="display:flex; gap:14px; flex-wrap:wrap;">'
        '<a href="/admin/export-bookings.csv" style="text-decoration:none; font-weight:600; color:#0f766e;">Bookings CSV</a>'
        '<a href="/admin/export-batches.csv" style="text-decoration:none; font-weight:600; color:#0f766e;">Batches CSV</a>'
        '</div>'
    )
    if old_link in admin_text and "/admin/export-batches.csv" not in admin_text:
        admin_text = admin_text.replace(old_link, new_links, 1)
        with open(admin_path, "w", encoding="utf-8") as f:
            f.write(admin_text)

print("Added /admin/export-batches.csv route and admin link.")
