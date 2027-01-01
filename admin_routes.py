import base64
import hmac
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from google import genai
from openai import OpenAI
from sqlalchemy import text
from werkzeug.utils import secure_filename
from models import Batch, Booking, FAQ, Review, Trek, db

admin_bp = Blueprint("admin_bp", __name__)
_EPHEMERAL_PASS = secrets.token_urlsafe(24)
_FAILED_ATTEMPTS: dict[str, dict[str, float]] = {}
_MAX_ATTEMPTS = 5
_LOCKOUT_SECONDS = 300
ALLOWED_EDITABLE_EXTS = {".html", ".css", ".js", ".py", ".txt", ".json", ".md"}
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
ALLOWED_BOOKING_STATUSES = {"Pending", "Confirmed", "Cancelled", "Refunded"}
HERO_SLIDER_DIR_REL = "static/images/hero"
HERO_SLIDE_NAMES = [
    "slide (1).png",
    "slide (2).png",
    "slide (3).png",
    "slide (4).png",
    "slide (5).png",
]
DEFAULT_TRIP_PHOTOS = [
    "/static/images/hero/slide%20(1).png",
    "/static/images/hero/slide%20(3).png",
    "https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?w=900",
]
DEFAULT_TREK_PHOTOS = [
    "/static/images/hero/slide%20(2).png",
    "/static/images/hero/slide%20(4).png",
    "/static/images/hero/slide%20(5).png",
    "https://images.unsplash.com/photo-1464822759023-fed622ff2c3b?w=900",
]


def _client_key() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() if forwarded else (request.remote_addr or "unknown")


def _is_locked_out(key: str) -> tuple[bool, int]:
    record = _FAILED_ATTEMPTS.get(key)
    if not record:
        return False, 0
    lock_until = record.get("lock_until", 0.0)
    now = time.time()
    if lock_until > now:
        return True, int(lock_until - now)
    if lock_until:
        _FAILED_ATTEMPTS.pop(key, None)
    return False, 0


def _record_failure(key: str) -> None:
    now = time.time()
    record = _FAILED_ATTEMPTS.get(key, {"count": 0.0, "lock_until": 0.0})
    record["count"] += 1.0
    if record["count"] >= _MAX_ATTEMPTS:
        record["lock_until"] = now + _LOCKOUT_SECONDS
        record["count"] = 0.0
    _FAILED_ATTEMPTS[key] = record


def _clear_failures(key: str) -> None:
    _FAILED_ATTEMPTS.pop(key, None)


def is_admin_logged_in() -> bool:
    return session.get("admin_authed") is True


def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def verify_csrf() -> None:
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


def require_admin() -> None:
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


def _safe_static_image_file(rel_path: str) -> Path:
    cleaned = (rel_path or "").strip().lstrip("/").replace("\\", "/")
    target = (_project_root() / cleaned).resolve()
    root = _project_root()
    if target != root and root not in target.parents:
        raise ValueError("Invalid image path.")
    if target.suffix.lower() not in ALLOWED_IMAGE_EXTS:
        raise ValueError("Unsupported image extension.")
    return target


def _sanitize_url(url_val: str) -> str:
    cleaned = (url_val or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("/"):
        return cleaned
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return cleaned
    return ""


def _safe_int(raw: Any, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        val = default
    if min_val is not None:
        val = max(min_val, val)
    if max_val is not None:
        val = min(max_val, val)
    return val


def _list_project_files() -> list[str]:
    root = _project_root()
    files: list[str] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part.startswith(".") or part in {"__pycache__", "venv", ".venv", "instance"} for part in p.parts):
            continue
        if p.suffix.lower() in ALLOWED_EDITABLE_EXTS:
            files.append(p.relative_to(root).as_posix())
    return files


def _build_project_context(max_files: int = 6, chars_per_file: int = 8000) -> str:
    root = _project_root()
    snippets: list[str] = []
    priority_names = ["templates/index.html", "static/css/style.css", "static/js/main.js"]
    ordered = [p for p in priority_names if (root / p).is_file()]
    for rel in _list_project_files():
        if rel not in ordered:
            ordered.append(rel)
    for rel in ordered[:max_files]:
        fpath = _safe_target_file(rel)
        if fpath.exists():
            full_text = fpath.read_text(encoding="utf-8", errors="replace")
            if len(full_text) <= chars_per_file:
                text_out = full_text
            else:
                half = chars_per_file // 2
                text_out = (
                    full_text[:half]
                    + "\n\n... [MIDDLE TRUNCATED] ...\n\n"
                    + full_text[-half:]
                )
            snippets.append(f"--- FILE: {rel} ---\n{text_out}")
    return "\n\n".join(snippets)


def _auto_pick_photo(title: str, region: str, category_type: str) -> str:
    kind = (category_type or "Trek").strip().lower()
    text_val = f"{title} {region}".lower()
    pool = DEFAULT_TRIP_PHOTOS if kind == "trip" else DEFAULT_TREK_PHOTOS
    return pool[abs(hash(text_val)) % len(pool)]


def _github_contents_url(repo: str, clean_path: str) -> str:
    encoded_path = urllib.parse.quote(clean_path, safe="/")
    return f"https://api.github.com/repos/{repo}/contents/{encoded_path}"


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "Himyagiri-Admin-Sync",
    }


