# ============================================================
# memory_engine.py — MemoryMate V3  (Groq powered)
# ============================================================
#
# KEY IMPROVEMENTS:
#   • Timestamps stored in LOCAL time using system clock
#   • Time queries answer correctly using local time
#   • Structured Markdown answers with clear headings
#   • Past-topic detection returns memory_insight + memory_points
#   • Incognito mode = zero storage, zero retrieval
#   • Category auto-detection with DB persistence
# ============================================================

import sqlite3
import re
from datetime import datetime, timedelta, timezone
from groq import Groq
import config as cfg

# ── Groq client ───────────────────────────────────────────────
client = Groq(api_key=cfg.GROQ_API_KEY)

# ── Runtime state ─────────────────────────────────────────────
_memory_mode: bool = True
_current_user: str = ""


def set_memory_mode(enabled: bool):
    global _memory_mode
    _memory_mode = enabled


def is_memory_on() -> bool:
    return _memory_mode


def set_user(user_id: str):
    global _current_user
    _current_user = user_id


def current_user() -> str:
    return _current_user


# ── Time helpers ──────────────────────────────────────────────

def _now_local() -> datetime:
    """Return current local datetime (naive, from system clock)."""
    return datetime.now()


def _now_iso() -> str:
    """ISO string in LOCAL time for storage."""
    return _now_local().isoformat(timespec='seconds')


def _fmt_time(ts_str: str) -> str:
    """Pretty format a stored timestamp for display."""
    try:
        dt = datetime.fromisoformat(ts_str)
        now = _now_local()
        diff = now - dt
        if diff.days == 0:
            return "Today at " + dt.strftime("%I:%M %p")
        elif diff.days == 1:
            return "Yesterday at " + dt.strftime("%I:%M %p")
        elif diff.days < 7:
            return dt.strftime("%A at %I:%M %p")
        else:
            return dt.strftime("%b %d, %Y at %I:%M %p")
    except Exception:
        return ts_str


