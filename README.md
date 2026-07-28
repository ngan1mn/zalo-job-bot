# Zalo Job Bot

Bot đếm job cho nhóm Zalo. Lệnh: `START`, `+số`, `LIST`, `DONE`, `RESET`.

---

## ⚠️ CẢNH BÁO QUAN TRỌNG — ĐỌC TRƯỚC KHI TRIỂN KHAI

Tôi (Claude) đã tìm tài liệu chính thức tại `developers.zalo.me` và `bot.zaloplatforms.com`
nhưng **trang chính thức chặn truy cập tự động (robots disallowed)**, nên tôi
**không thể tự đọc trực tiếp** tài liệu gốc. Thông tin trong code này được suy ra
từ nhiều SDK cộng đồng độc lập (Python, Go, JS/TS) và các bài hướng dẫn, tất cả
đều mô tả một API kiểu giống Telegram Bot API. Có 3 điểm **chưa được xác nhận
100%** và bạn PHẢI tự kiểm tra trước khi tin tưởng bot chạy đúng:

1. **Cấu trúc JSON webhook thật sự gửi về là gì.**
   Code đã viết hàm đọc linh hoạt (`extract_message` trong `app.py`) và **luôn
   ghi log JSON gốc** (`RAW WEBHOOK PAYLOAD`) vào Render Logs. Sau khi deploy,
   gửi thử một tin nhắn vào nhóm, mở Render → Logs → xem dòng
   `RAW WEBHOOK PAYLOAD: {...}` để biết chính xác các trường (`chat.id`,
   `from.id`, `text`,...). Nếu bot không phản hồi đúng, gửi log đó cho tôi để
   tôi chỉnh lại `extract_message`.

2. **Đã quyết định: dùng cách TAG (@mention) bot khi gõ lệnh.**
   Vì nhiều nguồn không chính thức cho rằng bot trong group Zalo chỉ nhận sự
   kiện khi bị @mention, ta chọn phương án an toàn: **mọi lệnh trong group đều
   phải tag bot ở đầu**, ví dụ `@TênBot +3`, `@TênBot LIST`, `@TênBot START`.
   Code đã tự động cắt bỏ phần "@TênBot " ở đầu tin nhắn trước khi xử lý lệnh
   (hàm `strip_mention`), nên bạn không cần lo phần đó. Bạn chỉ cần **thông báo
   cho 103 thành viên**: luôn tag bot trước khi gõ lệnh. Nếu thử nghiệm ở Bước
   15 cho thấy bot vẫn nhận được tin **không cần tag**, thì càng tốt — cứ để
   thành viên gõ tự do, có tag hay không cũng chạy đúng vì code không bắt buộc
   phải có tag mới xử lý được lệnh.

3. **Base URL gọi API (`bot-api.zaloplatforms.com` hay `bot-api.zapps.me`).**
   Cả hai đều xuất hiện trong tài liệu bên thứ ba. Mặc định code dùng
   `bot-api.zaloplatforms.com`. Nếu gửi tin nhắn lỗi, đổi biến môi trường
   `ZALO_API_BASE` sang `https://bot-api.zapps.me` để thử.

**Cách xác nhận chính xác:** vào trang quản lý bot của bạn (`bot.zaloplatforms.com`
hoặc trang "Zalo Bot Platform" bạn đang dùng) → mục tài liệu API / hướng dẫn kèm
theo tài khoản bot của bạn — nơi đó thường có ví dụ JSON thật và endpoint chính
xác dành riêng cho bot của bạn.

---

## Giới hạn nhóm 103 người

Không tìm thấy con số giới hạn chính thức cho nhóm/cộng đồng Zalo trong các
nguồn tra cứu được. 103 thành viên là quy mô nhỏ, nhiều khả năng không phải
vấn đề, nhưng nếu Zalo áp rate-limit theo giây cho việc gửi tin, bot vẫn hoạt
động bình thường vì mỗi lệnh chỉ gửi 1 tin trả lời.

---

## Các bước triển khai

**BƯỚC 1: Tạo file trên GitHub**
Vào repo `zalo-job-bot` → nút **Add file → Create new file**.

**BƯỚC 2: Dán code vào app.py**
Đặt tên file: `app.py` → dán toàn bộ nội dung file `app.py` đính kèm → **Commit changes**.

**BƯỚC 3: Tạo requirements.txt**
**Add file → Create new file** → tên `requirements.txt` → dán nội dung file
`requirements.txt` đính kèm → **Commit changes**.

**BƯỚC 4: Tạo Procfile**
**Add file → Create new file** → tên `Procfile` (không đuôi) → dán nội dung
file `Procfile` đính kèm → **Commit changes**.

**BƯỚC 5: Commit code**
Đã làm ở các bước trên (mỗi lần "Commit changes" là 1 lần commit). Cũng nên
thêm `.gitignore` và `README.md` tương tự.

**BƯỚC 6: Kết nối GitHub với Render**
Đăng nhập render.com → **New → Web Service** → **Connect account** GitHub (nếu
chưa) → chọn repo `zalo-job-bot`.

**BƯỚC 7: Cấu hình Build Command**
Ô "Build Command": nhập
```
pip install -r requirements.txt
```

**BƯỚC 8: Cấu hình Start Command**
Ô "Start Command": nhập
```
gunicorn app:app
```
(Nếu Render tự đọc `Procfile`, ô này có thể để mặc định.)

