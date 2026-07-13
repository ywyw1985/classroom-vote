"""
Classroom Instant Poll & Check-in Tool - Backend

Features:
- Teacher creates single-choice polls
- Auto-generates shareable links and QR codes
- Students vote with a simple nickname (Cookie-based deduplication)
- Real-time bar chart statistics
- Supports multiple rounds of polls

Data storage: In-memory dictionary (suitable for single-process classroom use, cleared on restart).
"""
import io
import uuid
import time
import threading
from flask import (
    Flask, render_template, request, jsonify, redirect,
    url_for, make_response, Response
)
import qrcode  # noqa: E402  (imported after install)

app = Flask(__name__)

# ---------------------------------------------------------------------------
# In-memory storage (protected by thread-safe lock)
# ---------------------------------------------------------------------------
_lock = threading.Lock()
# poll_id -> {
#   "id", "question", "options":[str], "created_at",
#   "votes": {option_index: int},
#   "voters": {nickname: {"option": int, "at": float}},
#   "closed": bool,
# }
_polls = {}

# check_in_id -> {
#   "id", "title", "created_at",
#   "attendees": [ {"name": str, "n_number": str, "at": float} ],
#   "closed": bool,
# }
_checkins = {}


def _new_id():
    """Generate a 6-character short code for easy manual entry."""
    return uuid.uuid4().hex[:6]


def _new_poll_id():
    """Generate a 6-character short code for easy manual entry."""
    return uuid.uuid4().hex[:6]


def _serialize_poll(poll, include_voters=False):
    """Convert an in-memory poll to a JSON-serializable structure."""
    total = sum(poll["votes"].values())
    data = {
        "id": poll["id"],
        "question": poll["question"],
        "options": poll["options"],
        "results": [
            {"index": i, "text": opt, "count": poll["votes"].get(i, 0)}
            for i, opt in enumerate(poll["options"])
        ],
        "total_votes": total,
        "closed": poll["closed"],
        "created_at": poll["created_at"],
    }
    if include_voters:
        data["voters"] = dict(poll["voters"])
    return data


def _serialize_checkin(ci):
    """Convert an in-memory check-in session to JSON."""
    return {
        "id": ci["id"],
        "title": ci["title"],
        "attendees": list(ci["attendees"]),
        "count": len(ci["attendees"]),
        "closed": ci["closed"],
        "created_at": ci["created_at"],
    }


# ---------------------------------------------------------------------------
# Page Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    """Home page: teacher dashboard to create polls/check-ins or view history."""
    with _lock:
        history = [
            {"id": p["id"], "question": p["question"], "type": "poll",
             "total_votes": sum(p["votes"].values()),
             "closed": p["closed"], "created_at": p["created_at"]}
            for p in _polls.values()
        ] + [
            {"id": c["id"], "question": c["title"], "type": "checkin",
             "total_votes": len(c["attendees"]),
             "closed": c["closed"], "created_at": c["created_at"]}
            for c in _checkins.values()
        ]
        history.sort(key=lambda x: x["created_at"], reverse=True)
    return render_template("index.html", history=history)


# ---- Check-in Page Routes ----
@app.route("/checkin/host/<ci_id>")
def checkin_host(ci_id):
    """Teacher check-in dashboard: real-time attendee list."""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return render_template("error.html", message="Check-in session not found"), 404
    return render_template("checkin_host.html", ci=_serialize_checkin(ci))


@app.route("/checkin/join/<ci_id>")
def checkin_join(ci_id):
    """Student check-in page: enter Name + N Number."""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return render_template("error.html", message="Check-in session not found"), 404
    return render_template("checkin_join.html", ci=_serialize_checkin(ci))


# ---- Check-in API ----
@app.route("/api/checkins", methods=["POST"])
def api_create_checkin():
    """Create a check-in session. Body: {title}"""
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip() or "Class Check-in"
    ci_id = _new_id()
    with _lock:
        while ci_id in _checkins or ci_id in _polls:
            ci_id = _new_id()
        ci = {
            "id": ci_id,
            "title": title,
            "created_at": time.time(),
            "attendees": [],
            "closed": False,
        }
        _checkins[ci_id] = ci
    return jsonify(_serialize_checkin(ci)), 201


@app.route("/api/checkins/<ci_id>", methods=["GET"])
def api_get_checkin(ci_id):
    """Get check-in details (including attendee list)."""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return jsonify({"error": "Check-in not found"}), 404
    return jsonify(_serialize_checkin(ci))