def _today_start_iso() -> str:
    n = _now_local()
    return n.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def _yesterday_range():
    n = _now_local()
    y_start = (n - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    y_end   = n.replace(hour=0, minute=0, second=0, microsecond=0)
    return y_start.isoformat(), y_end.isoformat()


def _week_start_iso() -> str:
    return (_now_local() - timedelta(days=7)).isoformat()


def _month_start_iso() -> str:
    return (_now_local() - timedelta(days=30)).isoformat()


# ── DB helpers ────────────────────────────────────────────────

def _get_conn():
    conn = sqlite3.connect("memorymate.db")
    conn.row_factory = sqlite3.Row
    return conn


def _save_conversation(user_msg: str, ai_msg: str, category: str, user_id: str):
    conn = _get_conn()
    conn.execute(
        """INSERT INTO conversations (user_id, user_msg, ai_msg, category, timestamp)
           VALUES (?, ?, ?, ?, ?)""",
        (user_id, user_msg, ai_msg, category, _now_iso())
    )
    conn.commit()
    conn.close()


def _get_past_on_topic(question: str, user_id: str, limit: int = 20) -> list:
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, user_msg, ai_msg, category, timestamp
           FROM conversations WHERE user_id=?
           ORDER BY timestamp DESC LIMIT 100""",
        (user_id,)
    ).fetchall()
    conn.close()

    if not rows:
        return []

    q_words = set(re.findall(r'\b\w{4,}\b', question.lower()))
    scored  = []
    for row in rows:
        text      = (row["user_msg"] + " " + row["ai_msg"]).lower()
        row_words = set(re.findall(r'\b\w{4,}\b', text))
        overlap   = len(q_words & row_words)
        if overlap > 0:
            scored.append((overlap, dict(row)))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:limit]]


def _get_all_tasks(user_id: str) -> list:
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, user_msg, ai_msg, category, timestamp
           FROM conversations
           WHERE user_id=? AND category IN ('Task','Goal','Learning','Project')
           ORDER BY timestamp DESC LIMIT 20""",
        (user_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _get_recent_turns(n: int, user_id: str) -> list:
    conn = _get_conn()
    rows = conn.execute(
        """SELECT user_msg, ai_msg FROM conversations
           WHERE user_id=? ORDER BY timestamp DESC LIMIT ?""",
        (user_id, n)
    ).fetchall()
    conn.close()
    return [dict(r) for r in reversed(rows)]


# ── Time query detection ──────────────────────────────────────

TIME_PATTERNS = {
    "last conversation": "last",
    "last chat":         "last",
    "this week":         "week",
    "today":             "today",
    "yesterday":         "yesterday",
    "this month":        "month",
    "summarize":         "summarize",
    "summary":           "summarize",
    "what did we":       "search_time",
    "what was our":      "search_time",
    "what have we":      "search_time",
    "my tasks":          "tasks",
    "my task":           "tasks",
    "what are my":       "tasks",
    "show my":           "tasks",
    "show tasks":        "tasks",
}


def _detect_time_query(q: str):
    ql = q.lower()
    for kw, qtype in TIME_PATTERNS.items():
        if kw in ql:
            return qtype
    if re.search(r'\b\d{1,2}\s*(am|pm)\b', ql) or \
       "at night" in ql or "in morning" in ql:
        return "search_time"
    return None


def _answer_time_query(question: str, qtype: str, user_id: str) -> str:
    conn = _get_conn()

    if qtype == "last":
        row = conn.execute(
            """SELECT user_msg, ai_msg, timestamp FROM conversations
               WHERE user_id=? ORDER BY timestamp DESC LIMIT 1""",
            (user_id,)
        ).fetchone()
        conn.close()
        if not row:
            return "You haven't had any previous conversations yet."
        return (
            f"## Last Conversation\n\n"
            f"**When:** {_fmt_time(row['timestamp'])}\n\n"
            f"**You asked:** {row['user_msg']}\n\n"
            f"**I replied:** {row['ai_msg'][:400]}"
            + ("…" if len(row['ai_msg']) > 400 else "")
        )

    elif qtype == "today":
        today_start = _today_start_iso()
        rows = conn.execute(
            """SELECT user_msg, timestamp FROM conversations
               WHERE user_id=? AND timestamp >= ? ORDER BY timestamp ASC""",
            (user_id, today_start)
        ).fetchall()
        conn.close()
        if not rows:
            return "No conversations found for today yet."
        lines = [f"- **{_fmt_time(r['timestamp'])}** — {r['user_msg'][:80]}" for r in rows]
        return (
            f"## Today's Conversations ({len(rows)} total)\n\n"
            + "\n".join(lines)
        )

    elif qtype == "yesterday":
        y_start, y_end = _yesterday_range()
        rows = conn.execute(
            """SELECT user_msg, timestamp FROM conversations
               WHERE user_id=? AND timestamp >= ? AND timestamp < ?
               ORDER BY timestamp ASC""",
            (user_id, y_start, y_end)
        ).fetchall()
        conn.close()
        if not rows:
            return "No conversations found for yesterday."
        lines = [f"- **{_fmt_time(r['timestamp'])}** — {r['user_msg'][:80]}" for r in rows]
        return (
            f"## Yesterday's Conversations ({len(rows)} total)\n\n"
            + "\n".join(lines)
        )

    elif qtype == "week":
        week_start = _week_start_iso()
        rows = conn.execute(
            """SELECT user_msg, category, timestamp FROM conversations
               WHERE user_id=? AND timestamp >= ? ORDER BY timestamp ASC""",
            (user_id, week_start)
        ).fetchall()
        conn.close()
        if not rows:
            return "No conversations found this week."
        cats = {}
        for r in rows:
            c = r["category"] or "General"
            cats.setdefault(c, []).append(r["user_msg"][:60])
        sections = []
        for cat, msgs in cats.items():
            sections.append(f"### {cat} ({len(msgs)} chats)\n" +
                            "\n".join(f"- {m}" for m in msgs[:3]) +
                            ("\n- …and more" if len(msgs) > 3 else ""))
        return f"## This Week — {len(rows)} Conversations\n\n" + "\n\n".join(sections)

    elif qtype == "month":
        month_start = _month_start_iso()
        rows = conn.execute(
            """SELECT COUNT(*) as cnt, category FROM conversations
               WHERE user_id=? AND timestamp >= ?
               GROUP BY category ORDER BY cnt DESC""",
            (user_id, month_start)
        ).fetchall()
        conn.close()
        if not rows:
            return "No conversations found this month."
        lines = [f"- **{r['category'] or 'General'}**: {r['cnt']} chats" for r in rows]
        return "## This Month's Breakdown\n\n" + "\n".join(lines)

    elif qtype == "tasks":
        tasks = _get_all_tasks(user_id)
        conn.close()
        if not tasks:
            return "You have no active tasks or goals recorded yet.\n\nMention tasks, goals, or projects in chat to start tracking them."
        by_cat = {}
        for t in tasks:
            by_cat.setdefault(t["category"], []).append(t)
        sections = []
        icons = {"Task":"✅", "Goal":"🎯", "Project":"🗂️", "Learning":"📚"}
        for cat, items in by_cat.items():
            lines = [f"- {icons.get(cat,'📌')} {t['user_msg'][:80]}" for t in items[:5]]
            sections.append(f"### {cat}\n" + "\n".join(lines))
        return "## Your Tasks & Goals\n\n" + "\n\n".join(sections)

    elif qtype == "summarize":
        rows = conn.execute(
            """SELECT user_msg FROM conversations
               WHERE user_id=? ORDER BY timestamp DESC LIMIT 20""",
            (user_id,)
        ).fetchall()
        conn.close()
        if not rows:
            return "Nothing to summarize yet."
        topics = list({r["user_msg"][:60] for r in rows})[:10]
        prompt = (
            "Summarize these recent conversation topics in 3-4 clear sentences. "
            "Be specific about what was learned or discussed.\n\n"
            "Topics:\n" + "\n".join(f"- {t}" for t in topics)
        )
        return "## Conversation Summary\n\n" + _llm(prompt, max_tokens=250)

    elif qtype == "search_time":
        # Check for specific hour
        time_match = re.search(r'\b(\d{1,2})\s*(am|pm)\b', question.lower())
        if time_match:
            hour     = int(time_match.group(1))
            meridiem = time_match.group(2)
            if meridiem == "pm" and hour != 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            rows = conn.execute(
                """SELECT user_msg, timestamp FROM conversations
                   WHERE user_id=? AND CAST(strftime('%H', timestamp) AS INTEGER) = ?
                   ORDER BY timestamp DESC LIMIT 10""",
                (user_id, hour)
            ).fetchall()
            conn.close()
            if not rows:
                return f"No conversations found at {time_match.group(0).upper()}."
            lines = [f"- **{_fmt_time(r['timestamp'])}** — {r['user_msg'][:80]}" for r in rows]
            return f"## Conversations at {time_match.group(0).upper()}\n\n" + "\n".join(lines)
        conn.close()
        return "Could not detect a specific time. Try: *'What did we discuss at 2pm?'*"

    conn.close()
    return ""


# ── LLM call (Groq) ───────────────────────────────────────────

def _llm(prompt: str, system: str = "", max_tokens: int = 600) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    try:
        resp = client.chat.completions.create(
            model=cfg.MODEL,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.7,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"[AI error: {e}]"


# ── Web search ────────────────────────────────────────────────

WEB_KEYWORDS = [
    "latest", "current", "today", "news", "2024", "2025", "2026",
    "right now", "recently", "this week", "new study", "trending",
    "price", "weather", "score", "live", "update", "who won",
    "what happened", "stock", "rate",
]


def _needs_web(q: str) -> bool:
    return getattr(cfg, "WEB_SEARCH_ENABLED", False) and \
           any(kw in q.lower() for kw in WEB_KEYWORDS)


def _do_web_search(question: str) -> str:
    try:
        from web_search import search_web, format_search_results
        results = search_web(question, max_results=cfg.WEB_SEARCH_RESULTS)
        if results:
            return format_search_results(results)
    except Exception:
        pass
    return ""


# ── Core AI generation ────────────────────────────────────────

def _generate_fresh_answer(question: str, web_context: str,
                           recent_turns: list) -> str:
    context_block = ""
    if recent_turns:
        lines = []
        for t in recent_turns[-4:]:
            lines.append(f"User: {t['user_msg']}")
            lines.append(f"Assistant: {t['ai_msg'][:150]}")
        context_block = "Recent conversation:\n" + "\n".join(lines) + "\n\n"

    if web_context:
        prompt = (f"{context_block}Using these web results:\n{web_context}\n\n"
                  f"Answer clearly: {question}")
    else:
        prompt = f"{context_block}Answer clearly: {question}"

    system = (
        "You are MemoryMate, a smart personal AI assistant. "
        "Give well-structured, clear answers using Markdown formatting. "
        "Use ## headings for multi-topic answers, bullet lists for comparisons, "
        "bold for key terms. Keep answers focused and helpful. "
        "Do not mention that you are an AI or that you lack memory — "
        "your memory system handles that separately."
    )
    return _llm(prompt, system=system, max_tokens=700)


def _generate_memory_points(question: str, past_rows: list) -> list:
    combined = "\n".join(
        f"- Asked ({_fmt_time(r['timestamp'])}): {r['user_msg'][:100]}\n"
        f"  Discussed: {r['ai_msg'][:150]}"
        for r in past_rows[:10]
    )
    prompt = (
        f"Current topic: {question}\n\n"
        f"Past conversations on this topic:\n{combined}\n\n"
        "Extract the most important points already discussed. "
        "Maximum 5 bullet points. Each max 15 words. "
        "Return ONLY bullet points starting with •"
    )
    raw     = _llm(prompt, max_tokens=250)
    bullets = [l.strip() for l in raw.splitlines()
               if l.strip().startswith(("•", "-", "*"))]
    bullets = ["• " + b.lstrip("•-* ").strip() for b in bullets]
    return bullets[:5]


def _generate_memory_insight(question: str, past_rows: list) -> str:
    if not past_rows:
        return ""
    first  = past_rows[-1]
    latest = past_rows[0]
    prompt = (
        f"Current question: {question}\n"
        f"We first discussed this on {_fmt_time(first['timestamp'])} "
        f"and most recently on {_fmt_time(latest['timestamp'])}.\n\n"
        "Write ONE sentence (max 20 words) noting that we have discussed this topic before. "
        "Mention the date naturally. Start with 'We've discussed this' or similar."
    )
    return _llm(prompt, max_tokens=60)


def _generate_progress(question: str, past_rows: list, all_tasks: list) -> str:
    q_words = set(re.findall(r'\b\w{4,}\b', question.lower()))

    related_tasks = []
    for t in all_tasks:
        text  = (t["user_msg"] + " " + t["ai_msg"]).lower()
        words = set(re.findall(r'\b\w{4,}\b', text))
        if q_words & words:
            related_tasks.append(t)

    if related_tasks:
        icons = {"Task":"✅","Goal":"🎯","Project":"🗂️","Learning":"📚"}
        lines = [f"- {icons.get(t['category'],'📌')} [{t['category']}] {t['user_msg'][:70]}"
                 for t in related_tasks[:5]]
        return "**Ongoing on this topic:**\n" + "\n".join(lines)

    if len(past_rows) >= 2:
        first = past_rows[-1]
        last  = past_rows[0]
        prompt = (
            f"Topic: {question}\n"
            f"First discussed {_fmt_time(first['timestamp'])}: {first['user_msg'][:80]}\n"
            f"Most recent {_fmt_time(last['timestamp'])}: {last['user_msg'][:80]}\n\n"
            "Write 1 sentence (max 20 words) noting progress. Start with 'Progress:'"
        )
        return _llm(prompt, max_tokens=80)

    return ""


def _generate_suggestion(question: str, bullets: list, fresh_answer: str) -> str:
    context = "\n".join(bullets[:3]) if bullets else ""
    prompt = (
        f"Question: {question}\n"
        f"Answer summary: {fresh_answer[:200]}\n"
        f"Past context: {context}\n\n"
        "Suggest ONE helpful next step or follow-up question (max 15 words). "
        "Be specific and actionable. Start with a relevant emoji."
    )
    return _llm(prompt, max_tokens=60)


def _detect_category(question: str, answer: str) -> str:
    prompt = (
        f"Classify into ONE category.\n"
        f"Q: {question}\nA: {answer[:100]}\n\n"
        "Categories: Learning, Task, Goal, Project, General, Health, Tech, Finance, Personal\n"
        "Return ONLY the category name, nothing else."
    )
    cat   = _llm(prompt, max_tokens=10).strip()
    valid = {"Learning","Task","Goal","Project","General",
             "Health","Tech","Finance","Personal"}
    return cat if cat in valid else "General"


# ── Main pipeline ─────────────────────────────────────────────

def query_memory(question: str, user_id: str = None,
                 force_web: bool = False,
                 session_id: str = None) -> dict:
    uid = user_id or _current_user

    # ── INCOGNITO MODE ────────────────────────────────────────
    if not _memory_mode:
        web_ctx = _do_web_search(question) if _needs_web(question) else ""
        fresh   = _generate_fresh_answer(question, web_ctx, [])
        sugg    = _generate_suggestion(question, [], fresh)
        return {
            "fresh_answer":   fresh,
            "memory_points":  [],
            "memory_insight": "",
            "progress":       "",
            "suggestion":     sugg,
            "has_memory":     False,
            "used_web":       bool(web_ctx),
            "category":       "General",
            "memory_stored":  False,
            "is_time_query":  False,
        }

    # ── TIME QUERY ────────────────────────────────────────────
    time_type = _detect_time_query(question)
    if time_type:
        answer = _answer_time_query(question, time_type, uid)
        if answer:
            return {
                "fresh_answer":   answer,
                "memory_points":  [],
                "memory_insight": "",
                "progress":       "",
                "suggestion":     "💬 Want me to go deeper on any of these?",
                "has_memory":     False,
                "used_web":       False,
                "category":       "General",
                "memory_stored":  False,
                "is_time_query":  True,
            }

    # ── NORMAL QUERY ─────────────────────────────────────────

    past_rows    = _get_past_on_topic(question, uid)
    has_memory   = len(past_rows) > 0
    recent_turns = _get_recent_turns(cfg.RECENT_TURNS_IN_PROMPT, uid)

    web_ctx  = ""
    used_web = False
    if force_web or _needs_web(question):
        web_ctx  = _do_web_search(question)
        used_web = bool(web_ctx)

    fresh_answer = _generate_fresh_answer(question, web_ctx, recent_turns)

    memory_points  = []
    memory_insight = ""
    if has_memory:
        memory_points  = _generate_memory_points(question, past_rows)
        memory_insight = _generate_memory_insight(question, past_rows)

    all_tasks = _get_all_tasks(uid)
    progress  = _generate_progress(question, past_rows, all_tasks)
    suggestion = _generate_suggestion(question, memory_points, fresh_answer)

    category = _detect_category(question, fresh_answer)
    _save_conversation(question, fresh_answer, category, uid)

    return {
        "fresh_answer":   fresh_answer,
        "memory_points":  memory_points,
        "memory_insight": memory_insight,
        "progress":       progress,
        "suggestion":     suggestion,
        "has_memory":     has_memory,
        "used_web":       used_web,
        "category":       category,
        "memory_stored":  True,
        "is_time_query":  False,
        # backward compat
        "smart_summary":  memory_insight,
        "is_task":        bool(all_tasks),
        "frequency":      "",
    }


# ── Sidebar helpers ───────────────────────────────────────────

def get_recent_chats(limit: int = 15, user_id: str = "") -> list:
    uid = user_id or _current_user
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, user_msg, category, timestamp
           FROM conversations WHERE user_id=?
           ORDER BY timestamp DESC LIMIT ?""",
        (uid, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_categories(user_id: str = "") -> list:
    uid = user_id or _current_user
    conn = _get_conn()
    rows = conn.execute(
        "SELECT DISTINCT category FROM conversations WHERE user_id=?",
        (uid,)
    ).fetchall()
    conn.close()
    return [r["category"] for r in rows if r["category"]]
