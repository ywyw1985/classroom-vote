"""
课堂即时投票工具 - 后端

功能：
- 老师创建单选题投票
- 自动生成可访问链接和二维码
- 学生通过简单昵称投票（Cookie 防重复）
- 实时统计并返回柱状图数据
- 支持多轮投票

数据存储：内存字典（适合单进程课堂教学场景，重启即清空）。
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
# 内存存储（线程安全锁保护）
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
    """生成 6 位短码，便于学生手动输入。"""
    return uuid.uuid4().hex[:6]


def _new_poll_id():
    """生成 6 位短码，便于学生手动输入。"""
    return uuid.uuid4().hex[:6]


def _serialize_poll(poll, include_voters=False):
    """把内存中的 poll 转成 JSON 可返回的结构。"""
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
    """把内存中的 check-in session 转成 JSON。"""
    return {
        "id": ci["id"],
        "title": ci["title"],
        "attendees": list(ci["attendees"]),
        "count": len(ci["attendees"]),
        "closed": ci["closed"],
        "created_at": ci["created_at"],
    }


# ---------------------------------------------------------------------------
# 页面路由
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    """首页：老师入口，可创建投票/签到或查看历史。"""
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


# ---- 签到页面路由 ----
@app.route("/checkin/host/<ci_id>")
def checkin_host(ci_id):
    """老师签到大屏页：实时显示已签到名单。"""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return render_template("error.html", message="Check-in session not found"), 404
    return render_template("checkin_host.html", ci=_serialize_checkin(ci))


@app.route("/checkin/join/<ci_id>")
def checkin_join(ci_id):
    """学生签到页（英文）：填 Name + N Number。"""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return render_template("error.html", message="Check-in session not found"), 404
    return render_template("checkin_join.html", ci=_serialize_checkin(ci))


# ---- 签到 API ----
@app.route("/api/checkins", methods=["POST"])
def api_create_checkin():
    """创建签到 session。body: {title}"""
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
    """获取签到详情（含名单）。"""
    with _lock:
        ci = _checkins.get(ci_id)
    if not ci:
        return jsonify({"error": "Check-in not found"}), 404
    return jsonify(_serialize_checkin(ci))


@app.route("/api/checkins/<ci_id>/join", methods=["POST"])
def api_checkin_join(ci_id):
    """学生签到。body: {name, n_number}
    用 Cookie 记录已签到；同一 N Number 不重复添加。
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
        # 同一 N Number 已签到：更新姓名/时间，不新增
        for a in ci["attendees"]:
            if a["n_number"].lower() == n_number.lower():
                a["name"] = name
                a["at"] = time.time()
                break
        else:
            ci["attendees"].append(
                {"name": name, "n_number": n_number, "at": time.time()}
            )

    resp = make_response(jsonify({"ok": True}))
    resp.set_cookie(f"checkedin_{ci_id}", f"{name}|{n_number}", max_age=86400)
    return resp


@app.route("/api/checkins/<ci_id>/close", methods=["POST"])
def api_close_checkin(ci_id):
    """老师关闭/重新开放签到。"""
    with _lock:
        ci = _checkins.get(ci_id)
        if not ci:
            return jsonify({"error": "Check-in not found"}), 404
        ci["closed"] = not ci["closed"]
        closed = ci["closed"]
    return jsonify({"ok": True, "closed": closed})


@app.route("/api/checkins/<ci_id>", methods=["DELETE"])
def api_delete_checkin(ci_id):
    """老师删除签到。"""
    with _lock:
        if ci_id in _checkins:
            del _checkins[ci_id]
            return jsonify({"ok": True})
    return jsonify({"error": "Check-in not found"}), 404


@app.route("/api/checkins/<ci_id>/export.csv")
def api_export_checkin(ci_id):
    """导出签到名单为 CSV。"""
    import csv
    with _lock:
        ci = _checkins.get(ci_id)
        if not ci:
            return Response("not found", status=404)
        attendees = list(ci["attendees"])
        title = ci["title"]
        ci_id_val = ci["id"]

    buf = io.StringIO()
    buf.write("\ufeff")  # BOM 让 Excel 正确识别 UTF-8
    writer = csv.writer(buf)
    writer.writerow(["#", "Name", "N Number", "Time"])
    import datetime
    for i, a in enumerate(attendees, 1):
        ts = datetime.datetime.fromtimestamp(a["at"]).strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([i, a["name"], a["n_number"], ts])
    safe_title = "".join(c for c in title if c.isalnum() or c in "-_ ")[:30]
    headers = {
        "Content-Disposition":
            f'attachment; filename="checkin_{ci_id_val}_{safe_title}.csv"'
    }
    return Response(buf.getvalue(), mimetype="text/csv", headers=headers)


@app.route("/api/checkins/<ci_id>/qrcode.png")
def api_checkin_qrcode(ci_id):
    """生成签到页二维码 PNG。"""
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


# ---- 投票页面路由 ----
@app.route("/host/<poll_id>")


@app.route("/host/<poll_id>")
def host(poll_id):
    """老师大屏展示页：实时显示结果柱状图 + 分享信息。"""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return render_template("error.html", message="投票不存在"), 404
    return render_template("host.html", poll=_serialize_poll(poll))