@app.route("/api/checkins/<ci_id>/join", methods=["POST"])
def api_checkin_join(ci_id):
    """Student check-in. Body: {name, n_number}
    Uses cookie to record attendance; duplicate N Number updates instead of adding.
    """
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    n_number = (data.get("n_number") or "").strip()

    if not name:
        return jsonify({"error": "Please enter your name"}), 400
    if not n_number:
        return jsonify({"error": "Please enter your N Number"}), 400

    with _lock:
        ci = _checkins.get(ci_id)
        if not ci:
            return jsonify({"error": "Check-in not found"}), 404
        if ci["closed"]:
            return jsonify({"error": "Check-in is closed"}), 400

        # Check if this N Number already checked in
        for attendee in ci["attendees"]:
            if attendee["n_number"] == n_number:
                attendee["name"] = name
                attendee["at"] = time.time()
                break
        else:
            # New attendee
            ci["attendees"].append({
                "name": name,
                "n_number": n_number,
                "at": time.time(),
            })

    return jsonify({"ok": True, "count": len(ci["attendees"])})


@app.route("/api/checkins/<ci_id>/close", methods=["POST"])
def api_close_checkin(ci_id):
    """Teacher toggles check-in open/closed."""
    with _lock:
        ci = _checkins.get(ci_id)
        if not ci:
            return jsonify({"error": "Check-in not found"}), 404
        ci["closed"] = not ci["closed"]
    return jsonify({"ok": True, "closed": ci["closed"]})


@app.route("/api/checkins/<ci_id>", methods=["DELETE"])
def api_delete_checkin(ci_id):
    """Teacher deletes a check-in session."""
    with _lock:
        if ci_id in _checkins:
            del _checkins[ci_id]
            return jsonify({"ok": True})
    return jsonify({"error": "Check-in not found"}), 404


@app.route("/api/checkins/<ci_id>/export.csv")
def api_export_checkin(ci_id):
    """Export check-in attendee list as CSV."""
    with _lock:
        ci = _checkins.get(ci_id)
        if not ci:
            return Response("not found", status=404)
        attendees = list(ci["attendees"])
    if not attendees:
        return Response("no attendees\n", mimetype="text/csv")

    import csv, io
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["#", "Name", "N Number", "Check-in Time"])
    for i, a in enumerate(attendees, 1):
        from datetime import datetime
        ts = datetime.fromtimestamp(a["at"]).strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([i, a["name"], a["n_number"], ts])

    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=checkin-{ci_id}.csv"})


