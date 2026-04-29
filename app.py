# ============================================================
# app.py — MemoryMate V3  (Groq powered)
# ============================================================

import sqlite3
from flask import (Flask, render_template, request, redirect,
                   url_for, session, jsonify, flash)
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, timedelta
import memory_engine as me

app = Flask(__name__)
app.secret_key = "memorymate-v3-change-this"


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def _get_conn():
    conn = sqlite3.connect("memorymate.db")
    conn.row_factory = sqlite3.Row
    return conn


def _fmt_dt(ts_str: str) -> str:
    """Return human-readable datetime from ISO string."""
    try:
        dt = datetime.fromisoformat(ts_str)
        # Convert UTC → local-ish label
        now = datetime.utcnow()
        diff = now - dt
        if diff.days == 0:
            return "Today " + dt.strftime("%I:%M %p")
        elif diff.days == 1:
            return "Yesterday " + dt.strftime("%I:%M %p")
        elif diff.days < 7:
            return dt.strftime("%A %I:%M %p")
        else:
            return dt.strftime("%b %d, %Y %I:%M %p")
    except Exception:
        return ts_str


# ── Auth ──────────────────────────────────────────────────────

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        conn = _get_conn()
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE username=?", (username,)
        ).fetchone()
        conn.close()
        if row and check_password_hash(row[1], password):
            session["user_id"]  = str(row[0])
            session["username"] = username
            me.set_user(str(row[0]))
            return redirect(url_for("index"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email    = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm  = request.form.get("confirm_password", "")

        if len(username) < 3:
            flash("Username must be at least 3 characters.", "error")
            return render_template("register.html")
        if password != confirm:
            flash("Passwords do not match.", "error")
            return render_template("register.html")
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html")

        conn = _get_conn()
        try:
            conn.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (?,?,?)",
                (username, email, generate_password_hash(password))
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            flash("Username or email already taken.", "error")
            return render_template("register.html")
        conn.close()
        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    me.set_memory_mode(True)
    return redirect(url_for("login"))


# ── Main chat page ─────────────────────────────────────────────

@app.route("/")
@login_required
def index():
    me.set_user(session["user_id"])
    recent = me.get_recent_chats(limit=15, user_id=session["user_id"])
    return render_template("chat.html",
                           user=session["username"],
                           recent_chats=recent,
                           memory_on=me.is_memory_on())


# ── Chat API ──────────────────────────────────────────────────

@app.route("/chat", methods=["POST"])
@login_required
def chat():
    me.set_user(session["user_id"])
    data = request.get_json(force=True) or {}
    q    = data.get("q", "").strip()
    if not q:
        return jsonify({"fresh_answer": "Please type a message."}), 400

    result = me.query_memory(
        question=q,
        user_id=session["user_id"],
        force_web=data.get("force_web", False),
    )
    return jsonify(result)


# ── Past chat (updated: returns full user_msg + ai_msg) ───────

@app.route("/chat/<int:chat_id>")
@login_required
def get_chat(chat_id):
    conn = _get_conn()
    row = conn.execute(
        "SELECT user_msg, ai_msg, timestamp FROM conversations WHERE id=? AND user_id=?",
        (chat_id, session["user_id"])
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"summary": "Not found."})
    return jsonify({
        "user_msg":  row["user_msg"],
        "ai_msg":    row["ai_msg"],
        "timestamp": _fmt_dt(row["timestamp"]),
    })


# ── Incognito toggle ──────────────────────────────────────────

@app.route("/toggle_memory", methods=["POST"])
@login_required
def toggle_memory():
    me.set_memory_mode(not me.is_memory_on())
    return jsonify({"memory_on": me.is_memory_on()})


# ── Sidebar data API ──────────────────────────────────────────

@app.route("/api/sidebar")
@login_required
def api_sidebar():
    uid    = session["user_id"]
    recent = me.get_recent_chats(limit=15, user_id=uid)

    conn = _get_conn()
    proj_count  = conn.execute(
        "SELECT COUNT(*) FROM conversations WHERE user_id=? AND category IN ('Task','Goal','Project')",
        (uid,)
    ).fetchone()[0]
    topic_count = conn.execute(
        "SELECT COUNT(DISTINCT category) FROM conversations WHERE user_id=?",
        (uid,)
    ).fetchone()[0]
    conn.close()

    return jsonify({
        "recent":        recent,
        "project_count": proj_count,
        "topic_count":   topic_count,
    })


# ── Panel data APIs ───────────────────────────────────────────

@app.route("/api/panel/topics")
@login_required
def panel_topics():
    uid  = session["user_id"]
    conn = _get_conn()

    total_chats = conn.execute(
        "SELECT COUNT(*) FROM conversations WHERE user_id=?", (uid,)
    ).fetchone()[0]

    rows = conn.execute(
        """SELECT category, COUNT(*) as count, MAX(timestamp) as last_ts
           FROM conversations WHERE user_id=?
           GROUP BY category ORDER BY count DESC""",
        (uid,)
    ).fetchall()
    conn.close()

    topics = [
        {
            "category":  r["category"] or "General",
            "count":     r["count"],
            "last_date": _fmt_dt(r["last_ts"]),
        }
        for r in rows
    ]

    top_cat = topics[0]["category"] if topics else None
    top_cnt = topics[0]["count"]    if topics else 0

    return jsonify({
        "total":       len(topics),
        "total_chats": total_chats,
        "top_cat":     top_cat,
        "top_cnt":     top_cnt,
        "topics":      topics,
    })


@app.route("/api/panel/projects")
@login_required
def panel_projects():
    uid  = session["user_id"]
    conn = _get_conn()

    items = conn.execute(
        """SELECT id, user_msg, ai_msg, category, timestamp
           FROM conversations
           WHERE user_id=? AND category IN ('Task','Goal','Project','Learning')
           ORDER BY timestamp DESC LIMIT 30""",
        (uid,)
    ).fetchall()

    proj_count     = sum(1 for r in items if r["category"] == "Project")
    task_count     = sum(1 for r in items if r["category"] == "Task")
    learning_count = sum(1 for r in items if r["category"] == "Learning")

    conn.close()

    return jsonify({
        "project_count":  proj_count,
        "task_count":     task_count,
        "learning_count": learning_count,
        "items": [
            {
                "id":        r["id"],
                "user_msg":  r["user_msg"],
                "ai_msg":    r["ai_msg"],
                "category":  r["category"],
                "timestamp": _fmt_dt(r["timestamp"]),
            }
            for r in items
        ],
    })


@app.route("/api/panel/progress")
@login_required
def panel_progress():
    uid  = session["user_id"]
    now  = datetime.utcnow()
    conn = _get_conn()

    total = conn.execute(
        "SELECT COUNT(*) FROM conversations WHERE user_id=?", (uid,)
    ).fetchone()[0]

    today_start = now.replace(hour=0, minute=0, second=0).isoformat()
    today_count = conn.execute(
        "SELECT COUNT(*) FROM conversations WHERE user_id=? AND timestamp >= ?",
        (uid, today_start)
    ).fetchone()[0]

    week_start  = (now - timedelta(days=7)).isoformat()
    week_count  = conn.execute(
        "SELECT COUNT(*) FROM conversations WHERE user_id=? AND timestamp >= ?",
        (uid, week_start)
    ).fetchone()[0]

    active_days = conn.execute(
        """SELECT COUNT(DISTINCT DATE(timestamp)) FROM conversations WHERE user_id=?""",
        (uid,)
    ).fetchone()[0]

    by_cat = conn.execute(
        """SELECT category, COUNT(*) as count, MAX(timestamp) as last_ts
           FROM conversations WHERE user_id=?
           GROUP BY category ORDER BY count DESC""",
        (uid,)
    ).fetchall()

    conn.close()

    return jsonify({
        "total":       total,
        "today":       today_count,
        "today_date":  now.strftime("%b %d"),
        "week":        week_count,
        "active_days": active_days,
        "by_category": [
            {
                "category":  r["category"] or "General",
                "count":     r["count"],
                "last_date": _fmt_dt(r["last_ts"]),
            }
            for r in by_cat
        ],
    })


# ── Run ───────────────────────────────────────────────────────

if __name__ == "__main__":
    from db import init_db
    init_db()
    app.run(debug=True)