**BƯỚC 9: Thêm Environment Variables**
Trong tab **Environment** của service trên Render, bấm **Add Environment Variable**,
thêm từng dòng:
- `ZALO_BOT_TOKEN` = (token thật của bạn, tự nhập, không đưa cho tôi)
- `ADMIN_USER_IDS` = user_id Zalo của quản lý, phân cách bằng dấu phẩy nếu nhiều người, ví dụ `123456789,987654321`
- `ZALO_WEBHOOK_SECRET` = một chuỗi bí mật tự đặt (khuyên dùng, ví dụ `mykey-abcxyz123`)
- (tuỳ chọn) `ZALO_API_BASE` = chỉ thêm nếu cần đổi sang `https://bot-api.zapps.me`

**BƯỚC 10: Deploy**
Bấm **Create Web Service** (hoặc **Manual Deploy → Deploy latest commit** nếu
service đã tồn tại). Đợi log hiện `Live`.

**BƯỚC 11: Lấy URL HTTPS của Render**
Trên trang service, sao chép URL dạng `https://ten-app.onrender.com`. Webhook
của bạn sẽ là `https://ten-app.onrender.com/webhook`.

**BƯỚC 12: Cấu hình Webhook URL trên Zalo Bot**
Vào trang quản lý Bot (nơi bạn thấy Bot Token) → mục **Webhook URL** → dán
`https://ten-app.onrender.com/webhook` → Lưu.
Nếu trang có ô **Secret Token**, dán đúng giá trị bạn đặt ở `ZALO_WEBHOOK_SECRET`
(Bước 9) vào đó.

**BƯỚC 13: Thêm Bot vào nhóm Zalo**
Dùng **Link mời vào nhóm** (invite link) trong trang quản lý Bot → mở link đó
bằng tài khoản Zalo có quyền thêm thành viên vào nhóm 103 người → xác nhận thêm.

**BƯỚC 14: Test START**
Trong nhóm, tài khoản quản lý (user_id nằm trong `ADMIN_USER_IDS`) gõ **@TênBot**
(chọn đúng bot xuất hiện trong danh sách gợi ý của Zalo) rồi thêm `START`, gửi
đi. Ví dụ: `@TênBot START`.
Kết quả mong đợi: bot trả `🚀 ĐÃ BẮT ĐẦU ĐỢT ĐẾM MỚI!`
→ Nếu không thấy gì: mở Render → Logs, tìm `RAW WEBHOOK PAYLOAD` để xem có
nhận được request không, và có đúng cấu trúc không (xem mục CẢNH BÁO ở trên).

**BƯỚC 15: Test +3**
Một thành viên bất kỳ gõ `@TênBot +3`, gửi đi.
Kết quả mong đợi: bot trả `✅ [Tên] +3 job` và `📊 Tổng hiện tại: 3 job`.
→ Nếu bot vẫn phản hồi đúng khi gửi `+3` **không tag** (thử thêm 1 lần), nghĩa
là bot nhận được tin thường — lúc đó bạn có thể thông báo cho mọi người **không
cần tag cũng được**, tùy chọn nào tiện hơn cho nhóm.

**BƯỚC 16: Test +5**
Cùng thành viên đó gõ `@TênBot +5` → tổng phải lên `8 job`.

**BƯỚC 17: Test LIST**
Bất kỳ ai gõ `@TênBot LIST` → bot trả danh sách đầy đủ kèm tổng.

**BƯỚC 18: Test DONE**
Quản lý gõ `@TênBot DONE` → bot trả danh sách cuối cùng và khóa đợt. Sau đó thử
gõ `@TênBot +5` → bot phải báo đợt đã kết thúc.

**BƯỚC 19: Test START lại**
Quản lý gõ `@TênBot START` → dữ liệu cũ bị xóa, đợt mới bắt đầu từ 0.

**Lưu ý khi tag bot:** trên điện thoại, gõ `@` rồi gõ vài chữ tên bot, Zalo sẽ
hiện gợi ý — phải **chọn đúng gợi ý đó** (bấm vào tên bot hiện ra) thì mới tính
là tag thật sự, gõ tay `@TênBot` mà không chọn từ danh sách gợi ý có thể không
được Zalo nhận là mention.

---

## Về việc lưu trữ dữ liệu (SQLite trên Render Free)

Bản này dùng SQLite (file `jobs.db`) để đơn giản và không mất dữ liệu khi
**restart bình thường**. Tuy nhiên, trên **Render Free**, ổ đĩa không phải là
"persistent disk" — mỗi lần **redeploy** (đẩy code mới, hoặc Render tự khởi
động lại instance) có thể làm **mất file `jobs.db`**. Vì một đợt đếm thường
diễn ra trong thời gian ngắn (một buổi/một ngày) nên rủi ro thấp, nhưng bạn
nên tránh bấm redeploy giữa lúc đang đếm dở.

Nếu cần bền vững tuyệt đối, hai lựa chọn nâng cấp sau này:
- **Render Persistent Disk** (gói trả phí) gắn vào service, giữ nguyên
  `jobs.db` qua mọi lần redeploy.
- **PostgreSQL** (Render có gói Postgres free/trả phí) — đổi vài dòng code từ
  `sqlite3` sang `psycopg2`, dữ liệu lưu ngoài container nên luôn bền vững.

## Phân quyền

`START`, `DONE`, `RESET` chỉ chạy nếu `user_id` người gửi nằm trong biến môi
trường `ADMIN_USER_IDS`. Zalo Bot API (theo các nguồn tra cứu được) không cung
cấp API kiểm tra "ai là quản trị viên nhóm Zalo" trực tiếp cho bot, nên đây là
cách thay thế: bạn tự khai báo danh sách ID quản lý qua Environment Variable.

Muốn biết `user_id` của một người: cho họ gửi bất kỳ tin nhắn nào vào nhóm sau
khi bot đã hoạt động, rồi xem Render → Logs → dòng `RAW WEBHOOK PAYLOAD` để lấy
đúng ID.
