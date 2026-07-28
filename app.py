import os
import re
import sqlite3
import logging
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = app.logger

BOT_TOKEN = os.environ.get("ZALO_BOT_TOKEN", "")
ADMIN_USER_IDS = set(
    x.strip() for x in os.environ.get("ADMIN_USER_IDS", "").split(",") if x.strip()
)
WEBHOOK_SECRET = os.environ.get("ZALO_WEBHOOK_SECRET", "")

ZALO_API_BASE = os.environ.get("ZALO_API_BASE", "https://bot-api.zaloplatforms.com")
DB_PATH = os.environ.get("DB_PATH", "jobs.db")

try:
    import requests
except ImportError:
    requests = None


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rounds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT NOT NULL DEFAULT 'open'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            round_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            user_name TEXT NOT NULL,
            total INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (round_id, user_id)
        )
        """
    )
    conn.commit()
    conn.close()


def get_current_round(conn):
    return conn.execute("SELECT * FROM rounds ORDER BY id DESC LIMIT 1").fetchone()


def start_new_round(conn):
    conn.execute("DELETE FROM jobs")
    conn.execute("DELETE FROM rounds")
    conn.execute("INSERT INTO rounds (status) VALUES ('open')")
    conn.commit()


def close_round(conn, round_id):
    conn.execute("UPDATE rounds SET status='closed' WHERE id=?", (round_id,))
    conn.commit()


def reset_current(conn):
    conn.execute("DELETE FROM jobs")
    conn.execute("DELETE FROM rounds")
    conn.commit()


def add_job(conn, round_id, user_id, user_name, amount):
    conn.execute(
        """
        INSERT INTO jobs (round_id, user_id, user_name, total)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(round_id, user_id) DO UPDATE SET
            total = total + excluded.total,
            user_name = excluded.user_name
        """,
        (round_id, user_id, user_name, amount),
    )
    conn.commit()
    row = conn.execute(
        "SELECT total FROM jobs WHERE round_id=? AND user_id=?",
        (round_id, user_id),
    ).fetchone()
    return row["total"]


def list_jobs(conn, round_id):
    return conn.execute(
        "SELECT user_name, total FROM jobs WHERE round_id=? ORDER BY total DESC",
        (round_id,),
    ).fetchall()


def send_message(chat_id, text):
    if not BOT_TOKEN:
        log.warning("Chưa cấu hình ZALO_BOT_TOKEN, không thể gửi tin nhắn.")
        return
    if requests is None:
        log.warning("Thiếu thư viện requests.")
        return
    url = f"{ZALO_API_BASE}/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code >= 300:
            log.error("Gửi tin nhắn thất bại (%s): %s", resp.status_code, resp.text)
    except Exception as e:
        log.error("Lỗi khi gọi Zalo API: %s", e)


def extract_message(payload):
    """
    Cấu trúc JSON CHƯA xác nhận 100% từ tài liệu chính thức. Hàm này thử nhiều
    dạng cấu trúc phổ biến. Luôn kèm log RAW WEBHOOK PAYLOAD để đối chiếu.
    """
    msg = payload.get("message") or payload.get("result", {}).get("message") if isinstance(payload.get("result"), dict) else payload.get("message")
    if msg is None:
        msg = payload

    chat = msg.get("chat") or {}
    chat_id = chat.get("id") or msg.get("chat_id")
    chat_type = (chat.get("chat_type") or chat.get("type") or "").upper()

    sender = msg.get("from") or msg.get("sender") or msg.get("from_user") or {}
    user_id = sender.get("id") or msg.get("user_id") or msg.get("from_id")
    user_name = (
        sender.get("display_name")
        or sender.get("name")
        or sender.get("account_name")
        or msg.get("user_name")
        or "Người dùng"
    )

    text = msg.get("text")
    message_id = msg.get("message_id")

    return {
        "chat_id": chat_id,
        "chat_type": chat_type,
        "user_id": str(user_id) if user_id is not None else None,
        "user_name": user_name,
        "text": text,
        "message_id": message_id,
    }


def strip_mention(text):
    """Cắt bỏ (các) '@TênBot ' ở đầu tin nhắn trước khi xử lý lệnh."""
    if not text:
        return text
    return re.sub(r"^(@\S+\s*)+", "", text.strip()).strip()


@app.route("/webhook", methods=["POST"])
def webhook():
    if WEBHOOK_SECRET:
        received = request.headers.get("X-Bot-Api-Secret-Token", "")
        if received != WEBHOOK_SECRET:
            log.warning("Webhook secret không khớp.")
            return jsonify({"ok": False}), 401

    payload = request.get_json(force=True, silent=True) or {}
    log.info("RAW WEBHOOK PAYLOAD: %s", payload)

    info = extract_message(payload)
    raw_text = (info["text"] or "").strip()
    text = strip_mention(raw_text)
    chat_id = info["chat_id"]
    user_id = info["user_id"]
    user_name = info["user_name"]

    if not chat_id or not text:
        return jsonify({"ok": True})

    is_admin = user_id in ADMIN_USER_IDS

    conn = get_db()
    try:
        handle_command(conn, chat_id, user_id, user_name, text, is_admin)
    finally:
        conn.close()

    return jsonify({"ok": True})


def handle_command(conn, chat_id, user_id, user_name, text, is_admin):
    upper = text.upper()

    if upper == "START":
        if not is_admin:
            send_message(chat_id, "⚠️ Chỉ quản trị viên mới được dùng lệnh START.")
            return
        start_new_round(conn)
        send_message(chat_id, "🚀 ĐÃ BẮT ĐẦU ĐỢT ĐẾM MỚI!")
        return

    if upper == "DONE":
        if not is_admin:
            send_message(chat_id, "⚠️ Chỉ quản trị viên mới được dùng lệnh DONE.")
            return
        current = get_current_round(conn)
        if not current or current["status"] == "closed":
            send_message(chat_id, "⚠️ Chưa có đợt đếm nào đang mở.")
            return
        close_round(conn, current["id"])
        rows = list_jobs(conn, current["id"])
        send_message(chat_id, format_list("🏁 ĐÃ KẾT THÚC ĐỢT ĐẾM", rows))
        return

    if upper == "RESET":
        if not is_admin:
            send_message(chat_id, "⚠️ Chỉ quản trị viên mới được dùng lệnh RESET.")
            return
        reset_current(conn)
        send_message(chat_id, "🗑️ ĐÃ XÓA DỮ LIỆU ĐỢT HIỆN TẠI.")
        return

    if upper == "LIST":
        current = get_current_round(conn)
        if not current:
            send_message(chat_id, "📋 Chưa có dữ liệu. Gửi START để bắt đầu.")
            return
        rows = list_jobs(conn, current["id"])
        send_message(chat_id, format_list("📋 DANH SÁCH HIỆN TẠI", rows))
        return

    m = re.match(r"^\+(\d+)$", text)
    if m:
        amount = int(m.group(1))
        if amount <= 0:
            return
        current = get_current_round(conn)
        if not current or current["status"] == "closed":
            send_message(
                chat_id,
                "⚠️ Đợt đếm đã kết thúc. Vui lòng chờ START để bắt đầu đợt mới.",
            )
            return
        new_total = add_job(conn, current["id"], user_id, user_name, amount)
        send_message(
            chat_id,
            f"✅ {user_name} +{amount} job\n📊 Tổng hiện tại: {new_total} job",
        )
        return

    # Các tin nhắn khác: bot im lặng, không phản hồi.


def format_list(title, rows):
    if not rows:
        return "\n".join([title, "", "(chưa có dữ liệu)"])
    lines = [title, ""]
    total = 0
    for r in rows:
        lines.append(f"👤 {r['user_name']}: {r['total']} job")
        total += r["total"]
    lines.append("")
    lines.append(f"📊 TỔNG: {total} JOB")
    return "\n".join(lines)


@app.route("/", methods=["GET"])
def health():
    return "Zalo Job Bot is running."


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