def _github_get_sha(repo: str, clean_path: str, branch: str, headers: dict[str, str]) -> tuple[bool, str | None, str]:
    api_url = _github_contents_url(repo, clean_path)
    try:
        req = urllib.request.Request(f"{api_url}?ref={urllib.parse.quote(branch)}", headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            existing_data = json.loads(resp.read().decode("utf-8"))
            return True, existing_data.get("sha"), ""
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return True, None, ""
        return False, None, f"GitHub lookup failed ({e.code}): {e.reason}"
    except Exception as exc:
        return False, None, f"GitHub lookup error: {exc}"


def _commit_file_to_github(rel_path: str, content: str | bytes, commit_message: str) -> tuple[bool, str]:
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    repo = (os.getenv("GITHUB_REPO") or "").strip()
    branch = (os.getenv("GITHUB_BRANCH") or "main").strip()
    if not token or not repo:
        return False, "GITHUB_TOKEN or GITHUB_REPO not set; saved locally only."
    raw_bytes = content.encode("utf-8") if isinstance(content, str) else content
    clean_path = rel_path.lstrip("/")
    headers = _github_headers(token)
    ok, sha, err = _github_get_sha(repo, clean_path, branch, headers)
    if not ok:
        return False, err
    payload: dict[str, Any] = {
        "message": commit_message,
        "content": base64.b64encode(raw_bytes).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    try:
        put_req = urllib.request.Request(
            _github_contents_url(repo, clean_path),
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="PUT",
        )
        with urllib.request.urlopen(put_req, timeout=15) as resp:
            if resp.status in (200, 201):
                return True, f"Synced {clean_path} to GitHub ({branch})."
            return False, f"Unexpected GitHub status: {resp.status}"
    except Exception as exc:
        return False, f"GitHub commit error: {exc}"


def _delete_file_from_github(rel_path: str, commit_message: str) -> tuple[bool, str]:
    token = (os.getenv("GITHUB_TOKEN") or "").strip()
    repo = (os.getenv("GITHUB_REPO") or "").strip()
    branch = (os.getenv("GITHUB_BRANCH") or "main").strip()
    if not token or not repo:
        return False, "GITHUB_TOKEN or GITHUB_REPO not set; deleted locally only."
    clean_path = rel_path.lstrip("/")
    headers = _github_headers(token)
    ok, sha, err = _github_get_sha(repo, clean_path, branch, headers)
    if not ok:
        return False, err
    if not sha:
        return True, f"{clean_path} not present on GitHub ({branch})."
    payload = {"message": commit_message, "sha": sha, "branch": branch}
    try:
        del_req = urllib.request.Request(
            _github_contents_url(repo, clean_path),
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="DELETE",
        )
        with urllib.request.urlopen(del_req, timeout=15) as resp:
            if resp.status in (200, 201):
                return True, f"Deleted {clean_path} from GitHub ({branch})."
            return False, f"Unexpected GitHub delete status: {resp.status}"
    except Exception as exc:
        return False, f"GitHub delete error: {exc}"


def _resolve_photo(
    file_storage,
    manual_url: str,
    title: str,
    region: str,
    category_type: str,
    sync_warnings: list[str] | None = None,
) -> str:
    if file_storage and file_storage.filename:
        ext = Path(file_storage.filename).suffix.lower()
        if ext in ALLOWED_IMAGE_EXTS:
            upload_dir = _project_root() / "static" / "uploads"
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_name = f"{secrets.token_hex(6)}_{secure_filename(file_storage.filename)}"
            dest = upload_dir / safe_name
            file_storage.save(dest)
            rel_path = f"static/uploads/{safe_name}"
            gh_ok, gh_msg = _commit_file_to_github(rel_path, dest.read_bytes(), f"Admin upload photo: {safe_name}")
            if not gh_ok:
                current_app.logger.warning(gh_msg)
                if sync_warnings is not None:
                    sync_warnings.append(gh_msg)
            return f"/{rel_path}"
    cleaned_url = _sanitize_url(manual_url)
    if cleaned_url:
        return cleaned_url
    return _auto_pick_photo(title, region, category_type)


def _collect_trek_gallery(
    files_list,
    manual_urls_text: str,
    primary_photo: str,
    include_primary: bool = True,
    sync_warnings: list[str] | None = None,
) -> str:
    urls: list[str] = []
    seed_list = ([primary_photo] if include_primary else []) + (manual_urls_text or "").splitlines()
    for u in seed_list:
        cleaned = _sanitize_url(u)
        if cleaned and cleaned not in urls:
            urls.append(cleaned)
    for fs in (files_list or []):
        if fs and fs.filename:
            resolved = _resolve_photo(fs, "", "", "", "", sync_warnings=sync_warnings)
            if resolved and resolved not in urls:
                urls.append(resolved)
    return "\n".join(urls)


def _fetch_recent_otp_logs(limit: int = 40) -> list[dict]:
    try:
        rows = db.session.execute(
            text(
                """
                SELECT id, email, phone, purpose, verified, attempts, created_at
                FROM otp_challenges
                ORDER BY id DESC
                LIMIT :lim
                """
            ),
            {"lim": int(limit)},
        ).mappings().all()
        return [dict(r) for r in rows]
    except Exception:
        db.session.rollback()
        return []
def _fetch_self_declarations(limit: int = 200) -> list[dict]:
    booking_tbl = globals().get("Booking").__tablename__ if "Booking" in globals() else "booking"
    trek_tbl = globals().get("Trek").__tablename__ if "Trek" in globals() else "trek"
    try:
        rows = db.session.execute(
            text(
                f"""
                SELECT sd.booking_id, sd.full_name, sd.address, sd.phone, sd.blood_group,
                       sd.place, sd.emergency_name, sd.emergency_relation, sd.emergency_phone,
                       sd.passport_photo, sd.signature_photo, sd.submitted_on,
                       b.id AS matched_booking_id, b.trek_id,
                       t.title AS trek_title
                FROM self_declaration sd
                LEFT JOIN {booking_tbl} b ON b.id = sd.booking_id
                LEFT JOIN {trek_tbl} t ON t.id = b.trek_id
                ORDER BY sd.booking_id DESC
                LIMIT :lim
                """
            ),
            {"lim": int(limit)},
        ).mappings().all()
        return [dict(r) for r in rows]
    except Exception as exc:
        current_app.logger.exception("Failed fetching self declarations: %s", exc)
        db.session.rollback()
        return []

def _strip_code_fences(text_val: str) -> str:
    cleaned = (text_val or "").strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*\r?\n", "", cleaned)
    cleaned = re.sub(r"\r?\n```\s*$", "", cleaned)
    return cleaned.strip()


def _parse_ai_blocks(raw_text: str, fallback_file: str) -> tuple[str, list[dict]]:
    cleaned = _strip_code_fences(raw_text)
    summary = "Review the AI message and code block(s) below, edit freely, and click Apply when ready."
    json_match = re.search(r"\{[\s\S]*\}", cleaned)
    if json_match:
        try:
            data = json.loads(json_match.group(0))
            if isinstance(data.get("summary"), str) and data["summary"].strip():
                summary = data["summary"].strip()
            blocks = data.get("blocks")
            if isinstance(blocks, list) and blocks:
                normalized = []
                for idx, b in enumerate(blocks, start=1):
                    if not isinstance(b, dict):
                        continue
                    tfile = str(b.get("target_file") or fallback_file or "templates/index.html").strip()
                    mode = str(b.get("mode") or "replace_file").strip()
                    if mode not in {"replace_file", "append_before_body", "append_end"}:
                        mode = "replace_file"
                    code_val = str(b.get("code") or "")
                    if code_val.strip():
                        normalized.append({
                            "id": idx,
                            "target_file": tfile,
                            "reason": str(b.get("reason") or "AI suggested change").strip(),
                            "mode": mode,
                            "code": code_val,
                        })
                if normalized:
                    return summary, normalized
        except Exception:
            pass
    return summary, [{
        "id": 1,
        "target_file": fallback_file or "templates/index.html",
        "reason": "Generated update block",
        "mode": "replace_file",
        "code": cleaned,
    }]


def _candidate_gemini_models() -> list[str]:
    env_models = (os.getenv("GEMINI_MODELS") or "").strip()
    configured = [m.strip() for m in env_models.split(",") if m.strip()]
    primary = (os.getenv("GEMINI_MODEL") or "").strip()
    defaults = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
    ]
    ordered: list[str] = []
    for m in ([primary] + configured + defaults):
        if m and m not in ordered:
            ordered.append(m)
    return ordered


def _generate_with_multi_models(prompt: str) -> tuple[str, str]:
    errors: list[str] = []
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if openai_key:
        oai_models = [
            m.strip()
            for m in ((os.getenv("OPENAI_MODELS") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini").split(","))
            if m.strip()
        ]
        try:
            client = OpenAI(api_key=openai_key)
            for oai_model in oai_models:
                try:
                    response = client.responses.create(model=oai_model, input=prompt)
                    text_out = _strip_code_fences(getattr(response, "output_text", "") or "")
                    if text_out:
                        return text_out, f"openai:{oai_model}"
                    errors.append(f"openai:{oai_model} returned empty output")
                except Exception as exc:
                    errors.append(f"openai:{oai_model} -> {exc}")
                    current_app.logger.warning("OpenAI model %s failed: %s", oai_model, exc)
        except Exception as exc:
            errors.append(f"openai-client -> {exc}")
    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if gemini_key:
        client = genai.Client(api_key=gemini_key)
        try:
            for model_name in _candidate_gemini_models():
                for attempt in range(2):
                    try:
                        response = client.models.generate_content(model=model_name, contents=prompt)
                        text_out = _strip_code_fences(getattr(response, "text", "") or "")
                        if text_out:
                            return text_out, f"gemini:{model_name}"
                        errors.append(f"gemini:{model_name} returned empty output")
                        break
                    except Exception as exc:
                        err_str = str(exc)
                        is_transient = any(
                            code in err_str
                            for code in ("503", "429", "500", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "DEADLINE_EXCEEDED")
                        )
                        current_app.logger.warning(
                            "Gemini model %s (attempt %d) failed: %s", model_name, attempt + 1, exc
                        )
                        if is_transient and attempt == 0:
                            time.sleep(1.2)
                            continue
                        errors.append(f"gemini:{model_name} -> {exc}")
                        break
        finally:
            client.close()
    else:
        errors.append("GEMINI_API_KEY / GOOGLE_API_KEY not set")
    raise RuntimeError("All configured AI models failed: " + " | ".join(errors[-5:]))


@admin_bp.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    expected_pass = os.getenv("ADMIN_PASS") or _EPHEMERAL_PASS
    key = _client_key()
    action = request.form.get("action", "") if request.method == "POST" else ""
    if request.method == "POST" and action in {"login", "logout"}:
        sent_tok = request.form.get("csrf_token", "")
        exp_tok = session.get("_csrf_token", "")
        if not sent_tok or not exp_tok or not hmac.compare_digest(str(sent_tok), str(exp_tok)):
            abort(403)
    if request.method == "POST" and action == "login":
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
            session["_csrf_token"] = secrets.token_hex(32)
            session.permanent = True
            return redirect(url_for("admin_bp.admin_dashboard"))
        _record_failure(key)
        return render_template(
            "admin.html",
            brand=current_app.config.get("BRAND_NAME", "Himyagiri Ventures"),
            authed=False,
            error="Incorrect password.",
        ), 401
    if action == "logout":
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
    faqs = FAQ.query.order_by(FAQ.sort_order.asc(), FAQ.id.asc()).all()
    otp_logs = _fetch_recent_otp_logs(40)
    declarations = _fetch_self_declarations(200)
    trek_names = {t.id: t.title for t in treks}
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
        "github_sync_configured": bool(os.getenv("GITHUB_TOKEN") and os.getenv("GITHUB_REPO")),
        "brevo_configured": bool(os.getenv("BREVO_API_KEY")),
        "smtp_configured": bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASS")),
        "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "gemini_model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        "trek_count": len(treks),
        "faq_count": len(faqs),
        "batch_count": len(batches),
        "booking_count": len(bookings),
        "review_count": len(reviews),
    }
    hero_dir = _project_root() / HERO_SLIDER_DIR_REL
    hero_cache_bust = max((int(p.stat().st_mtime) for p in hero_dir.glob("*") if p.is_file()), default=1)
    return render_template(
        "admin.html",
        faqs=faqs,
        brand=info["brand"],
        authed=True,
        error=None,
        info=info,
        treks=treks,
        batches=batches,
        bookings=bookings,
        reviews=reviews,
        otp_logs=otp_logs,
        trek_names=trek_names,
        editable_files=editable_files,
        selected_file=selected_file,
        file_content=file_content,
        routes_list=routes_list,
        hero_cache_bust=hero_cache_bust,
        declarations=declarations
    )


@admin_bp.route("/admin/hero-slider/save", methods=["POST"])
def save_hero_slider():
    require_admin()
    hero_dir = _project_root() / HERO_SLIDER_DIR_REL
    hero_dir.mkdir(parents=True, exist_ok=True)
    synced_count = 0
    failed_msgs: list[str] = []
    for idx, slide_name in enumerate(HERO_SLIDE_NAMES, start=1):
        clear_flag = request.form.get(f"clear_slide_{idx}") == "1"
        uploaded = request.files.get(f"slide_file_{idx}")
        manual_url = (request.form.get(f"slide_url_{idx}") or "").strip()
        dest = hero_dir / slide_name
        rel_path = f"{HERO_SLIDER_DIR_REL}/{slide_name}"
        if clear_flag:
            if dest.exists():
                dest.unlink()
            gh_ok, gh_msg = _delete_file_from_github(rel_path, f"Clear home hero slider {slide_name}")
            if gh_ok:
                synced_count += 1
            else:
                current_app.logger.warning(gh_msg)
                failed_msgs.append(gh_msg)
            continue
        if uploaded and uploaded.filename:
            ext = Path(uploaded.filename).suffix.lower()
            if ext in ALLOWED_IMAGE_EXTS:
                uploaded.save(dest)
                gh_ok, gh_msg = _commit_file_to_github(
                    rel_path, dest.read_bytes(), f"Update home hero slider {slide_name}"
                )
                if gh_ok:
                    synced_count += 1
                else:
                    current_app.logger.warning(gh_msg)
                    failed_msgs.append(gh_msg)
        elif manual_url.startswith("/static/"):
            src_rel = manual_url.lstrip("/").split("?")[0]
            try:
                src_path = _safe_static_image_file(src_rel)
                if src_path.exists():
                    raw_bytes = src_path.read_bytes()
                    dest.write_bytes(raw_bytes)
                    gh_ok, gh_msg = _commit_file_to_github(
                        rel_path, raw_bytes, f"Set home hero slider {slide_name} from {src_rel}"
                    )
                    if gh_ok:
                        synced_count += 1
                    else:
                        current_app.logger.warning(gh_msg)
                        failed_msgs.append(gh_msg)
            except ValueError:
                pass
    if failed_msgs:
        flash("Hero slider saved locally, but GitHub sync had issues: " + " | ".join(failed_msgs), "warning")
    elif synced_count:
        flash(f"Hero slider updated and synced ({synced_count} change(s)) to GitHub.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/file/save", methods=["POST"])
def save_project_file():
    require_admin()
    rel_path = request.form.get("file_path", "").strip()
    content = request.form.get("content", "")
    target = _safe_target_file(rel_path)
    clean_rel = target.relative_to(_project_root()).as_posix()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    ok, msg = _commit_file_to_github(clean_rel, content, f"Admin file edit: {clean_rel}")
    flash(msg, "success" if ok else "warning")
    if not ok:
        current_app.logger.warning(msg)
    return redirect(url_for("admin_bp.admin_dashboard", file=clean_rel))


@admin_bp.route("/admin/treks/add", methods=["POST"])
def add_trek():
    require_admin()
    title = request.form.get("title", "").strip()
    region = request.form.get("region", "").strip()
    category_type = request.form.get("category_type", "Trek").strip() or "Trek"
    sync_warnings: list[str] = []
    photo_url = _resolve_photo(
        request.files.get("photo"),
        request.form.get("image_url", ""),
        title,
        region,
        category_type,
        sync_warnings=sync_warnings,
    )
    gallery_str = _collect_trek_gallery(
        request.files.getlist("photos"),
        request.form.get("gallery_urls", ""),
        photo_url,
        include_primary=True,
        sync_warnings=sync_warnings,
    )
    t = Trek(
        title=title,
        category_type=category_type,
        region=region,
        difficulty=request.form.get("difficulty", "Moderate").strip(),
        duration_days=_safe_int(request.form.get("duration_days"), 1, min_val=1),
        altitude_ft=_safe_int(request.form.get("altitude_ft"), 0, min_val=0),
        price_inr=_safe_int(request.form.get("price_inr"), 0, min_val=0),
        image_url=photo_url,
        gallery_images=gallery_str,
        summary=request.form.get("summary", "").strip(),
        itinerary=request.form.get("itinerary", "").strip(),
        inclusions=request.form.get("inclusions", "").strip(),
    )
    db.session.add(t)
    db.session.commit()
    if sync_warnings:
        flash("Trek added, but uploaded photo(s) were not synced to GitHub: " + " | ".join(sync_warnings), "warning")
    else:
        flash("Trek added.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/treks/<int:trek_id>/edit", methods=["POST"])
def edit_trek(trek_id: int):
    require_admin()
    t = Trek.query.get_or_404(trek_id)
    title = request.form.get("title", t.title).strip()
    region = request.form.get("region", t.region).strip()
    category_type = request.form.get("category_type", getattr(t, "category_type", "Trek")).strip() or "Trek"
    sync_warnings: list[str] = []
    t.title = title
    t.region = region
    t.category_type = category_type
    t.difficulty = request.form.get("difficulty", t.difficulty).strip()
    t.duration_days = _safe_int(request.form.get("duration_days"), t.duration_days, min_val=1)
    t.altitude_ft = _safe_int(request.form.get("altitude_ft"), t.altitude_ft, min_val=0)
    t.price_inr = _safe_int(request.form.get("price_inr"), t.price_inr, min_val=0)
    t.summary = request.form.get("summary", t.summary).strip()
    t.itinerary = request.form.get("itinerary", t.itinerary or "").strip()
    t.inclusions = request.form.get("inclusions", t.inclusions or "").strip()
    uploaded = request.files.get("photo")
    manual_url = request.form.get("image_url", "").strip()
    if uploaded and uploaded.filename:
        t.image_url = _resolve_photo(uploaded, "", title, region, category_type, sync_warnings=sync_warnings)
    elif manual_url:
        t.image_url = _sanitize_url(manual_url) or t.image_url
    elif not getattr(t, "image_url", None):
        t.image_url = _auto_pick_photo(title, region, category_type)
    if request.form.get("clear_gallery") == "1":
        t.gallery_images = ""
    else:
        raw_gallery_text = request.form.get("gallery_urls", "")
        has_existing_gallery = bool((t.gallery_images or "").strip())
        t.gallery_images = _collect_trek_gallery(
            request.files.getlist("photos"),
            raw_gallery_text,
            t.image_url or "",
            include_primary=not has_existing_gallery,
            sync_warnings=sync_warnings,
        )
    db.session.commit()
    if sync_warnings:
        flash("Trek updated, but uploaded photo(s) were not synced to GitHub: " + " | ".join(sync_warnings), "warning")
    else:
        flash("Trek updated.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/treks/<int:trek_id>/delete", methods=["POST"])
def delete_trek(trek_id: int):
    require_admin()
    t = Trek.query.get_or_404(trek_id)
    Batch.query.filter_by(trek_id=t.id).delete()
    Review.query.filter_by(trek_id=t.id).delete()
    db.session.delete(t)
    db.session.commit()
    flash("Trek deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/add", methods=["POST"])
def add_batch():
    require_admin()
    b = Batch(
        trek_id=_safe_int(request.form.get("trek_id"), 0, min_val=1),
        start_date=request.form.get("start_date", "").strip(),
        seats_left=_safe_int(request.form.get("seats_left"), 15, min_val=0),
    )
    db.session.add(b)
    db.session.commit()
    flash("Batch added.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/<int:batch_id>/edit", methods=["POST"])
def edit_batch(batch_id: int):
    require_admin()
    b = Batch.query.get_or_404(batch_id)
    b.start_date = request.form.get("start_date", b.start_date).strip()
    b.seats_left = _safe_int(request.form.get("seats_left"), b.seats_left, min_val=0)
    db.session.commit()
    flash("Batch updated.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/batches/<int:batch_id>/delete", methods=["POST"])
def delete_batch(batch_id: int):
    require_admin()
    b = Batch.query.get_or_404(batch_id)
    db.session.delete(b)
    db.session.commit()
    flash("Batch deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/bookings/<int:booking_id>/status", methods=["POST"])
def update_booking_status(booking_id: int):
    require_admin()
    bk = Booking.query.get_or_404(booking_id)
    new_status = request.form.get("status", "").strip()
    if new_status in ALLOWED_BOOKING_STATUSES:
        bk.status = new_status
        db.session.commit()
        flash("Booking status updated.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/bookings/<int:booking_id>/delete", methods=["POST"])
def delete_booking(booking_id: int):
    require_admin()
    bk = Booking.query.get_or_404(booking_id)
    db.session.delete(bk)
    db.session.commit()
    flash("Booking deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/reviews/add", methods=["POST"])
def add_review():
    require_admin()
    r = Review(
        trek_id=_safe_int(request.form.get("trek_id"), 0, min_val=1),
        reviewer_name=request.form.get("reviewer_name", "").strip(),
        rating=_safe_int(request.form.get("rating"), 5, min_val=1, max_val=5),
        comment=request.form.get("comment", "").strip(),
    )
    db.session.add(r)
    db.session.commit()
    flash("Review published.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/reviews/<int:review_id>/delete", methods=["POST"])
def delete_review(review_id: int):
    require_admin()
    r = Review.query.get_or_404(review_id)
    db.session.delete(r)
    db.session.commit()
    flash("Review deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/faqs/add", methods=["POST"])
def add_faq():
    require_admin()
    q = request.form.get("question", "").strip()
    a = request.form.get("answer", "").strip()
    sort_order = _safe_int(request.form.get("sort_order"), 0)
    if q and a:
        db.session.add(FAQ(question=q, answer=a, sort_order=sort_order))
        db.session.commit()
        flash("FAQ added.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/faqs/<int:faq_id>/edit", methods=["POST"])
def edit_faq(faq_id: int):
    require_admin()
    item = FAQ.query.get_or_404(faq_id)
    item.question = request.form.get("question", item.question).strip()
    item.answer = request.form.get("answer", item.answer).strip()
    item.sort_order = _safe_int(request.form.get("sort_order"), item.sort_order)
    db.session.commit()
    flash("FAQ updated.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/faqs/<int:faq_id>/delete", methods=["POST"])
def delete_faq(faq_id: int):
    require_admin()
    item = FAQ.query.get_or_404(faq_id)
    db.session.delete(item)
    db.session.commit()
    flash("FAQ deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))


@admin_bp.route("/admin/ai/code", methods=["POST"])
def admin_ai_generate_code():
    auth_err = _verify_admin_json_request()
    if auth_err:
        return auth_err
    payload = request.get_json(silent=True) or {}
    instruction = str(payload.get("instruction", "")).strip()
    hint_file = str(payload.get("target_file", "")).strip()
    if not instruction:
        return jsonify({"error": "Please enter what you want the AI to change."}), 400
    project_context = _build_project_context()
    prompt = (
        "You are assisting the site admin with full control over the outer main page "
        "(templates/index.html) and related project files.\n"
        "Decide WHICH file(s) require changes and split the work into one or more clear blocks.\n"
        "For full outer main-page changes, use target_file='templates/index.html' and mode='replace_file' "
        "with complete valid HTML.\n"
        f"Optional file hint from admin: {hint_file or 'Auto-detect best file(s)'}\n\n"
        f"Project files context:\n{project_context}\n\n"
        f"Requested change: {instruction}\n\n"
        "Return ONLY valid JSON with this exact schema (no markdown fences):\n"
        '{"summary":"brief explanation of which files need changes and why",'
        '"blocks":[{"target_file":"templates/index.html","reason":"why this file/section needs change","mode":"replace_file","code":"..."}]}'
    )
    try:
        raw_out, provider = _generate_with_multi_models(prompt)
    except Exception as ai_exc:
        current_app.logger.exception("All AI models failed during code generation")
        return jsonify({"error": f"AI generation failed: {ai_exc}"}), 500
    summary, blocks = _parse_ai_blocks(raw_out, hint_file or "templates/index.html")
    return jsonify({
        "summary": summary,
        "blocks": blocks,
        "provider": provider,
        "target_file": blocks[0]["target_file"],
        "code": blocks[0]["code"],
    })


@admin_bp.route("/admin/ai/apply", methods=["POST"])
def admin_ai_apply_code():
    auth_err = _verify_admin_json_request()
    if auth_err:
        return auth_err
    payload = request.get_json(silent=True) or {}
    blocks_payload = payload.get("blocks")
    if not isinstance(blocks_payload, list) or not blocks_payload:
        code_to_apply = str(payload.get("code", ""))
        target_file = str(payload.get("target_file", "templates/index.html")).strip()
        mode = str(payload.get("mode", "append_before_body")).strip()
        if not code_to_apply.strip():
            return jsonify({"error": "No code block provided to apply."}), 400
        blocks_payload = [{"target_file": target_file, "mode": mode, "code": code_to_apply}]
    applied_messages: list[str] = []
    backup_dir = _project_root() / "instance" / "ai_backups"
    try:
        for blk in blocks_payload:
            if not isinstance(blk, dict):
                continue
            code_to_apply = str(blk.get("code", ""))
            target_file = str(blk.get("target_file", "templates/index.html")).strip()
            mode = str(blk.get("mode", "replace_file")).strip()
            if not code_to_apply.strip():
                continue
            file_path = _safe_target_file(target_file)
            file_path.parent.mkdir(parents=True, exist_ok=True)
            existing = file_path.read_text(encoding="utf-8", errors="replace") if file_path.exists() else ""
            if existing:
                backup_dir.mkdir(parents=True, exist_ok=True)
                clean_rel_safe = file_path.relative_to(_project_root()).as_posix().replace("/", "__")
                (backup_dir / f"{int(time.time())}_{clean_rel_safe}.bak").write_text(existing, encoding="utf-8")
            if mode == "replace_file":
                updated = code_to_apply
            elif mode == "append_before_body" and re.search(r"</body>", existing, flags=re.IGNORECASE):
                updated = re.sub(r"(</body>)", code_to_apply + "\n\\1", existing, count=1, flags=re.IGNORECASE)
            else:
                updated = existing + ("\n" if existing and not existing.endswith("\n") else "") + code_to_apply + "\n"
            file_path.write_text(updated, encoding="utf-8")
            clean_rel = file_path.relative_to(_project_root()).as_posix()
            gh_ok, gh_msg = _commit_file_to_github(clean_rel, updated, f"Admin AI multi-block apply: {clean_rel}")
            if not gh_ok:
                current_app.logger.warning(gh_msg)
            applied_messages.append(f"{clean_rel} ({mode}) -> {gh_msg}")
        if not applied_messages:
            return jsonify({"error": "Nothing to apply."}), 400
        return jsonify({"status": "applied", "message": " | ".join(applied_messages)})
    except Exception as exc:
        current_app.logger.exception("Applying code failed")
        return jsonify({"error": f"Failed to apply code: {exc}"}), 500




@admin_bp.route("/admin/declarations/<int:booking_id>/delete", methods=["POST"])
def delete_declaration(booking_id: int):
    require_admin()
    db.session.execute(
        text("DELETE FROM self_declaration WHERE booking_id = :bid"),
        {"bid": booking_id},
    )
    db.session.commit()
    flash("Self-declaration deleted.", "success")
    return redirect(url_for("admin_bp.admin_dashboard"))

@admin_bp.app_context_processor
def inject_csrf_token():
    return {"csrf_token": get_csrf_token}