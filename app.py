import os
import re
import sqlite3
import logging
from flask import Flask, request, jsonify

# ============================================================
# CẤU HÌNH
# ============================================================
app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
log = app.logger

BOT_TOKEN = os.environ.get("ZALO_BOT_TOKEN", "")
ADMIN_USER_IDS = set(
    x.strip() for x in os.environ.get("ADMIN_USER_IDS", "").split(",") if x.strip()
)
WEBHOOK_SECRET = os.environ.get("ZALO_WEBHOOK_SECRET", "")  # optional nhưng khuyên dùng

# Base URL của Zalo Bot API. Các SDK cộng đồng hiện dùng bot-api.zaloplatforms.com,
# một số tài liệu cũ dùng bot-api.zapps.me. Nếu gửi tin không thành công, hãy đổi
# biến môi trường ZALO_API_BASE sang giá trị còn lại để thử.
ZALO_API_BASE = os.environ.get("ZALO_API_BASE", "https://bot-api.zaloplatforms.com")

DB_PATH = os.environ.get("DB_PATH", "jobs.db")

try:
    import requests
except ImportError:
    requests = None


# ============================================================
# DATABASE (SQLite)
# ============================================================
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
            status TEXT NOT NULL DEFAULT 'open'  -- 'open' hoặc 'closed'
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
    row = conn.execute(
        "SELECT * FROM rounds ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return row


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
    rows = conn.execute(
        "SELECT user_name, total FROM jobs WHERE round_id=? ORDER BY total DESC",
        (round_id,),
    ).fetchall()
    return rows


# ============================================================
# GỬI TIN NHẮN QUA ZALO BOT API
# ============================================================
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


# ============================================================
# TRÍCH XUẤT DỮ LIỆU TỪ WEBHOOK
# ============================================================
def extract_message(payload):
    """
    Cấu trúc JSON chính xác của Zalo Bot Platform CHƯA được xác nhận 100% từ tài
    liệu chính thức (xem README - mục CẢNH BÁO QUAN TRỌNG). Hàm này thử nhiều
    dạng cấu trúc phổ biến (dựa trên các SDK cộng đồng và cấu trúc kiểu Telegram
    Bot API mà Zalo Bot Platform mô phỏng theo). Nếu bot của bạn không hoạt động,
    hãy xem log Render để thấy JSON thật, rồi chỉnh sửa hàm này cho khớp.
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


_KEYWORD_RE = re.compile(r"(?<!\S)(START|DONE|RESET|LIST)(?!\S)", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"(?<!\S)\+(\d+)(?!\S)")


def find_command(text):
    """
    Tìm lệnh (START/DONE/RESET/LIST/+số) ở BẤT KỲ vị trí nào trong tin nhắn,
    miễn lệnh đứng riêng thành một "từ". Lý do không cắt phần "@tag" ở đầu:
    tên bot có thể chứa khoảng trắng (ví dụ "Bot minh thanh"), nên Zalo chèn
    "@Bot minh thanh " vào text - cắt theo 1 từ sau "@" không đủ. Quét toàn
    bộ câu để tìm từ khóa lệnh là cách chắc chắn, không cần biết tên bot.
    Trả về (loại_lệnh, giá_trị):
      ("START"/"DONE"/"RESET"/"LIST", None)
      ("AMOUNT", số_nguyên)
      (None, None) nếu không tìm thấy lệnh hợp lệ.
    """
    if not text:
        return None, None

    m = _KEYWORD_RE.search(text)
    if m:
        return m.group(1).upper(), None

    m = _AMOUNT_RE.search(text)
    if m:
        return "AMOUNT", int(m.group(1))

    return None, None


# ============================================================
# WEBHOOK
# ============================================================
@app.route("/webhook", methods=["POST"])
def webhook():
    # Xác thực bằng secret token nếu đã cấu hình (header do Zalo gửi kèm)
    if WEBHOOK_SECRET:
        received = request.headers.get("X-Bot-Api-Secret-Token", "")
        if received != WEBHOOK_SECRET:
            log.warning("Webhook secret không khớp.")
            return jsonify({"ok": False}), 401

    payload = request.get_json(force=True, silent=True) or {}
    log.info("RAW WEBHOOK PAYLOAD: %s", payload)  # dùng để đối chiếu cấu trúc thật

    info = extract_message(payload)
    raw_text = (info["text"] or "").strip()
    chat_id = info["chat_id"]
    user_id = info["user_id"]
    user_name = info["user_name"]

    if not chat_id or not raw_text:
        # Không phải tin nhắn văn bản (ảnh, sticker, sự kiện khác...) -> bỏ qua
        return jsonify({"ok": True})

    is_admin = user_id in ADMIN_USER_IDS

    conn = get_db()
    try:
        handle_command(conn, chat_id, user_id, user_name, raw_text, is_admin)
    finally:
        conn.close()

    return jsonify({"ok": True})


def handle_command(conn, chat_id, user_id, user_name, text, is_admin):
    kind, value = find_command(text)

    if kind is None:
        # Không tìm thấy lệnh hợp lệ trong tin nhắn -> bot im lặng.
        return

    if kind == "START":
        if not is_admin:
            send_message(chat_id, "⚠️ Chỉ quản trị viên mới được dùng lệnh START.")
            return
        start_new_round(conn)
        send_message(chat_id, "🚀 ĐÃ BẮT ĐẦU ĐỢT ĐẾM MỚI!")
        return

    if kind == "DONE":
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

    if kind == "RESET":
        if not is_admin:
            send_message(chat_id, "⚠️ Chỉ quản trị viên mới được dùng lệnh RESET.")
            return
        reset_current(conn)
        send_message(chat_id, "🗑️ ĐÃ XÓA DỮ LIỆU ĐỢT HIỆN TẠI.")
        return

    if kind == "LIST":
        current = get_current_round(conn)
        if not current:
            send_message(chat_id, "📋 Chưa có dữ liệu. Gửi START để bắt đầu.")
            return
        rows = list_jobs(conn, current["id"])
        send_message(chat_id, format_list("📋 DANH SÁCH HIỆN TẠI", rows))
        return

    if kind == "AMOUNT":
        amount = value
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


def format_list(title, rows):
    if not rows:
        lines = [title, "", "(chưa có dữ liệu)"]
        return "\n".join(lines)
    lines = [title, ""]
    total = 0
    for r in rows:
        lines.append(f"👤 {r['user_name']}: {r['total']} job")
        total += r["total"]
    lines.append("")
    lines.append(f"📊 TỔNG: {total} JOB")
    return "\n".join(lines)


# ============================================================
# HEALTH CHECK
# ============================================================
@app.route("/", methods=["GET"])
def health():
    return "Zalo Job Bot is running."


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)
