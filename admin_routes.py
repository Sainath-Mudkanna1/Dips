import hmac
import os
import re
import secrets
import time
from pathlib import Path
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for
from google import genai
from openai import OpenAI
from models import db, Trek, Batch, Booking, Review

admin_bp = Blueprint("admin_bp", __name__)

_EPHEMERAL_PASS = secrets.token_urlsafe(24)
_FAILED_ATTEMPTS = {}
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 300

ALLOWED_EDITABLE_EXTS = {".html", ".css", ".js", ".py", ".txt", ".json", ".md"}


def _client_key():
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() if forwarded else (request.remote_addr or "unknown")


def _is_locked_out(key):
    record = _FAILED_ATTEMPTS.get(key)
    if not record:
        return False, 0
    lock_until = record.get("lock_until", 0)
    now = time.time()
    if lock_until > now:
        return True, int(lock_until - now)
    if lock_until and lock_until <= now:
        _FAILED_ATTEMPTS.pop(key, None)
    return False, 0


def _record_failure(key):
    now = time.time()
    record = _FAILED_ATTEMPTS.get(key, {"count": 0, "lock_until": 0})
    record["count"] += 1
    if record["count"] >= _MAX_ATTEMPTS:
        record["lock_until"] = now + _LOCKOUT_SECONDS
        record["count"] = 0
    _FAILED_ATTEMPTS[key] = record


def _clear_failures(key):
    _FAILED_ATTEMPTS.pop(key, None)


def is_admin_logged_in():
    return session.get("admin_authed") is True


def get_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def verify_csrf():
    if not is_admin_logged_in():
        abort(403)
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("_csrf_token", "")
    if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
        abort(403)


def _verify_admin_json_request():
    if not is_admin_logged_in():
        return jsonify({"error": "Admin session expired. Please log in again."}), 403
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("_csrf_token", "")
    if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
        return jsonify({"error": "Invalid or missing CSRF token. Refresh the page and try again."}), 403
    return None


def require_admin():
    verify_csrf()


def _project_root() -> Path:
    return Path(current_app.root_path).resolve()


def _safe_target_file(rel_path: str) -> Path:
    cleaned = (rel_path or "templates/index.html").strip().lstrip("/").replace("\\", "/")
    target = (_project_root() / cleaned).resolve()
    root = _project_root()
    if target != root and root not in target.parents:
        raise ValueError("Invalid target file path.")
    if target.suffix.lower() not in ALLOWED_EDITABLE_EXTS:
        raise ValueError("Unsupported file extension.")
    return target


def _list_project_files():
    root = _project_root()
    files = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(part.startswith(".") or part in {"__pycache__", "venv", ".venv", "instance"} for part in p.parts):
            continue
        if p.suffix.lower() in ALLOWED_EDITABLE_EXTS:
            files.append(rel)
    return files


