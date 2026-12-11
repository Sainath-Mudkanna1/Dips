import os

base = os.path.dirname(os.path.abspath(__file__))

trek_ui_js = """document.addEventListener("DOMContentLoaded", function () {
  const searchInput = document.getElementById("trekSearch");
  const cards = document.querySelectorAll(".trek-card");
  if (!searchInput || !cards.length) return;

  searchInput.addEventListener("input", function () {
    const q = searchInput.value.trim().toLowerCase();
    cards.forEach(function (card) {
      const text = card.textContent.toLowerCase();
      card.style.display = text.includes(q) ? "" : "none";
    });
  });
});
"""

base_html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{% block title %}{{ brand }}{% endblock %}</title>
  <link rel="stylesheet" href="{{ url_for('static', filename='css/style.css') }}" />
</head>
<body>
  <header class="site-header">
    <div class="header-inner">
      <div>
        <a href="/" class="brand-logo">{{ brand }}</a>
        <p class="tagline">Himalayan expeditions, Sahyadri trails &amp; batch departures</p>
      </div>
      <nav class="nav-links">
        <a href="/">Catalog</a>
        <a href="/suggest">Suggest a Trek</a>
        <a href="/my-bookings">My Bookings</a>
        <a href="/admin">Admin</a>
      </nav>
    </div>
  </header>

  <main class="container">
    {% block content %}{% endblock %}
  </main>

  <footer class="site-footer">
    <p>{{ brand }} &bull; Trek &amp; Expedition Platform</p>
  </footer>

  <script src="{{ url_for('static', filename='js/trek_ui.js') }}"></script>
  {% block scripts %}{% endblock %}
</body>
</html>
"""

error_html = """{% extends "base.html" %}
{% block title %}Error {{ code }} - {{ brand }}{% endblock %}
{% block content %}
  <div class="card">
    <h2>Error {{ code }}</h2>
    <p>{{ message }}</p>
    <a href="/" style="text-decoration:none; font-weight:600; color:#0f766e;">&larr; Return to Trek Catalog</a>
  </div>
{% endblock %}
"""

os.makedirs(os.path.join(base, "static", "js"), exist_ok=True)
os.makedirs(os.path.join(base, "templates"), exist_ok=True)

with open(os.path.join(base, "static", "js", "trek_ui.js"), "w", encoding="utf-8") as f:
    f.write(trek_ui_js)
with open(os.path.join(base, "templates", "base.html"), "w", encoding="utf-8") as f:
    f.write(base_html)
with open(os.path.join(base, "templates", "error.html"), "w", encoding="utf-8") as f:
    f.write(error_html)

print("Restored static/js/trek_ui.js, templates/base.html, and templates/error.html.")