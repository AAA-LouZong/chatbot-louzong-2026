import os
import sqlite3
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")

DB_PATH = os.path.join(os.path.dirname(__file__), "chatbot.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        bot_name TEXT UNIQUE NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('user', 'bot')),
        content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    );
    """)
    conn.commit()
    conn.close()


def get_reply(user_message: str) -> str:
    msg = user_message.strip().lower()
    if not msg:
        return "请输入内容。"
    if any(k in msg for k in ["你好", "hello", "hi", "嗨"]):
        return "你好呀！今天想聊点什么？"
    if "时间" in msg:
        from datetime import datetime
        return f"现在是 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    if "帮助" in msg or "help" in msg:
        return "你可以试试说：你好、现在几点、帮助。"
    return f"你说的是：「{user_message}」。我先记下来啦～"


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("chat_page"))
    return render_template("index.html")


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    bot_name = (data.get("bot_name") or "").strip()

    if not username or not password or not bot_name:
        return jsonify({"ok": False, "error": "账号名、密码、机器人名字都不能为空。"}), 400
    if len(username) > 30 or len(bot_name) > 30:
        return jsonify({"ok": False, "error": "账号名和机器人名字不能超过 30 个字符。"}), 400

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, bot_name) VALUES (?, ?, ?)",
            (username, generate_password_hash(password), bot_name),
        )
        user_id = cur.lastrowid

        welcome = "很高兴认识你，我是你的专属聊天搭子~"
        conn.execute(
            "INSERT INTO messages (user_id, role, content) VALUES (?, 'bot', ?)",
            (user_id, welcome),
        )
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.close()
        err = str(e)
        if "users.username" in err:
            return jsonify({"ok": False, "error": "该账号名已被注册，请换一个。"}), 400
        if "users.bot_name" in err:
            return jsonify({"ok": False, "error": "该机器人名字已被使用，请换一个。"}), 400
        return jsonify({"ok": False, "error": "注册失败，请重试。"}), 400

    conn.close()
    session["user_id"] = user_id
    session["username"] = username
    session["bot_name"] = bot_name
    return jsonify({"ok": True, "redirect": "/chat"})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"ok": False, "error": "请输入账号名和密码。"}), 400

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        conn.close()
        return jsonify({"ok": False, "error": "账号名或密码错误。"}), 401

    conn.close()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["bot_name"] = user["bot_name"]

    return jsonify({"ok": True, "redirect": "/chat"})


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/chat")
def chat_page():
    if "user_id" not in session:
        return redirect(url_for("index"))
    return render_template("chat.html", bot_name=session.get("bot_name", "机器人"))


@app.route("/api/history")
def history():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    conn = get_db()
    rows = conn.execute(
        "SELECT role, content, created_at FROM messages WHERE user_id = ? ORDER BY id ASC",
        (session["user_id"],),
    ).fetchall()
    conn.close()

    return jsonify({
        "ok": True,
        "bot_name": session.get("bot_name"),
        "username": session.get("username"),
        "messages": [dict(r) for r in rows],
    })


@app.route("/api/send", methods=["POST"])
def send():
    if "user_id" not in session:
        return jsonify({"ok": False, "error": "未登录"}), 401

    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()
    if not user_message:
        return jsonify({"ok": False, "error": "消息不能为空。"}), 400

    user_id = session["user_id"]
    conn = get_db()

    conn.execute(
        "INSERT INTO messages (user_id, role, content) VALUES (?, 'user', ?)",
        (user_id, user_message),
    )
    reply = get_reply(user_message)
    conn.execute(
        "INSERT INTO messages (user_id, role, content) VALUES (?, 'bot', ?)",
        (user_id, reply),
    )
    conn.commit()
    conn.close()

    return jsonify({"ok": True, "reply": reply})


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
