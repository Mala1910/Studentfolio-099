#!/usr/bin/env python3
"""
StudentFolio - student dashboard that auto-generates a resume and a portfolio.

Run:      python app.py            (http://127.0.0.1:5000)
Seed:     python seed.py           (demo student + admin with sample data)
New admin: python app.py create-admin you@example.com 'StrongPass123'
"""
import os
import re
import secrets
import sqlite3
import sys
import time
import uuid
from functools import wraps

from flask import (Flask, abort, g, jsonify, redirect, render_template,
                   request, send_from_directory, session)
from werkzeug.security import check_password_hash, generate_password_hash

import recommender
import skill_ai

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE, "data"))
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
DB_PATH = os.path.join(DATA_DIR, "app.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def load_secret():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(DATA_DIR, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret(),
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("HTTPS", "0") == "1",
)

THEMES = ["aurora", "clean", "sunset"]
TEMPLATES = ["modern", "classic", "minimal"]

# section -> ordered list of columns; the first column is required.
SECTIONS = {
    "education": ["institution", "degree", "field", "start_year", "end_year", "grade"],
    "skills": ["name", "level", "category"],
    "projects": ["title", "description", "tech", "link"],
    "experience": ["company", "role", "start", "end", "description"],
    "achievements": ["text"],
}
LONG_FIELDS = {"description", "text"}
SECTION_ORDER = {
    "education": "end_year DESC, id DESC",
    "skills": "CASE category WHEN 'Technical' THEN 0 WHEN 'Tools' THEN 1 ELSE 2 END, level DESC, id ASC",
    "projects": "id DESC",
    "experience": "id DESC",
    "achievements": "id ASC",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'student', created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  full_name TEXT DEFAULT '', headline TEXT DEFAULT '', phone TEXT DEFAULT '',
  location TEXT DEFAULT '', summary TEXT DEFAULT '', linkedin TEXT DEFAULT '',
  github TEXT DEFAULT '', website TEXT DEFAULT '', photo TEXT DEFAULT '',
  slug TEXT UNIQUE, is_public INTEGER DEFAULT 1, theme TEXT DEFAULT 'aurora',
  resume_template TEXT DEFAULT 'modern', views INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS education(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  institution TEXT, degree TEXT, field TEXT, start_year TEXT, end_year TEXT, grade TEXT);
CREATE TABLE IF NOT EXISTS skills(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT, level INTEGER DEFAULT 3, category TEXT DEFAULT 'Technical');
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT, description TEXT, tech TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS experience(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  company TEXT, role TEXT, start TEXT, end TEXT, description TEXT);
CREATE TABLE IF NOT EXISTS achievements(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  text TEXT);
CREATE TABLE IF NOT EXISTS certificates(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, issuer TEXT DEFAULT '', issue_date TEXT DEFAULT '',
  credential_url TEXT DEFAULT '', filename TEXT, original_name TEXT,
  status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT DEFAULT '',
  created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS login_events(
  id INTEGER PRIMARY KEY, user_id INTEGER, email TEXT, role TEXT,
  kind TEXT NOT NULL,            -- login | register | failed
  ip TEXT DEFAULT '', user_agent TEXT DEFAULT '', seen INTEGER DEFAULT 0, created_at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_login_events_user ON login_events(user_id, id);
CREATE TABLE IF NOT EXISTS skill_tests(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  skill TEXT NOT NULL, source TEXT DEFAULT 'bank', cert_id INTEGER,
  questions TEXT NOT NULL, score INTEGER, total INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', created_at INTEGER NOT NULL, finished_at INTEGER);
CREATE TABLE IF NOT EXISTS assistant_log(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT, heard TEXT, result TEXT, created_at INTEGER NOT NULL);
"""


# --------------------------------------------------------------------------- db
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    con.commit()
    con.close()


def one(sql, args=()):
    r = get_db().execute(sql, args).fetchone()
    return dict(r) if r else None


def many(sql, args=()):
    return [dict(r) for r in get_db().execute(sql, args).fetchall()]


# ------------------------------------------------------------------- helpers
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:30] or "student"


def unique_slug(base):
    base = slugify(base)
    while True:
        cand = f"{base}-{secrets.token_hex(2)}"
        if not one("SELECT 1 FROM profiles WHERE slug=?", (cand,)):
            return cand


def clean_text(value, limit=300):
    return str(value if value is not None else "").strip()[:limit]


def clean_url(value):
    v = clean_text(value, 300)
    if not v:
        return ""
    if not re.match(r"^https?://", v, re.I):
        if re.match(r"^[a-z][a-z0-9+.-]*:", v, re.I):  # javascript:, data:, ...
            raise ValueError("Links must start with http:// or https://")
        v = "https://" + v
    if not re.match(r"^https?://[^\s]+\.[^\s]+$", v, re.I):
        raise ValueError("That link does not look valid")
    return v


def err(msg, code=400):
    return jsonify(error=msg), code


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return one("SELECT id,email,role FROM users WHERE id=?", (uid,))


def api_login(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                return err("Please sign in", 401)
            if role and u["role"] != role:
                return err("Not allowed", 403)
            g.user = u
            return fn(*a, **kw)
        return wrapper
    return deco


def page_login(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                return redirect("/login")
            if role and u["role"] != role:
                return redirect("/admin" if u["role"] == "admin" else "/dashboard")
            g.user = u
            return fn(*a, **kw)
        return wrapper
    return deco


@app.before_request
def csrf_guard():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf") or ""
        if not secrets.compare_digest(sent, session["csrf"]):
            if request.path.startswith("/api/"):
                return err("Session expired - refresh the page", 400)
            abort(400)


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


@app.template_filter("bullets")
def bullets_filter(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^[\s\-•*]+", "", line).strip()
        if line:
            out.append(line)
    return out


@app.template_filter("csv")
def csv_filter(text):
    return [t.strip() for t in (text or "").split(",") if t.strip()]


# --------------------------------------------------------------- data builders
def load_sections(uid):
    return {s: many(f"SELECT * FROM {s} WHERE user_id=? ORDER BY {SECTION_ORDER[s]}", (uid,))
            for s in SECTIONS}


def load_certs(uid, public=False):
    sql = "SELECT * FROM certificates WHERE user_id=? "
    if public:
        sql += "AND status != 'rejected' "
    sql += "ORDER BY CASE status WHEN 'verified' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END, issue_date DESC, id DESC"
    return many(sql, (uid,))


def auto_summary(p, s, certs):
    """Generates a professional summary from the student's data when they left it blank."""
    edu = s["education"][0] if s["education"] else None
    # prefer technical skills in the sentence; fall back to everything if there are none
    pool = [x for x in s["skills"] if x["category"] in ("Technical", "Tools")] or s["skills"]
    skills = [x["name"] for x in pool[:4]]
    parts = []
    # "Final-year CSE student | Full-stack developer" -> who="Final-year CSE student", focus="Full-stack developer"
    segs = [x.strip() for x in re.split(r"\s*[|•·]\s*", p.get("headline") or "") if x.strip()]
    who = segs[0] if segs else "Motivated student"
    focus = ", ".join(segs[1:])
    if edu and edu.get("degree"):
        field = f" in {edu['field']}" if edu.get("field") else ""
        at = f" at {edu['institution']}" if edu.get("institution") else ""
        parts.append(f"{who} pursuing {edu['degree']}{field}{at}.")
    else:
        parts.append(f"{who} eager to learn and build real-world solutions.")
    if focus:
        parts.append(f"Focus area: {focus}.")
    if skills:
        parts.append("Hands-on skills include " + ", ".join(skills[:-1]) +
                     (" and " if len(skills) > 1 else "") + skills[-1] + ".")
    if s["projects"]:
        n = len(s["projects"])
        parts.append(f"Has built {n} project{'s' if n != 1 else ''}, including {s['projects'][0]['title']}.")
    if certs:
        n = len(certs)
        parts.append(f"Holds {n} certification{'s' if n != 1 else ''}, such as {certs[0]['title']}.")
    return " ".join(parts)


def build_view(uid, public=False):
    u = one("SELECT email FROM users WHERE id=?", (uid,))
    p = one("SELECT * FROM profiles WHERE user_id=?", (uid,))
    s = load_sections(uid)
    certs = load_certs(uid, public)
    summary = p["summary"].strip() or auto_summary(p, s, certs)
    passed = {r["skill"].lower(): r["pct"] for r in many(
        "SELECT skill, MAX(score*100/total) pct FROM skill_tests WHERE user_id=? AND status='done' "
        "AND score*100/total>=60 GROUP BY skill", (uid,))}
    for sk in s["skills"]:
        sk["tested"] = passed.get((sk["name"] or "").strip().lower())
    return dict(email=u["email"], p=p, edu=s["education"], skills=s["skills"],
                projects=s["projects"], exp=s["experience"], ach=s["achievements"],
                certs=certs, summary=summary, auto_summary=not p["summary"].strip())


ACTION_VERBS = {"built", "developed", "designed", "created", "implemented", "led", "managed",
                "improved", "optimized", "launched", "automated", "analyzed", "deployed",
                "engineered", "organized", "trained", "reduced", "increased", "won", "delivered",
                "integrated", "collaborated", "researched", "wrote", "tested", "configured"}


def completeness(p, s, certs):
    checks = [
        ("Add your name and headline", 10, bool(p["full_name"] and p["headline"]), "profile"),
        ("Add a phone number or location", 10, bool(p["phone"] or p["location"]), "profile"),
        ("Write a summary (or let us auto-write it - optional)", 10, len(p["summary"]) >= 40, "profile"),
        ("Add your education", 15, len(s["education"]) >= 1, "education"),
        ("Add at least 5 skills", 15, len(s["skills"]) >= 5, "skills"),
        ("Add at least 1 project", 15, len(s["projects"]) >= 1, "projects"),
        ("Add internship / experience", 5, len(s["experience"]) >= 1, "experience"),
        ("Upload at least 1 certificate", 10, len(certs) >= 1, "certificates"),
        ("Add GitHub or LinkedIn", 5, bool(p["github"] or p["linkedin"]), "profile"),
        ("Upload a profile photo", 5, bool(p["photo"]), "profile"),
    ]
    pct = sum(w for _, w, ok, _ in checks if ok)
    missing = [{"text": t, "weight": w, "tab": tab} for t, w, ok, tab in checks if not ok]
    return {"percent": pct, "missing": missing}


def ats_score(email, p, s, certs):
    score, tips = 0, []

    def add(points, ok, tip):
        nonlocal score
        if ok:
            score += points
        else:
            tips.append(tip)

    add(10, bool(email and p["phone"]), "Include both email and phone so recruiters can reach you.")
    add(10, bool(s["education"]), "List at least one education entry.")
    n_sk = len(s["skills"])
    add(15, n_sk >= 8, f"Add more skills ({n_sk}/8) - ATS filters match on keywords.")
    add(10, bool(p["github"] or p["linkedin"]), "Link your GitHub or LinkedIn.")
    add(10, len(certs) >= 2, "Two or more certificates strengthen a fresher resume.")
    descs = [x["description"] for x in s["projects"] + s["experience"] if x.get("description")]
    add(15, len(s["projects"]) >= 2, "Add at least 2 projects.")
    add(15, any(re.search(r"\d", d) for d in descs),
        "Quantify impact in descriptions (e.g. 'reduced load time by 30%', '500+ users').")
    verbs = 0
    for d in descs:
        for line in bullets_filter(d):
            if line.split(" ")[0].lower().strip(",.") in ACTION_VERBS:
                verbs += 1
    add(15, verbs >= 2, "Start bullet points with action verbs (Built, Designed, Led, Automated...).")
    return {"score": score, "tips": tips}


# ------------------------------------------------------------------- auth pages
_fail = {}  # (ip,email) -> [timestamps]


def too_many_attempts(key):
    now = time.time()
    _fail[key] = [t for t in _fail.get(key, []) if now - t < 300]
    return len(_fail[key]) >= 6


@app.route("/")
def landing():
    u = current_user()
    if u:
        return redirect("/admin" if u["role"] == "admin" else "/dashboard")
    return render_template("landing.html")


def log_event(kind, uid, email, role):
    """Records sign-ins for the admin activity feed. Never stores passwords. Never blocks a login."""
    try:
        get_db().execute(
            "INSERT INTO login_events(user_id,email,role,kind,ip,user_agent,created_at) VALUES(?,?,?,?,?,?,?)",
            (uid, clean_text(email, 120), role, kind, request.remote_addr or "",
             clean_text(request.headers.get("User-Agent"), 200), int(time.time())))
        get_db().commit()
    except sqlite3.Error:
        pass


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("auth.html", mode="register", error=None)
    name = clean_text(request.form.get("name"), 80)
    email = clean_text(request.form.get("email"), 120).lower()
    pw = request.form.get("password", "")
    error = None
    if not name:
        error = "Please enter your full name."
    elif not EMAIL_RE.match(email):
        error = "Please enter a valid email."
    elif len(pw) < 8 or not re.search(r"\d", pw) or not re.search(r"[A-Za-z]", pw):
        error = "Password needs 8+ characters with letters and numbers."
    elif one("SELECT 1 FROM users WHERE email=?", (email,)):
        error = "That email is already registered. Try signing in."
    if error:
        return render_template("auth.html", mode="register", error=error, name=name, email=email), 400
    db = get_db()
    cur = db.execute("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)",
                     (email, generate_password_hash(pw), "student", int(time.time())))
    db.execute("INSERT INTO profiles(user_id,full_name,slug) VALUES(?,?,?)",
               (cur.lastrowid, name, unique_slug(name)))
    db.commit()
    log_event("register", cur.lastrowid, email, "student")
    session.clear()
    session["uid"] = cur.lastrowid
    session["csrf"] = secrets.token_hex(16)
    return redirect("/dashboard")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("auth.html", mode="login", error=None)
    email = clean_text(request.form.get("email"), 120).lower()
    key = (request.remote_addr, email)
    if too_many_attempts(key):
        return render_template("auth.html", mode="login", email=email,
                               error="Too many attempts. Wait a few minutes and try again."), 429
    u = one("SELECT * FROM users WHERE email=?", (email,))
    if not u or not check_password_hash(u["password_hash"], request.form.get("password", "")):
        _fail.setdefault(key, []).append(time.time())
        log_event("failed", u["id"] if u else None, email, u["role"] if u else None)
        return render_template("auth.html", mode="login", email=email,
                               error="Incorrect email or password."), 401
    _fail.pop(key, None)
    log_event("login", u["id"], email, u["role"])
    session.clear()
    session["uid"] = u["id"]
    session["csrf"] = secrets.token_hex(16)
    return redirect("/admin" if u["role"] == "admin" else "/dashboard")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect("/")


# ---------------------------------------------------------------- student pages
@app.route("/dashboard")
@page_login("student")
def dashboard():
    return render_template("dashboard.html", user=g.user)


@app.route("/resume/<tpl>")
@page_login("student")
def my_resume(tpl):
    if tpl not in TEMPLATES:
        abort(404)
    return render_template("resume.html", v=build_view(g.user["id"]), tpl=tpl,
                           templates=TEMPLATES, public=False, slug=None,
                           embed=request.args.get("embed") == "1")


@app.route("/u/<slug>")
def portfolio(slug):
    p = one("SELECT * FROM profiles WHERE slug=?", (slug,))
    if not p:
        abort(404)
    me = current_user()
    owner = bool(me and (me["id"] == p["user_id"] or me["role"] == "admin"))
    if not p["is_public"] and not owner:
        abort(404)
    if not owner:
        get_db().execute("UPDATE profiles SET views=views+1 WHERE user_id=?", (p["user_id"],))
        get_db().commit()
    return render_template("portfolio.html", v=build_view(p["user_id"], public=not owner),
                           theme=request.args.get("theme") if request.args.get("theme") in THEMES
                           else p["theme"], slug=slug, preview=not p["is_public"])


@app.route("/u/<slug>/resume/<tpl>")
def public_resume(slug, tpl):
    p = one("SELECT * FROM profiles WHERE slug=?", (slug,))
    if not p or tpl not in TEMPLATES:
        abort(404)
    me = current_user()
    owner = bool(me and (me["id"] == p["user_id"] or me["role"] == "admin"))
    if not p["is_public"] and not owner:
        abort(404)
    return render_template("resume.html", v=build_view(p["user_id"], public=not owner), tpl=tpl,
                           templates=TEMPLATES, public=True, slug=slug,
                           embed=request.args.get("embed") == "1")


# ------------------------------------------------------------------ files
def sniff_ext(head, filename):
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    return None


def save_upload(file, allowed, max_bytes):
    data = file.read(max_bytes + 1)
    if not data:
        raise ValueError("The file is empty")
    if len(data) > max_bytes:
        raise ValueError(f"File is too large (max {max_bytes // (1024 * 1024)} MB)")
    ext = sniff_ext(data[:16], file.filename)
    if ext not in allowed:
        raise ValueError("Unsupported file type. Allowed: " + ", ".join(sorted(allowed)).upper())
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(UPLOAD_DIR, name), "wb") as f:
        f.write(data)
    return name


def remove_file(name):
    if name and re.match(r"^[0-9a-f]{32}\.(pdf|png|jpg)$", name):
        try:
            os.remove(os.path.join(UPLOAD_DIR, name))
        except FileNotFoundError:
            pass


@app.route("/files/certificate/<int:cid>")
def certificate_file(cid):
    c = one("SELECT c.*, p.is_public FROM certificates c JOIN profiles p ON p.user_id=c.user_id WHERE c.id=?", (cid,))
    if not c or not c["filename"]:
        abort(404)
    me = current_user()
    allowed = (me and (me["id"] == c["user_id"] or me["role"] == "admin")) or \
              (c["is_public"] and c["status"] != "rejected")
    if not allowed:
        abort(404)
    return send_from_directory(UPLOAD_DIR, c["filename"], as_attachment=False)


@app.route("/files/photo/<int:uid>")
def photo_file(uid):
    p = one("SELECT photo, is_public FROM profiles WHERE user_id=?", (uid,))
    me = current_user()
    owner = bool(me and (me["id"] == uid or me["role"] == "admin"))
    if not p or not p["photo"] or (not p["is_public"] and not owner):
        abort(404)
    return send_from_directory(UPLOAD_DIR, p["photo"])


# ---------------------------------------------------------------- student API
def recommend_with_links(skill_rows, location):
    """Recommender output plus ready-made search links (LinkedIn, Indeed, Naukri, ...) on the top roles."""
    res = recommender.recommend(skill_rows)
    for j in res["jobs"][:8]:
        j["links"] = skill_ai.job_links(j["title"], location or "")
    return res


@app.route("/api/me")
@api_login()
def api_me():
    uid = g.user["id"]
    if g.user["role"] != "student":  # admins have no student profile
        return jsonify(user=g.user)
    p = one("SELECT * FROM profiles WHERE user_id=?", (uid,))
    s = load_sections(uid)
    certs = load_certs(uid)
    return jsonify(user=g.user, profile=p, sections=s, certificates=certs,
                   completeness=completeness(p, s, certs),
                   ats=ats_score(g.user["email"], p, s, certs),
                   recommendations=recommend_with_links(s["skills"], p["location"]),
                   skill_vocab=recommender.VOCAB,
                   themes=THEMES, templates=TEMPLATES)


@app.route("/api/recommendations")
@api_login("student")
def api_recommendations():
    """Always computed from the skills currently stored in the database."""
    skills = many("SELECT name, level FROM skills WHERE user_id=?", (g.user["id"],))
    p = one("SELECT location FROM profiles WHERE user_id=?", (g.user["id"],))
    return jsonify(recommend_with_links(skills, p["location"]))


@app.route("/api/profile", methods=["PUT"])
@api_login("student")
def api_profile():
    d = request.get_json(silent=True) or {}
    uid = g.user["id"]
    try:
        vals = {
            "full_name": clean_text(d.get("full_name"), 80),
            "headline": clean_text(d.get("headline"), 120),
            "phone": clean_text(d.get("phone"), 30),
            "location": clean_text(d.get("location"), 80),
            "summary": clean_text(d.get("summary"), 900),
            "linkedin": clean_url(d.get("linkedin")),
            "github": clean_url(d.get("github")),
            "website": clean_url(d.get("website")),
            "is_public": 1 if d.get("is_public") else 0,
        }
    except ValueError as e:
        return err(str(e))
    if not vals["full_name"]:
        return err("Name is required")
    if vals["phone"] and not re.match(r"^[0-9+()\-\s]{7,20}$", vals["phone"]):
        return err("Phone number looks invalid")
    theme, tpl = d.get("theme"), d.get("resume_template")
    if theme not in THEMES or tpl not in TEMPLATES:
        return err("Unknown theme or template")
    vals["theme"], vals["resume_template"] = theme, tpl
    slug = clean_text(d.get("slug"), 40).lower()
    if not re.match(r"^[a-z0-9][a-z0-9-]{2,39}$", slug):
        return err("Portfolio URL: 3-40 characters, lowercase letters, numbers and dashes")
    if one("SELECT 1 FROM profiles WHERE slug=? AND user_id!=?", (slug, uid)):
        return err("That portfolio URL is taken")
    vals["slug"] = slug
    cols = ", ".join(f"{k}=?" for k in vals)
    get_db().execute(f"UPDATE profiles SET {cols} WHERE user_id=?", (*vals.values(), uid))
    get_db().commit()
    return jsonify(ok=True)


@app.route("/api/photo", methods=["POST", "DELETE"])
@api_login("student")
def api_photo():
    uid = g.user["id"]
    old = one("SELECT photo FROM profiles WHERE user_id=?", (uid,))["photo"]
    if request.method == "DELETE":
        remove_file(old)
        get_db().execute("UPDATE profiles SET photo='' WHERE user_id=?", (uid,))
        get_db().commit()
        return jsonify(ok=True)
    f = request.files.get("file")
    if not f:
        return err("Choose an image first")
    try:
        name = save_upload(f, {"png", "jpg"}, 2 * 1024 * 1024)
    except ValueError as e:
        return err(str(e))
    remove_file(old)
    get_db().execute("UPDATE profiles SET photo=? WHERE user_id=?", (name, uid))
    get_db().commit()
    return jsonify(ok=True)


def clean_item(section, d):
    cols = SECTIONS[section]
    out = {}
    for c in cols:
        if c == "level":
            try:
                out[c] = max(1, min(5, int(d.get(c) or 3)))
            except (TypeError, ValueError):
                out[c] = 3
        elif c == "link":
            out[c] = clean_url(d.get(c))
        else:
            out[c] = clean_text(d.get(c), 1500 if c in LONG_FIELDS else 200)
    if not out[cols[0]]:
        raise ValueError(f"'{cols[0].replace('_', ' ').title()}' is required")
    return out


@app.route("/api/<section>", methods=["POST"])
@api_login("student")
def create_item(section):
    if section not in SECTIONS:
        abort(404)
    try:
        vals = clean_item(section, request.get_json(silent=True) or {})
    except ValueError as e:
        return err(str(e))
    if one(f"SELECT COUNT(*) n FROM {section} WHERE user_id=?", (g.user["id"],))["n"] >= 60:
        return err("Limit reached for this section")
    cols = ", ".join(vals)
    marks = ", ".join("?" * len(vals))
    cur = get_db().execute(f"INSERT INTO {section}(user_id, {cols}) VALUES(?, {marks})",
                           (g.user["id"], *vals.values()))
    get_db().commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.route("/api/<section>/<int:iid>", methods=["PUT", "DELETE"])
@api_login("student")
def change_item(section, iid):
    if section not in SECTIONS:
        abort(404)
    if not one(f"SELECT 1 FROM {section} WHERE id=? AND user_id=?", (iid, g.user["id"])):
        return err("Not found", 404)
    if request.method == "DELETE":
        get_db().execute(f"DELETE FROM {section} WHERE id=?", (iid,))
    else:
        try:
            vals = clean_item(section, request.get_json(silent=True) or {})
        except ValueError as e:
            return err(str(e))
        sets = ", ".join(f"{k}=?" for k in vals)
        get_db().execute(f"UPDATE {section} SET {sets} WHERE id=?", (*vals.values(), iid))
    get_db().commit()
    return jsonify(ok=True)


def cert_fields(src):
    title = clean_text(src.get("title"), 150)
    if not title:
        raise ValueError("Certificate title is required")
    date = clean_text(src.get("issue_date"), 20)
    if date and not re.match(r"^\d{4}(-\d{2}){0,2}$", date):
        raise ValueError("Issue date must look like 2026-05 or 2026-05-14")
    return title, clean_text(src.get("issuer"), 120), date, clean_url(src.get("credential_url"))


@app.route("/api/certificates", methods=["POST"])
@api_login("student")
def add_certificate():
    uid = g.user["id"]
    try:
        title, issuer, date, url = cert_fields(request.form)
    except ValueError as e:
        return err(str(e))
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Please attach the certificate (PDF, PNG or JPG)")
    if one("SELECT COUNT(*) n FROM certificates WHERE user_id=?", (uid,))["n"] >= 40:
        return err("Certificate limit reached")
    try:
        name = save_upload(f, {"pdf", "png", "jpg"}, 5 * 1024 * 1024)
    except ValueError as e:
        return err(str(e))
    cur = get_db().execute(
        "INSERT INTO certificates(user_id,title,issuer,issue_date,credential_url,filename,original_name,created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (uid, title, issuer, date, url, name, clean_text(os.path.basename(f.filename), 120), int(time.time())))
    get_db().commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.route("/api/certificates/<int:cid>", methods=["PUT", "DELETE"])
@api_login("student")
def change_certificate(cid):
    c = one("SELECT * FROM certificates WHERE id=? AND user_id=?", (cid, g.user["id"]))
    if not c:
        return err("Not found", 404)
    if request.method == "DELETE":
        remove_file(c["filename"])
        get_db().execute("DELETE FROM certificates WHERE id=?", (cid,))
    else:
        try:
            title, issuer, date, url = cert_fields(request.get_json(silent=True) or {})
        except ValueError as e:
            return err(str(e))
        # editing a verified certificate sends it back for re-verification
        status = "pending" if (title != c["title"] or issuer != c["issuer"]) else c["status"]
        get_db().execute("UPDATE certificates SET title=?,issuer=?,issue_date=?,credential_url=?,status=? WHERE id=?",
                         (title, issuer, date, url, status, cid))
    get_db().commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ admin
@app.route("/admin")
@page_login("admin")
def admin_page():
    return render_template("admin.html", user=g.user)


@app.route("/api/admin/overview")
@api_login("admin")
def admin_overview():
    counts = {r["status"]: r["n"] for r in many("SELECT status, COUNT(*) n FROM certificates GROUP BY status")}
    students = many("""SELECT u.id, u.email, p.full_name, p.slug, p.is_public, p.views,
                              (SELECT COUNT(*) FROM certificates c WHERE c.user_id=u.id) certs,
                              (SELECT MAX(created_at) FROM login_events e WHERE e.user_id=u.id AND e.kind='login') last_login,
                              (SELECT COUNT(*) FROM login_events e WHERE e.user_id=u.id AND e.kind='login') logins,
                              (SELECT COUNT(*) FROM skill_tests t WHERE t.user_id=u.id AND t.status='done') quizzes
                       FROM users u JOIN profiles p ON p.user_id=u.id
                       WHERE u.role='student' ORDER BY u.id DESC""")
    for st in students:
        p = one("SELECT * FROM profiles WHERE user_id=?", (st["id"],))
        st["completeness"] = completeness(p, load_sections(st["id"]), load_certs(st["id"]))["percent"]
    return jsonify(counts=counts, students=students)


@app.route("/api/admin/certificates")
@api_login("admin")
def admin_certificates():
    status = request.args.get("status", "pending")
    if status not in ("pending", "verified", "rejected"):
        return err("Bad status")
    rows = many("""SELECT c.*, p.full_name, u.email FROM certificates c
                   JOIN users u ON u.id=c.user_id JOIN profiles p ON p.user_id=c.user_id
                   WHERE c.status=? ORDER BY c.created_at ASC""", (status,))
    return jsonify(certificates=rows)


@app.route("/api/admin/certificates/<int:cid>/review", methods=["POST"])
@api_login("admin")
def admin_review(cid):
    d = request.get_json(silent=True) or {}
    if d.get("status") not in ("verified", "rejected", "pending"):
        return err("Bad status")
    if not one("SELECT 1 FROM certificates WHERE id=?", (cid,)):
        return err("Not found", 404)
    get_db().execute("UPDATE certificates SET status=?, admin_note=? WHERE id=?",
                     (d["status"], clean_text(d.get("note"), 300), cid))
    get_db().commit()
    return jsonify(ok=True)


@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/api/"):
        return err("Not found", 404)
    return render_template("404.html"), 404


@app.errorhandler(413)
def too_big(_e):
    return err("File is too large", 413)


init_db()

import assistant  # noqa: E402  (needs the helpers above)
assistant.register(app, globals())


def create_admin(email, password):
    init_db()
    con = sqlite3.connect(DB_PATH)
    con.execute("INSERT OR REPLACE INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)",
                (email.lower(), generate_password_hash(password), "admin", int(time.time())))
    con.commit()
    con.close()
    print("Admin ready:", email)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "create-admin":
        create_admin(sys.argv[2], sys.argv[3])
    else:
        app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)),
                debug=os.environ.get("DEBUG", "0") == "1")
