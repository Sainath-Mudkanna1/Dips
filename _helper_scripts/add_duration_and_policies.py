import os

base = os.getcwd()
routes_path = os.path.join(base, "routes.py")
with open(routes_path, "r", encoding="utf-8") as f:
    text = f.read()

old_home = """@main_bp.route("/")
def home():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    query = Trek.query
    if region:
        query = query.filter(Trek.region == region)
    if difficulty:
        query = query.filter(Trek.difficulty == difficulty)
    treks = query.all()
    regions = [r[0] for r in db.session.query(Trek.region).distinct().all()]
    return render_template(
        "index.html",
        brand=current_app.config["BRAND_NAME"],
        treks=treks,
        regions=regions,
        selected_region=region,
        selected_difficulty=difficulty
    )"""

new_home = """@main_bp.route("/")
def home():
    region = request.args.get("region", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    duration_band = request.args.get("duration", "").strip()
    query = Trek.query
    if region:
        query = query.filter(Trek.region == region)
    if difficulty:
        query = query.filter(Trek.difficulty == difficulty)
    if duration_band == "short":
        query = query.filter(Trek.duration_days <= 4)
    elif duration_band == "medium":
        query = query.filter(Trek.duration_days >= 5, Trek.duration_days <= 7)
    elif duration_band == "long":
        query = query.filter(Trek.duration_days >= 8)
    treks = query.all()
    regions = [r[0] for r in db.session.query(Trek.region).distinct().all()]
    return render_template(
        "index.html",
        brand=current_app.config["BRAND_NAME"],
        treks=treks,
        regions=regions,
        selected_region=region,
        selected_difficulty=difficulty,
        selected_duration=duration_band
    )"""

if old_home in text:
    text = text.replace(old_home, new_home, 1)

policy_route = """
@main_bp.route("/policies")
def policies():
    return render_template("policies.html", brand=current_app.config["BRAND_NAME"])
"""

if '@main_bp.route("/policies")' not in text:
    marker = '@main_bp.app_errorhandler(404)'
    if marker in text:
        text = text.replace(marker, policy_route + "\n" + marker, 1)
    else:
        text = text + policy_route

with open(routes_path, "w", encoding="utf-8") as f:
    f.write(text)

print("Updated home route with duration filter and added /policies route.")