@app.route("/vote/<poll_id>")
def vote(poll_id):
    """学生投票页。"""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return render_template("error.html", message="投票不存在"), 404
    voted_nickname = request.cookies.get(f"voted_{poll_id}", "")
    return render_template(
        "vote.html",
        poll=_serialize_poll(poll),
        voted_nickname=voted_nickname,
    )


# ---------------------------------------------------------------------------
# API 路由
# ---------------------------------------------------------------------------
@app.route("/api/polls", methods=["POST"])
def api_create_poll():
    """创建新投票。body: {question, options:[str]}"""
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    options = data.get("options") or []
    options = [o.strip() for o in options if isinstance(o, str) and o.strip()]

    if not question:
        return jsonify({"error": "题目不能为空"}), 400
    if len(options) < 2:
        return jsonify({"error": "至少需要 2 个选项"}), 400
    if len(options) > 8:
        return jsonify({"error": "选项不能超过 8 个"}), 400

    poll_id = _new_id()
    # 极小概率冲突，重试
    with _lock:
        while poll_id in _polls:
            poll_id = _new_id()
        poll = {
            "id": poll_id,
            "question": question,
            "options": options,
            "created_at": time.time(),
            "votes": {i: 0 for i in range(len(options))},
            "voters": {},
            "closed": False,
        }
        _polls[poll_id] = poll

    return jsonify(_serialize_poll(poll)), 201


@app.route("/api/polls/<poll_id>", methods=["GET"])
def api_get_poll(poll_id):
    """获取投票详情与当前结果。"""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return jsonify({"error": "投票不存在"}), 404
    include_voters = request.args.get("voters") == "1"
    return jsonify(_serialize_poll(poll, include_voters=include_voters))


@app.route("/api/polls/<poll_id>/vote", methods=["POST"])
def api_vote(poll_id):
    """学生投票。body: {nickname, option:int}
    用 Cookie 防止同一浏览器重复投票（也允许改票）。
    """
    data = request.get_json(silent=True) or {}
    nickname = (data.get("nickname") or "").strip()
    option = data.get("option")

    if not nickname:
        return jsonify({"error": "请输入昵称"}), 400
    if option is None:
        return jsonify({"error": "请选择一个选项"}), 400
    try:
        option = int(option)
    except (TypeError, ValueError):
        return jsonify({"error": "选项格式错误"}), 400

    with _lock:
        poll = _polls.get(poll_id)
        if not poll:
            return jsonify({"error": "投票不存在"}), 404
        if poll["closed"]:
            return jsonify({"error": "投票已结束"}), 400
        if option < 0 or option >= len(poll["options"]):
            return jsonify({"error": "选项无效"}), 400

        # 若该昵称此前投过票，先撤销其旧票
        prev = poll["voters"].get(nickname)
        if prev is not None:
            old_idx = prev["option"]
            if poll["votes"].get(old_idx, 0) > 0:
                poll["votes"][old_idx] -= 1

        # 记录新票
        poll["votes"][option] = poll["votes"].get(option, 0) + 1
        poll["voters"][nickname] = {"option": option, "at": time.time()}

    resp = make_response(jsonify({"ok": True}))
    resp.set_cookie(f"voted_{poll_id}", nickname, max_age=86400)
    return resp


@app.route("/api/polls/<poll_id>/close", methods=["POST"])
def api_close_poll(poll_id):
    """老师关闭投票。"""
    with _lock:
        poll = _polls.get(poll_id)
        if not poll:
            return jsonify({"error": "投票不存在"}), 404
        poll["closed"] = not poll["closed"]  # 切换开/关
    return jsonify({"ok": True, "closed": poll["closed"]})


@app.route("/api/polls/<poll_id>", methods=["DELETE"])
def api_delete_poll(poll_id):
    """老师删除投票。"""
    with _lock:
        if poll_id in _polls:
            del _polls[poll_id]
            return jsonify({"ok": True})
    return jsonify({"error": "投票不存在"}), 404


@app.route("/api/polls/<poll_id>/qrcode.png")
def api_qrcode(poll_id):
    """生成投票页二维码 PNG。"""
    with _lock:
        poll = _polls.get(poll_id)
    if not poll:
        return Response("not found", status=404)

    # 用请求的外部 host 构造学生可访问的 URL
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
    """检测端口是否已被占用。"""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="课堂即时投票工具")
    parser.add_argument("--host", default="0.0.0.0",
                        help="监听地址，默认 0.0.0.0（局域网可访问）")
    # 默认 8080：macOS 上 5000 被 AirPlay Receiver 占用，8080 几乎无冲突。
    # Render 通过 PORT 环境变量指定端口，优先读取。
    parser.add_argument("--port", type=int,
                        default=int(__import__("os").environ.get("PORT", 8080)),
                        help="端口（默认读 PORT 环境变量，否则 8080）")
    parser.add_argument("--debug", action="store_true", help="调试模式")
    args = parser.parse_args()

    if _port_in_use(args.port):
        print(f"\n  ❌ 端口 {args.port} 已被占用（macOS 上 5000 常被 AirPlay 占用）。")
        print(f"     请改用其他端口，例如：python3 app.py --port 8080\n")
        raise SystemExit(1)

    print(f"\n  课堂投票工具已启动 -> http://localhost:{args.port}\n")
    print(f"  学生同 Wi-Fi 访问 -> http://<本机IP>:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=args.debug)
