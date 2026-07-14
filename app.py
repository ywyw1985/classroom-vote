"""
Classroom Instant Poll & Check-in Tool v2

Features:
- Single-choice and multi-select polls with optional password and countdown
- Anonymous voting mode
- Real-time bar chart results on teacher dashboard
- Class check-in with roster import and absent detection
- Poll and check-in results CSV export
- SQLite persistence across restarts
- Simple teacher password protection
"""
import csv
import io
import os
import sqlite3
import time
import threading
import uuid
from datetime import datetime, timezone
from flask import (
    Flask, render_template, request, jsonify, redirect,
    url_for, make_response, Response, session, abort
)
import qrcode
import json

# ---------------------------------------------------------------------------
# App Setup
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "classroom-poll-secret-" + uuid.uuid4().hex[:16])

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "polls.db")
_db_lock = threading.Lock()


def get_db():
    """Get a thread-local database connection."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """Initialize the database schema."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS polls (
            id TEXT PRIMARY KEY,
            question TEXT NOT NULL,
            poll_type TEXT NOT NULL DEFAULT 'single',
            options TEXT NOT NULL,
            created_at REAL NOT NULL,
            closed INTEGER NOT NULL DEFAULT 0,
            expired INTEGER NOT NULL DEFAULT 0,
            requires_password INTEGER NOT NULL DEFAULT 0,
            password_hash TEXT,
            duration_seconds INTEGER,
            anonymous INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id TEXT NOT NULL,
            nickname TEXT,
            selections TEXT NOT NULL,
            submitted_at REAL NOT NULL,
            FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS checkins (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            created_at REAL NOT NULL,
            closed INTEGER NOT NULL DEFAULT 0,
            roster_imported INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS checkin_attendees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checkin_id TEXT NOT NULL,
            name TEXT NOT NULL,
            n_number TEXT NOT NULL,
            checked_at REAL NOT NULL,
            FOREIGN KEY (checkin_id) REFERENCES checkins(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS checkin_roster (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checkin_id TEXT NOT NULL,
            name TEXT NOT NULL,
            n_number TEXT NOT NULL,
            FOREIGN KEY (checkin_id) REFERENCES checkins(id) ON DELETE CASCADE
        );
    """)
    conn.commit()
    conn.close()


init_db()


# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------
def _new_id():
    """Generate a 6-character short code."""
    return uuid.uuid4().hex[:6]


def _hash_pw(password):
    """Simple hash for password storage."""
    return "sha256:" + __import__("hashlib").sha256(password.encode()).hexdigest()


def _verify_pw(stored_hash, password):
    """Verify a password against stored hash."""
    if not stored_hash or not stored_hash.startswith("sha256:"):
        return False
    return stored_hash == _hash_pw(password)


def _serialize_poll_row(row, include_votes=False):
    """Convert a database poll row to a JSON-serializable dict."""
    options = row["options"].split("\x1f")  # Using unit separator as delimiter
    results = []
    total = 0
    for i, opt in enumerate(options):
        count = 0
        if include_votes:
            conn = get_db()
            rows = conn.execute(
                "SELECT selections FROM votes WHERE poll_id=? AND nickname=?",
                (row["id"], "")
            ).fetchall()
            conn.close()
            for v in rows:
                sel = json.loads(v["selections"])
                if i in sel:
                    count += 1
        results.append({"index": i, "text": opt, "count": count})
        total += count

    return {
        "id": row["id"],
        "question": row["question"],
        "poll_type": row["poll_type"],
        "options": options,
        "results": results,
        "total_votes": total,
        "closed": bool(row["closed"]),
        "expired": bool(row["expired"]),
        "requires_password": bool(row["requires_password"]),
        "duration_seconds": row["duration_seconds"],
        "anonymous": bool(row["anonymous"]),
        "created_at": row["created_at"],
    }


# ---------------------------------------------------------------------------
# Auth Middleware
# ---------------------------------------------------------------------------
def require_auth():
    """Check if teacher is authenticated. Skip if no password is set."""
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()
    if not row:
        return True  # No password set, allow access
    if session.get("authenticated"):
        return True
    return False


def auth_required_error():
    """Return 401 if auth is required but not met."""
    if not require_auth():
        return None
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()
    if row and not session.get("authenticated"):
        return jsonify({"error": "Authentication required"}), 401
    return None


# ---------------------------------------------------------------------------
# Page Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    """Home page: teacher dashboard or student poll entry."""
    # Check for poll_code query param
    poll_code = request.args.get("code")
    if poll_code:
        conn = get_db()
        poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_code,)).fetchone()
        conn.close()
        if poll:
            return redirect(url_for("vote", poll_id=poll_code))
        else:
            return render_template("error.html", message="Poll not found. Please check the code and try again."), 404

    # Check for checkin_code query param
    ci_code = request.args.get("ci")
    if ci_code:
        conn = get_db()
        ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_code,)).fetchone()
        conn.close()
        if ci:
            return redirect(url_for("checkin_join", ci_id=ci_code))
        else:
            return render_template("error.html", message="Check-in session not found."), 404

    # Teacher dashboard
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    with _db_lock:
        conn = get_db()
        polls = conn.execute(
            "SELECT * FROM polls ORDER BY created_at DESC"
        ).fetchall()
        checkins = conn.execute(
            "SELECT * FROM checkins ORDER BY created_at DESC"
        ).fetchall()
        conn.close()

        history = []
        for p in polls:
            # Check if expired
            if p["duration_seconds"] and not p["closed"]:
                elapsed = time.time() - p["created_at"]
                if elapsed >= p["duration_seconds"]:
                    p2 = dict(p)
                    p2["expired"] = True
                    history.append(_format_history_item(p2, "poll"))
                else:
                    history.append(_format_history_item(p, "poll"))
            else:
                history.append(_format_history_item(p, "poll"))
        for c in checkins:
            history.append(_format_history_item(c, "checkin"))

        history.sort(key=lambda x: x["created_at"], reverse=True)
    return render_template("index.html", history=history)


def _format_history_item(row, rtype):
    """Format a poll or checkin row for the history list."""
    if rtype == "poll":
        conn = get_db()
        vote_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM votes WHERE poll_id=?", (row["id"],)
        ).fetchone()["cnt"]
        conn.close()
        return {
            "id": row["id"],
            "question": row["question"],
            "type": "poll",
            "total_votes": vote_count,
            "closed": bool(row["closed"]),
            "expired": bool(row["expired"] if row["expired"] else False),
            "poll_type": row["poll_type"],
            "anonymous": bool(row["anonymous"]),
            "requires_password": bool(row["requires_password"]),
            "created_at": row["created_at"],
        }
    else:
        conn = get_db()
        att_count = conn.execute(
            "SELECT COUNT(DISTINCT n_number) as cnt FROM checkin_attendees WHERE checkin_id=?", (row["id"],)
        ).fetchone()["cnt"]
        conn.close()
        return {
            "id": row["id"],
            "question": row["title"],
            "type": "checkin",
            "total_votes": att_count,
            "closed": bool(row["closed"]),
            "roster_imported": bool(row["roster_imported"]),
            "created_at": row["created_at"],
        }


# ---- Login ----
@app.route("/login", methods=["GET", "POST"])
def login():
    """Teacher login page."""
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()
    has_password = bool(row)

    if request.method == "POST":
        password = request.form.get("password", "").strip()
        if _verify_pw(row["value"] if row else "", password):
            session["authenticated"] = True
            return redirect(url_for("index"))
        return render_template("login.html", error="Incorrect password"), 401

    return render_template("login.html", has_password=has_password)


@app.route("/logout")
def logout():
    session.pop("authenticated", None)
    return redirect(url_for("index"))


# ---- Settings ----
@app.route("/settings", methods=["GET", "POST"])
def settings():
    """Teacher settings page."""
    if not require_auth():
        return redirect(url_for("login"))

    conn = get_db()
    pw_row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()

    if request.method == "POST":
        action = request.form.get("action")
        if action == "set_password":
            new_pw = request.form.get("new_password", "").strip()
            if new_pw:
                conn = get_db()
                conn.execute("INSERT OR REPLACE INTO settings VALUES ('password', ?)", (_hash_pw(new_pw),))
                conn.commit()
                conn.close()
                session["authenticated"] = True
        elif action == "clear_password":
            conn = get_db()
            conn.execute("DELETE FROM settings WHERE key='password'")
            conn.commit()
            conn.close()
            session.pop("authenticated", None)
        return redirect(url_for("index"))

    return render_template("settings.html", has_password=bool(pw_row))


# ---- Poll Routes ----
@app.route("/host/<poll_id>")
def host(poll_id):
    """Teacher dashboard: real-time poll results."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    conn.close()
    if not poll:
        return render_template("error.html", message="Poll not found."), 404

    # Check expiry
    if poll["duration_seconds"] and not poll["closed"]:
        elapsed = time.time() - poll["created_at"]
        if elapsed >= poll["duration_seconds"]:
            conn = get_db()
            conn.execute("UPDATE polls SET expired=1 WHERE id=?", (poll_id,))
            conn.commit()
            conn.close()
            poll = dict(poll)
            poll["expired"] = True

    return render_template("host.html", poll=_serialize_poll_for_template(poll))


@app.route("/vote/<poll_id>")
def vote(poll_id):
    """Student poll page."""
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    conn.close()
    if not poll:
        return render_template("error.html", message="Poll not found."), 404

    # Check expiry
    if poll["duration_seconds"] and not poll["closed"]:
        elapsed = time.time() - poll["created_at"]
        if elapsed >= poll["duration_seconds"]:
            conn = get_db()
            conn.execute("UPDATE polls SET expired=1 WHERE id=?", (poll_id,))
            conn.commit()
            conn.close()
            return render_template("error.html", message="This poll has expired."), 410

    # Check closed
    if poll["closed"]:
        return render_template("error.html", message="This poll is closed."), 403

    # Check password
    password_ok = True
    if poll["requires_password"]:
        entered_pw = request.form.get("poll_password")
        if entered_pw and _verify_pw(poll["password_hash"], entered_pw):
            session[f"poll_pw_{poll_id}"] = True
        elif session.get(f"poll_pw_{poll_id}"):
            pass
        else:
            return render_template("vote_password.html", poll_id=poll_id)

    # Get voter info from cookie
    voted_nickname = request.cookies.get(f"voted_{poll_id}")

    return render_template("vote.html", poll=_serialize_poll_for_template(poll),
                           voted_nickname=voted_nickname, password_ok=password_ok)


def _serialize_poll_for_template(poll_row):
    """Serialize poll row for template rendering (lightweight)."""
    options = poll_row["options"].split("\x1f")
    conn = get_db()
    rows = conn.execute(
        "SELECT selections FROM votes WHERE poll_id=?", (poll_row["id"],)
    ).fetchall()
    conn.close()

    results = []
    for i, opt in enumerate(options):
        count = 0
        for v in rows:
            sel = json.loads(v["selections"])
            if i in sel:
                count += 1
        results.append({"index": i, "text": opt, "count": count})

    total = sum(r["count"] for r in results)
    return {
        "id": poll_row["id"],
        "question": poll_row["question"],
        "poll_type": poll_row["poll_type"],
        "options": options,
        "results": results,
        "total_votes": total,
        "closed": bool(poll_row["closed"]),
        "expired": bool(poll_row["expired"] if poll_row["expired"] else False),
        "requires_password": bool(poll_row["requires_password"]),
        "anonymous": bool(poll_row["anonymous"]),
        "duration_seconds": poll_row["duration_seconds"],
        "created_at": poll_row["created_at"],
    }


# ---- Check-in Routes ----
@app.route("/checkin/host/<ci_id>")
def checkin_host(ci_id):
    """Teacher check-in dashboard."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    conn.close()
    if not ci:
        return render_template("error.html", message="Check-in session not found."), 404

    return render_template("checkin_host.html", ci=_serialize_checkin_for_template(ci))


@app.route("/checkin/join/<ci_id>")
def checkin_join(ci_id):
    """Student check-in page."""
    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    conn.close()
    if not ci:
        return render_template("error.html", message="Check-in session not found."), 404

    if ci["closed"]:
        return render_template("error.html", message="This check-in is closed.")

    # Get roster if imported
    roster = []
    if ci["roster_imported"]:
        roster_rows = conn.execute(
            "SELECT name, n_number FROM checkin_roster WHERE checkin_id=? ORDER BY n_number", (ci_id,)
        ).fetchall()
        roster = [{"name": r["name"], "n_number": r["n_number"]} for r in roster_rows]
        conn.close()
    else:
        conn.close()

    return render_template("checkin_join.html", ci=_serialize_checkin_for_template(ci), roster=roster)


def _serialize_checkin_for_template(ci_row):
    """Serialize checkin row for template."""
    conn = get_db()
    rows = conn.execute(
        "SELECT name, n_number, checked_at FROM checkin_attendees WHERE checkin_id=? ORDER BY checked_at",
        (ci_row["id"],)
    ).fetchall()
    attendees = [{"name": r["name"], "n_number": r["n_number"], "at": r["checked_at"]} for r in rows]
    conn.close()
    return {
        "id": ci_row["id"],
        "title": ci_row["title"],
        "attendees": attendees,
        "count": len(set(a["n_number"] for a in attendees)),
        "closed": bool(ci_row["closed"]),
        "created_at": ci_row["created_at"],
    }


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------

# ---- Poll APIs ----
@app.route("/api/polls", methods=["POST"])
def api_create_poll():
    """Create a new poll."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    options = data.get("options", [])
    poll_type = data.get("poll_type", "single")
    duration = data.get("duration_seconds")
    anonymous = bool(data.get("anonymous", False))
    requires_password = bool(data.get("requires_password", False))
    password = data.get("password", "")

    if not question:
        return jsonify({"error": "Question cannot be empty"}), 400
    if len(options) < 2:
        return jsonify({"error": "At least 2 options required"}), 400
    if len(options) > 10:
        return jsonify({"error": "Maximum 10 options allowed"}), 400

    poll_id = _new_id()
    with _db_lock:
        conn = get_db()
        pw_hash = _hash_pw(password) if requires_password and password else None
        conn.execute(
            "INSERT INTO polls (id, question, poll_type, options, created_at, closed, expired, requires_password, password_hash, duration_seconds, anonymous) "
            "VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?)",
            (poll_id, question, poll_type, "\x1f".join(str(o).strip() for o in options),
             time.time(), pw_hash, duration, anonymous)
        )
        conn.commit()
        conn.close()

    return jsonify({"id": poll_id}), 201


@app.route("/api/polls/<poll_id>", methods=["GET"])
def api_get_poll(poll_id):
    """Get poll details and results."""
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    conn.close()
    if not poll:
        return jsonify({"error": "Poll not found"}), 404

    # Auto-expire
    if poll["duration_seconds"] and not poll["closed"]:
        elapsed = time.time() - poll["created_at"]
        if elapsed >= poll["duration_seconds"]:
            conn = get_db()
            conn.execute("UPDATE polls SET expired=1, closed=1 WHERE id=?", (poll_id,))
            conn.commit()
            conn.close()
            poll = dict(poll)
            poll["expired"] = True
            poll["closed"] = True

    return jsonify(_serialize_poll_for_template(poll))


@app.route("/api/polls/<poll_id>/vote", methods=["POST"])
def api_vote(poll_id):
    """Submit a vote."""
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    if not poll:
        conn.close()
        return jsonify({"error": "Poll not found"}), 404

    if poll["closed"] or poll["expired"]:
        conn.close()
        return jsonify({"error": "Poll is closed or expired"}), 400

    data = request.get_json(silent=True) or {}
    nickname = (data.get("nickname") or "").strip() if not poll["anonymous"] else ""
    selections = data.get("selections", [data.get("option", -1)])

    if isinstance(selections, int):
        selections = [selections]

    if not poll["anonymous"] and not nickname:
        conn.close()
        return jsonify({"error": "Please enter a nickname"}), 400

    # Validate selections
    options = poll["options"].split("\x1f")
    for s in selections:
        try:
            s = int(s)
        except (TypeError, ValueError):
            conn.close()
            return jsonify({"error": "Invalid selection"}), 400
        if s < 0 or s >= len(options):
            conn.close()
            return jsonify({"error": "Invalid option"}), 400

    # Remove previous vote from this nickname (if not anonymous)
    if not poll["anonymous"] and nickname:
        conn.execute("DELETE FROM votes WHERE poll_id=? AND nickname=?", (poll_id, nickname))

    with _db_lock:
        conn.execute(
            "INSERT INTO votes (poll_id, nickname, selections, submitted_at) VALUES (?, ?, ?, ?)",
            (poll_id, nickname, json.dumps(selections), time.time())
        )
        conn.commit()
        conn.close()

    resp = make_response(jsonify({"ok": True}))
    if not poll["anonymous"] and nickname:
        resp.set_cookie(f"voted_{poll_id}", nickname, max_age=86400)
    return resp


@app.route("/api/polls/<poll_id>/close", methods=["POST"])
def api_close_poll(poll_id):
    """Toggle poll open/closed."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    with _db_lock:
        conn = get_db()
        poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
        if not poll:
            conn.close()
            return jsonify({"error": "Poll not found"}), 404
        new_closed = not poll["closed"]
        conn.execute("UPDATE polls SET closed=? WHERE id=?", (int(new_closed), poll_id))
        conn.commit()
        conn.close()
    return jsonify({"ok": True, "closed": new_closed})


@app.route("/api/polls/<poll_id>", methods=["DELETE"])
def api_delete_poll(poll_id):
    """Delete a poll."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    with _db_lock:
        conn = get_db()
        conn.execute("DELETE FROM votes WHERE poll_id=?", (poll_id,))
        conn.execute("DELETE FROM polls WHERE id=?", (poll_id,))
        conn.commit()
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/polls/<poll_id>/export.csv")
def api_export_poll_csv(poll_id):
    """Export poll results as CSV."""
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    if not poll:
        conn.close()
        return Response("not found", status=404)

    options = poll["options"].split("\x1f")
    vote_rows = conn.execute(
        "SELECT nickname, selections, submitted_at FROM votes WHERE poll_id=?", (poll_id,)
    ).fetchall()
    conn.close()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Poll", poll["question"]])
    writer.writerow(["Created", datetime.fromtimestamp(poll["created_at"]).strftime("%Y-%m-%d %H:%M:%S")])
    writer.writerow([])
    writer.writerow(["Option"] + options)
    writer.writerow(["Votes"])

    for i, opt in enumerate(options):
        count = sum(1 for v in vote_rows if i in json.loads(v["selections"]))
        writer.writerow([opt, count])

    writer.writerow([])
    writer.writerow(["Total Votes", len(vote_rows)])
    writer.writerow([])

    if not poll["anonymous"]:
        writer.writerow(["Nickname", "Selections", "Time"])
        for v in vote_rows:
            ts = datetime.fromtimestamp(v["submitted_at"]).strftime("%Y-%m-%d %H:%M:%S")
            writer.writerow([v["nickname"], ", ".join(options[int(s)] for s in json.loads(v["selections"])), ts])

    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=poll-{poll_id}.csv"})


@app.route("/api/polls/<poll_id>/qrcode.png")
def api_qrcode(poll_id):
    """Generate poll page QR code PNG."""
    conn = get_db()
    poll = conn.execute("SELECT * FROM polls WHERE id=?", (poll_id,)).fetchone()
    conn.close()
    if not poll:
        return Response("not found", status=404)

    vote_url = url_for("vote", poll_id=poll_id, _external=True)
    img = qrcode.make(vote_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")


# ---- Check-in APIs ----
@app.route("/api/checkins", methods=["POST"])
def api_create_checkin():
    """Create a check-in session."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip() or "Class Check-in"
    ci_id = _new_id()
    with _db_lock:
        conn = get_db()
        conn.execute(
            "INSERT INTO checkins (id, title, created_at, roster_imported) VALUES (?, ?, ?, 0)",
            (ci_id, title, time.time())
        )
        conn.commit()
        conn.close()
    return jsonify({"id": ci_id, "title": title}), 201


@app.route("/api/checkins/<ci_id>", methods=["GET"])
def api_get_checkin(ci_id):
    """Get check-in details."""
    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    if not ci:
        conn.close()
        return jsonify({"error": "Check-in not found"}), 404

    rows = conn.execute(
        "SELECT name, n_number, checked_at FROM checkin_attendees WHERE checkin_id=? ORDER BY checked_at",
        (ci_id,)
    ).fetchall()
    attendees = [{"name": r["name"], "n_number": r["n_number"], "at": r["checked_at"]} for r in rows]
    unique_count = len(set(a["n_number"] for a in attendees))

    # Roster info
    roster = []
    if ci["roster_imported"]:
        roster_rows = conn.execute(
            "SELECT name, n_number FROM checkin_roster WHERE checkin_id=? ORDER BY n_number", (ci_id,)
        ).fetchall()
        roster = [{"name": r["name"], "n_number": r["n_number"]} for r in roster_rows]

    # Absent detection
    absent = []
    if roster:
        checked_nums = set(a["n_number"] for a in attendees)
        absent = [r["name"] for r in roster if r["n_number"] not in checked_nums]

    conn.close()
    return jsonify({
        "id": ci_id, "title": ci["title"], "attendees": attendees,
        "count": unique_count, "closed": bool(ci["closed"]),
        "roster_imported": bool(ci["roster_imported"]),
        "roster": roster, "absent": absent
    })


@app.route("/api/checkins/<ci_id>/join", methods=["POST"])
def api_checkin_join(ci_id):
    """Student check-in."""
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    n_number = (data.get("n_number") or "").strip()

    if not name:
        return jsonify({"error": "Please enter your name"}), 400
    if not n_number:
        return jsonify({"error": "Please enter your N Number"}), 400

    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    if not ci:
        conn.close()
        return jsonify({"error": "Check-in not found"}), 404
    if ci["closed"]:
        conn.close()
        return jsonify({"error": "Check-in is closed"}), 400

    # Check if already checked in with this N Number
    existing = conn.execute(
        "SELECT id FROM checkin_attendees WHERE checkin_id=? AND n_number=?",
        (ci_id, n_number)
    ).fetchone()

    if existing:
        # Update name/time
        conn.execute(
            "UPDATE checkin_attendees SET name=?, checked_at=? WHERE id=?",
            (name, time.time(), existing["id"])
        )
    else:
        conn.execute(
            "INSERT INTO checkin_attendees (checkin_id, name, n_number, checked_at) VALUES (?, ?, ?, ?)",
            (ci_id, name, n_number, time.time())
        )

    conn.commit()
    # Count unique
    unique = conn.execute(
        "SELECT COUNT(DISTINCT n_number) as cnt FROM checkin_attendees WHERE checkin_id=?", (ci_id,)
    ).fetchone()["cnt"]
    conn.close()
    return jsonify({"ok": True, "count": unique})


@app.route("/api/checkins/<ci_id>/close", methods=["POST"])
def api_close_checkin(ci_id):
    """Toggle check-in open/closed."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    with _db_lock:
        conn = get_db()
        ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
        if not ci:
            conn.close()
            return jsonify({"error": "Check-in not found"}), 404
        new_closed = not ci["closed"]
        conn.execute("UPDATE checkins SET closed=? WHERE id=?", (int(new_closed), ci_id))
        conn.commit()
        conn.close()
    return jsonify({"ok": True, "closed": new_closed})


@app.route("/api/checkins/<ci_id>", methods=["DELETE"])
def api_delete_checkin(ci_id):
    """Delete a check-in session."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    with _db_lock:
        conn = get_db()
        conn.execute("DELETE FROM checkins WHERE id=?", (ci_id,))
        conn.execute("DELETE FROM checkin_attendees WHERE checkin_id=?", (ci_id,))
        conn.execute("DELETE FROM checkin_roster WHERE checkin_id=?", (ci_id,))
        conn.commit()
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/checkins/<ci_id>/export.csv")
def api_export_checkin_csv(ci_id):
    """Export check-in attendee list as CSV."""
    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    if not ci:
        conn.close()
        return Response("not found", status=404)

    rows = conn.execute(
        "SELECT name, n_number, checked_at FROM checkin_attendees WHERE checkin_id=? ORDER BY checked_at",
        (ci_id,)
    ).fetchall()
    conn.close()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Check-in", ci["title"]])
    writer.writerow(["Created", datetime.fromtimestamp(ci["created_at"]).strftime("%Y-%m-%d %H:%M:%S")])
    writer.writerow([])
    writer.writerow(["#", "Name", "N Number", "Check-in Time"])

    seen = set()
    for i, r in enumerate(rows, 1):
        if r["n_number"] not in seen:
            seen.add(r["n_number"])
            ts = datetime.fromtimestamp(r["checked_at"]).strftime("%Y-%m-%d %H:%M:%S")
            writer.writerow([len(seen), r["name"], r["n_number"], ts])

    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=checkin-{ci_id}.csv"})


@app.route("/api/checkins/<ci_id>/qrcode.png")
def api_checkin_qrcode(ci_id):
    """Generate check-in page QR code PNG."""
    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    conn.close()
    if not ci:
        return Response("not found", status=404)

    join_url = url_for("checkin_join", ci_id=ci_id, _external=True)
    img = qrcode.make(join_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")


@app.route("/api/checkins/<ci_id>/roster", methods=["POST"])
def api_import_roster(ci_id):
    """Import class roster from CSV."""
    auth_err = auth_required_error()
    if auth_err:
        return auth_err

    file = request.files.get("roster")
    if not file:
        return jsonify({"error": "No file uploaded"}), 400

    conn = get_db()
    ci = conn.execute("SELECT * FROM checkins WHERE id=?", (ci_id,)).fetchone()
    if not ci:
        conn.close()
        return jsonify({"error": "Check-in not found"}), 404

    text = file.read().decode("utf-8")
    reader = csv.reader(io.StringIO(text))
    rows_imported = 0
    for row in reader:
        if len(row) >= 2:
            name = row[0].strip()
            n_number = row[1].strip()
            if name and n_number:
                conn.execute(
                    "INSERT INTO checkin_roster (checkin_id, name, n_number) VALUES (?, ?, ?)",
                    (ci_id, name, n_number)
                )
                rows_imported += 1

    conn.execute("UPDATE checkins SET roster_imported=1 WHERE id=?", (ci_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "imported": rows_imported})


# ---- Auth APIs ----
@app.route("/api/auth/check", methods=["GET"])
def api_auth_check():
    """Check if authentication is required."""
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()
    return jsonify({"requires_auth": bool(row), "authenticated": session.get("authenticated", False)})


@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    """Login API."""
    data = request.get_json(silent=True) or {}
    password = data.get("password", "")
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='password'").fetchone()
    conn.close()
    if row and _verify_pw(row["value"], password):
        session["authenticated"] = True
        return jsonify({"ok": True})
    return jsonify({"error": "Incorrect password"}), 401


@app.route("/health")
def health():
    try:
        conn = get_db()
        poll_count = conn.execute("SELECT COUNT(*) as cnt FROM polls").fetchone()["cnt"]
        ci_count = conn.execute("SELECT COUNT(*) as cnt FROM checkins").fetchone()["cnt"]
        conn.close()
        return jsonify({"ok": True, "polls": poll_count, "checkins": ci_count})
    except Exception:
        return jsonify({"ok": True, "polls": 0, "checkins": 0})


def _port_in_use(port, host="127.0.0.1"):
    """Check if a port is already in use."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Classroom Instant Poll & Check-in Tool v2")
    parser.add_argument("--host", default="0.0.0.0",
                        help="Host address to listen on, default 0.0.0.0 (accessible on LAN)")
    parser.add_argument("--port", type=int,
                        default=int(__import__("os").environ.get("PORT", 8080)),
                        help="Port (defaults to PORT env variable, else 8080)")
    parser.add_argument("--debug", action="store_true", help="Enable debug mode")
    args = parser.parse_args()

    if _port_in_use(args.port):
        print(f"\n  Port {args.port} is already in use (macOS often reserves 5000 for AirPlay).")
        print(f"     Try a different port, e.g.: python3 app.py --port 8080\n")
        raise SystemExit(1)

    print(f"\n  Classroom Poll Tool v2 started -> http://localhost:{args.port}\n")
    print(f"  Students on same Wi-Fi can access -> http://<your-IP>:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=args.debug)