def _strip_code_fences(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*\r?\n", "", cleaned)
    cleaned = re.sub(r"\r?\n```\s*$", "", cleaned)
    return cleaned.strip()


def _generate_with_gemini(prompt: str) -> str:
    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not gemini_key:
        raise RuntimeError("Neither OPENAI_API_KEY succeeded nor GEMINI_API_KEY / GOOGLE_API_KEY is set.")
    client = genai.Client(api_key=gemini_key)
    try:
        model_name = (os.getenv("GEMINI_MODEL") or "gemini-3.8-flash").strip()
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        return _strip_code_fences(getattr(response, "text", "") or "")
    finally:
        client.close()


@admin_bp.before_app_request
def configure_session_security():
    is_prod = os.getenv("FLASK_DEBUG", "false").lower() not in ("1", "true", "yes") or bool(os.getenv("RENDER"))
    current_app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    current_app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    if is_prod:
        current_app.config["SESSION_COOKIE_SECURE"] = True


@admin_bp.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    expected_pass = os.getenv("ADMIN_PASS") or _EPHEMERAL_PASS
    key = _client_key()

    if request.method == "POST" and request.form.get("action") in {"login", "logout"}:
        sent_tok = request.form.get("csrf_token", "")
        exp_tok = session.get("_csrf_token", "")
        if not sent_tok or not exp_tok or not hmac.compare_digest(str(sent_tok), str(exp_tok)):
            abort(403)

    if request.method == "POST" and request.form.get("action") == "login":
        locked, remaining = _is_locked_out(key)
        if locked:
            return render_template(
                "admin.html",
                brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
                authed=False,
                error=f"Too many failed attempts. Try again in {remaining} seconds.",
            ), 429

        submitted = request.form.get("password", "")
        if hmac.compare_digest(submitted.encode("utf-8"), expected_pass.encode("utf-8")):
            _clear_failures(key)
            session.clear()
            session["admin_authed"] = True
            session.permanent = True
            return redirect(url_for("admin_bp.admin_dashboard"))

        _record_failure(key)
        return render_template(
            "admin.html",
            brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
            authed=False,
            error="Incorrect password.",
        ), 401

    if request.form.get("action") == "logout":
        session.clear()
        return redirect(url_for("admin_bp.admin_dashboard"))

    if not is_admin_logged_in():
        return render_template(
            "admin.html",
            brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
            authed=False,
            error=None,
        )

    treks = Trek.query.order_by(Trek.id.desc()).all()
    batches = Batch.query.order_by(Batch.id.desc()).all()
    bookings = Booking.query.order_by(Booking.id.desc()).all()
    reviews = Review.query.order_by(Review.id.desc()).all()
    trek_names = {t.id: t.title for t in Trek.query.all()}

    editable_files = _list_project_files()
    selected_file = request.args.get("file", "templates/index.html")
    try:
        sel_path = _safe_target_file(selected_file)
        file_content = sel_path.read_text(encoding="utf-8", errors="replace") if sel_path.exists() else ""
        selected_file = sel_path.relative_to(_project_root()).as_posix()
    except ValueError:
        selected_file = "templates/index.html"
        sel_path = _safe_target_file(selected_file)
        file_content = sel_path.read_text(encoding="utf-8", errors="replace") if sel_path.exists() else ""

    routes_list = sorted({
        f"{r.rule} [{','.join(sorted(m for m in r.methods if m not in {'HEAD', 'OPTIONS'}))}] -> {r.endpoint}"
        for r in current_app.url_map.iter_rules()
    })

    info = {
        "brand": current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
        "db_uri": current_app.config.get("SQLALCHEMY_DATABASE_URI", "sqlite:///himyagiri.db"),
        "instance_path": current_app.instance_path,
        "openai_configured": bool(os.getenv("OPENAI_API_KEY")),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        "trek_count": len(treks),
        "batch_count": len(batches),
        "booking_count": len(bookings),
        "review_count": len(reviews),
    }

    return render_template(
        "admin.html",
        brand=info["brand"],
        authed=True,
        error=None,
        info=info,
        treks=treks,
        batches=batches,
        bookings=bookings,
        reviews=reviews,
        trek_names=trek_names,
        editable_files=editable_files,
        selected_file=selected_file,
        file_content=file_content,
        routes_list=routes_list,
    )


# --- DIRECT FILE EDITOR ---
@admin_bp.route("/admin/file/save", methods=["POST"])
def save_project_file():
    require_admin()
    rel_path = request.form.get("file_path", "").strip()
    content = request.form.get("content", "")
    target = _safe_target_file(rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return redirect(url_for("admin_bp.admin_dashboard", file=target.relative_to(_project_root()).as_posix()))


# --- TREK CRUD ---
@admin_bp.route("/admin/treks/add", methods=["POST"])
def add_trek():
    require_admin()
    t = Trek(
        title=request.form.get("title", "").strip(),
        region=request.form.get("region", "").strip(),
        difficulty=request.form.get("difficulty", "Moderate").strip(),
        duration_days=int(request.form.get("duration_days", 1)),
        altitude_ft=int(request.form.get("altitude_ft", 0)),
        price_inr=int(request.form.get("price_inr", 0)),
        summary=request.form.get("summary", "").strip(),
        itinerary=request.form.get("itinerary", "").strip(),
        inclusions=request.form.get("inclusions", "").strip(),
    )
    db.session.add(t)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/treks/<int:trek_id>/edit", methods=["POST"])
def edit_trek(trek_id):
    require_admin()
    t = Trek.query.get_or_404(trek_id)
    t.title = request.form.get("title", t.title).strip()
    t.region = request.form.get("region", t.region).strip()
    t.difficulty = request.form.get("difficulty", t.difficulty).strip()
    t.duration_days = int(request.form.get("duration_days", t.duration_days))
    t.altitude_ft = int(request.form.get("altitude_ft", t.altitude_ft))
    t.price_inr = int(request.form.get("price_inr", t.price_inr))
    t.summary = request.form.get("summary", t.summary).strip()
    t.itinerary = request.form.get("itinerary", t.itinerary or "").strip()
    t.inclusions = request.form.get("inclusions", t.inclusions or "").strip()
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/treks/<int:trek_id>/delete", methods=["POST"])
def delete_trek(trek_id):
    require_admin()
    t = Trek.query.get_or_404(trek_id)
    Batch.query.filter_by(trek_id=t.id).delete()
    Review.query.filter_by(trek_id=t.id).delete()
    db.session.delete(t)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


# --- BATCH CRUD ---
@admin_bp.route("/admin/batches/add", methods=["POST"])
def add_batch():
    require_admin()
    b = Batch(
        trek_id=int(request.form.get("trek_id")),
        start_date=request.form.get("start_date", "").strip(),
        seats_left=int(request.form.get("seats_left", 15)),
    )
    db.session.add(b)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/<int:batch_id>/edit", methods=["POST"])
def edit_batch(batch_id):
    require_admin()
    b = Batch.query.get_or_404(batch_id)
    b.start_date = request.form.get("start_date", b.start_date).strip()
    b.seats_left = int(request.form.get("seats_left", b.seats_left))
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/<int:batch_id>/delete", methods=["POST"])
def delete_batch(batch_id):
    require_admin()
    b = Batch.query.get_or_404(batch_id)
    db.session.delete(b)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


# --- BOOKING CRUD ---
@admin_bp.route("/admin/bookings/<int:booking_id>/status", methods=["POST"])
def update_booking_status(booking_id):
    require_admin()
    bk = Booking.query.get_or_404(booking_id)
    new_status = request.form.get("status", "").strip()
    if new_status:
        bk.status = new_status
        db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/bookings/<int:booking_id>/delete", methods=["POST"])
def delete_booking(booking_id):
    require_admin()
    bk = Booking.query.get_or_404(booking_id)
    db.session.delete(bk)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


# --- REVIEW CRUD ---
@admin_bp.route("/admin/reviews/add", methods=["POST"])
def add_review():
    require_admin()
    r = Review(
        trek_id=int(request.form.get("trek_id")),
        reviewer_name=request.form.get("reviewer_name", "").strip(),
        rating=max(1, min(5, int(request.form.get("rating", 5)))),
        comment=request.form.get("comment", "").strip(),
    )
    db.session.add(r)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/reviews/<int:review_id>/delete", methods=["POST"])
def delete_review(review_id):
    require_admin()
    r = Review.query.get_or_404(review_id)
    db.session.delete(r)
    db.session.commit()
    return redirect(url_for("admin_bp.admin_dashboard"))


# --- TWO-BLOCK CODE STUDIO (OPENAI WITH AUTOMATIC GEMINI FALLBACK) ---
@admin_bp.route("/admin/ai/code", methods=["POST"])
def admin_ai_generate_code():
    auth_err = _verify_admin_json_request()
    if auth_err:
        return auth_err

    payload = request.get_json(silent=True) or {}
    instruction = str(payload.get("instruction", "")).strip()
    target_file = str(payload.get("target_file", "templates/index.html")).strip()
    if not instruction:
        return jsonify({"error": "Please enter what you want the AI to change."}), 400

    try:
        file_path = _safe_target_file(target_file)
        excerpt = file_path.read_text(encoding="utf-8", errors="replace")[:5000] if file_path.exists() else ""
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    prompt = (
        f"Target file: {target_file}\n"
        f"Current file snippet:\n{excerpt}\n\n"
        f"Requested change: {instruction}\n\n"
        "Return ONLY raw code without ``` markdown fences so it can be pasted directly and applied."
    )

    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if openai_key:
        try:
            client = OpenAI(api_key=openai_key)
            model_name = (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip()
            response = client.responses.create(model=model_name, input=prompt)
            code_out = _strip_code_fences(getattr(response, "output_text", "") or "")
            return jsonify({"code": code_out, "target_file": target_file, "provider": "openai"})
        except Exception as oai_exc:
            current_app.logger.warning("OpenAI code generation failed; falling back to Gemini: %s", oai_exc)

    try:
        code_out = _generate_with_gemini(prompt)
        return jsonify({"code": code_out, "target_file": target_file, "provider": "gemini"})
    except Exception as gem_exc:
        current_app.logger.exception("Gemini fallback code generation failed")
        return jsonify({"error": f"AI generation failed: {gem_exc}"}), 500


@admin_bp.route("/admin/ai/apply", methods=["POST"])
def admin_ai_apply_code():
    auth_err = _verify_admin_json_request()
    if auth_err:
        return auth_err

    payload = request.get_json(silent=True) or {}
    code_to_apply = str(payload.get("code", ""))
    target_file = str(payload.get("target_file", "templates/index.html")).strip()
    mode = str(payload.get("mode", "append_before_body")).strip()

    if not code_to_apply.strip():
        return jsonify({"error": "Paste code into Block 2 before applying."}), 400

    try:
        file_path = _safe_target_file(target_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        existing = file_path.read_text(encoding="utf-8", errors="replace") if file_path.exists() else ""

        if mode == "replace_file":
            updated = code_to_apply
        elif mode == "append_before_body" and re.search(r"</body>", existing, flags=re.IGNORECASE):
            updated = re.sub(r"(</body>)", code_to_apply + "\n\\1", existing, count=1, flags=re.IGNORECASE)
        else:
            updated = existing + ("\n" if existing and not existing.endswith("\n") else "") + code_to_apply + "\n"

        file_path.write_text(updated, encoding="utf-8")
        return jsonify({
            "status": "applied",
            "message": f"Applied code to {target_file} ({mode}). Refresh to see updates."
        })
    except Exception as exc:
        current_app.logger.exception("Applying code failed")
        return jsonify({"error": f"Failed to apply code: {exc}"}), 500


@admin_bp.app_context_processor
def inject_csrf_token():
    return {"csrf_token": get_csrf_token}