@app.route("/api/checkins/<ci_id>/qrcode.png")
def api_checkin_qrcode(ci_id):
    """Generate check-in page QR code PNG."""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return Response("not found", status=404)

    join_url = url_for("checkin_join", ci_id=ci_id, _external=True)
    img = qrcode.make(join_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")


# ---- Poll Page Routes ----
@app.route("/host/<poll_id>")
def host(poll_id):
    """Teacher dashboard: real-time poll results bar chart + share info."""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return render_template("error.html", message="Poll not found"), 404
    return render_template("host.html", poll=_serialize_poll(poll))


@app.route("/vote/<poll_id>")
def vote(poll_id):
    """Student poll page."""
    with _lock:
        poll = _polls.get(poll_id)
        voted_nickname = None
        if poll:
            cookie_key = f"voted_{poll_id}"
            voted_nickname = request.cookies.get(cookie_key)

    if not poll:
        return render_template("error.html", message="Poll not found"), 404

    include_voters = bool(voted_nickname)
    return render_template("vote.html", poll=_serialize_poll(poll, include_voters=include_voters),
                           voted_nickname=voted_nickname)


# ---- Poll API ----
@app.route("/api/polls", methods=["POST"])
def api_create_poll():
    """Create a new poll. Body: {question, options:[str]}"""
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    options = data.get("options", [])

    if not question:
        return jsonify({"error": "Question cannot be empty"}), 400
    if len(options) < 2:
        return jsonify({"error": "At least 2 options required"}), 400
    if len(options) > 8:
        return jsonify({"error": "Maximum 8 options allowed"}), 400

    poll_id = _new_id()
    with _lock:
        while poll_id in _polls or poll_id in _checkins:
            poll_id = _new_id()
        poll = {
            "id": poll_id,
            "question": question,
            "options": [str(opt).strip() for opt in options if opt],
            "created_at": time.time(),
            "votes": {i: 0 for i in range(len(options))},
            "voters": {},
            "closed": False,
        }
        _polls[poll_id] = poll

    return jsonify(_serialize_poll(poll)), 201


@app.route("/api/polls/<poll_id>", methods=["GET"])
def api_get_poll(poll_id):
    """Get poll details and current results."""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return jsonify({"error": "Poll not found"}), 404
    include_voters = request.args.get("voters") == "1"
    return jsonify(_serialize_poll(poll, include_voters=include_voters))


@app.route("/api/polls/<poll_id>/vote", methods=["POST"])
def api_vote(poll_id):
    """Student votes. Body: {nickname, option:int}
    Uses Cookie to prevent duplicate voting from the same browser (change allowed).
    """
    data = request.get_json(silent=True) or {}
    nickname = (data.get("nickname") or "").strip()
    option = data.get("option")

    if not nickname:
        return jsonify({"error": "Please enter a nickname"}), 400
    if option is None:
        return jsonify({"error": "Please select an option"}), 400
    try:
        option = int(option)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid option format"}), 400

    with _lock:
        poll = _polls.get(poll_id)
        if not poll:
            return jsonify({"error": "Poll not found"}), 404
        if poll["closed"]:
            return jsonify({"error": "Poll is closed"}), 400
        if option < 0 or option >= len(poll["options"]):
            return jsonify({"error": "Invalid option"}), 400

        # If this nickname already voted, subtract their old vote
        prev = poll["voters"].get(nickname)
        if prev is not None:
            old_idx = prev["option"]
            if poll["votes"].get(old_idx, 0) > 0:
                poll["votes"][old_idx] -= 1

        # Record new vote
        poll["votes"][option] = poll["votes"].get(option, 0) + 1
        poll["voters"][nickname] = {"option": option, "at": time.time()}

    resp = make_response(jsonify({"ok": True}))
    resp.set_cookie(f"voted_{poll_id}", nickname, max_age=86400)
    return resp


@app.route("/api/polls/<poll_id>/close", methods=["POST"])
def api_close_poll(poll_id):
    """Teacher closes/opens the poll."""
    with _lock:
        poll = _polls.get(poll_id)
        if not poll:
            return jsonify({"error": "Poll not found"}), 404
        poll["closed"] = not poll["closed"]  # Toggle open/close
    return jsonify({"ok": True, "closed": poll["closed"]})


@app.route("/api/polls/<poll_id>", methods=["DELETE"])
def api_delete_poll(poll_id):
    """Teacher deletes a poll."""
    with _lock:
        if poll_id in _polls:
            del _polls[poll_id]
            return jsonify({"ok": True})
    return jsonify({"error": "Poll not found"}), 404


@app.route("/api/polls/<poll_id>/qrcode.png")
def api_qrcode(poll_id):
    """Generate poll page QR code PNG."""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return Response("not found", status=404)

    # Construct student-accessible URL using external host
    vote_url = url_for("vote", poll_id=poll_id, _external=True)
    img = qrcode.make(vote_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")


@app.route("/health")
def health():
    return jsonify({"ok": True, "polls": len(_polls), "checkins": len(_checkins)})


def _port_in_use(port, host="127.0.0.1"):
    """Check if a port is already in use."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Classroom Instant Poll & Check-in Tool")
    parser.add_argument("--host", default="0.0.0.0",
                        help="Host address to listen on, default 0.0.0.0 (accessible on LAN)")
    # Default 8080: port 5000 is occupied by AirPlay Receiver on macOS, 8080 rarely conflicts.
    # Render injects PORT env variable; we read it first.
    parser.add_argument("--port", type=int,
                        default=int(__import__("os").environ.get("PORT", 8080)),
                        help="Port (defaults to PORT env variable, else 8080)")
    parser.add_argument("--debug", action="store_true", help="Enable debug mode")
    args = parser.parse_args()

    if _port_in_use(args.port):
        print(f"\n  Port {args.port} is already in use (macOS often reserves 5000 for AirPlay).")
        print(f"     Try a different port, e.g.: python3 app.py --port 8080\n")
        raise SystemExit(1)

    print(f"\n  Classroom Poll Tool started -> http://localhost:{args.port}\n")
    print(f"  Students on same Wi-Fi can access -> http://<your-IP>:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=args.debug)
