# AI Office

Văn phòng AI chạy trên máy của bạn. Claude, GPT và Gemini dùng chung một cuộc trò chuyện và một bộ nhớ, chia việc cho nhau, kiểm tra lẫn nhau và làm trên dự án thật. Bạn dùng tài khoản đang có qua CLI chính thức của từng hãng, không cần API key.

![Mạng agent khi đội Kỹ thuật phần mềm đang làm việc](docs/images/mang-agent.png)

*Ảnh chụp với dữ liệu minh họa.*

**Mục lục:** [Cài đặt](#cài-đặt) · [Việc đầu tiên](#việc-đầu-tiên) · [Lệnh /](#lệnh-) · [Thư mục và quyền](#thư-mục-và-quyền) · [Giao việc cho cả đội](#giao-việc-cho-cả-đội) · [Bộ nhớ và kỹ năng](#bộ-nhớ-và-kỹ-năng) · [Các màn hình khác](#các-màn-hình-khác) · [An toàn và dữ liệu](#an-toàn-và-dữ-liệu) · [Khi gặp lỗi](#khi-gặp-lỗi) · [Cho người phát triển](#cho-người-phát-triển)

## Cài đặt

Cần Windows 10 hoặc 11.

**1. Cài phần mềm nền**

- [Python](https://www.python.org/downloads/) 3.11 trở lên
- [Node.js](https://nodejs.org/) 22 trở lên
- [Git](https://git-scm.com/downloads/win)

**2. Cài CLI của AI bạn muốn dùng**

Chỉ cần một, nhưng có từ hai trở lên thì các AI mới kiểm tra chéo được. Mở PowerShell và chạy:

| AI | Lệnh cài | Kiểm tra |
| --- | --- | --- |
| Claude | `irm https://claude.ai/install.ps1 \| iex` | `claude --version` |
| GPT | `npm install -g @openai/codex` | `codex --version` |
| Gemini | `irm https://antigravity.google/cli/install.ps1 \| iex` | `agy --version` |

Tài khoản của bạn phải có quyền dùng CLI tương ứng. Mỗi tin nhắn trừ vào hạn mức của gói đó.

**3. Tải và chạy AI Office**

```powershell
git clone https://github.com/LeNhan18/multi-agent-ide.git
cd multi-agent-ide
.\run.bat
```

Những lần sau chỉ cần bấm đúp `run.bat`. Lần đầu mất vài phút để cài thư viện. Khi xong, trình duyệt tự mở <http://127.0.0.1:8080/workflow-lab/>. Giữ cửa sổ `run.bat` trong lúc dùng; nhấn Ctrl+C ở đó để tắt.

**4. Đăng nhập**

Mở **Kết nối**, tìm **Claude, Gemini và Codex**, bấm **Đăng nhập** ở từng AI rồi làm theo trình duyệt. CLI tự giữ đăng nhập, nên lần sau không phải làm lại.

**Cập nhật:** nhấn Ctrl+C để tắt, chạy `git pull`, rồi mở lại `run.bat`.

## Việc đầu tiên

1. Mở **Chat chung**.
2. Tích chọn một hoặc nhiều AI dưới ô chat.
3. Gõ câu hỏi, nhấn Enter. Shift+Enter để xuống dòng.

Các AI được chọn đều thấy cùng lịch sử, nên bạn đổi AI giữa chừng vẫn giữ mạch chuyện. Bấm **Dừng** để ngắt.

Muốn gửi tệp hoặc ảnh, bạn bấm **Đính kèm**, kéo thả vào trang, hoặc dán bằng Ctrl+V. Mỗi tin nhắn nhận tối đa 10 tệp, mỗi tệp 25 MB.

Bấm đúp vào tên cuộc trò chuyện để đổi tên.

## Lệnh /

Gõ `/` trong ô chat để mở danh sách. Gõ thêm chữ để lọc, dùng phím mũi tên để chọn, Enter để dùng.

![Danh sách lệnh và kỹ năng khi gõ /](docs/images/lenh.png)

| Lệnh | Việc |
| --- | --- |
| `/model` | Chọn model cho Claude, GPT, Gemini |
| `/project` | Chọn dự án trong thư mục đã cấp quyền |
| `/folder` | Cấp hoặc gỡ quyền thư mục trên máy |
| `/permission` | Đổi quyền trong dự án đang mở |
| `/team` | Trả lời trực tiếp hoặc giao cả đội |
| `/file` | Đính kèm tệp, ảnh |
| `/skills` | Cài và quản lý kỹ năng |
| `/new` | Cuộc trò chuyện mới |
| `/tên-kỹ-năng yêu cầu` | Dùng đúng kỹ năng đó cho tin nhắn này |

Ví dụ: `/copywriting viết ba câu quảng cáo cho quán cà phê`.

## Thư mục và quyền

Lúc đầu AI không thấy tệp nào trên máy, ngoài tệp bạn đính kèm. Để AI làm trên dự án:

1. Gõ `/folder`, bấm **Cấp quyền thư mục…** rồi chọn thư mục chứa các dự án, hoặc dán đường dẫn như `E:\du-an`.
2. Chọn dự án trong danh sách. Lần sau gõ `/project` là đủ.
3. Chọn quyền:

| Quyền | AI làm được gì |
| --- | --- |
| Chỉ đọc | Đọc tệp để trả lời |
| Sửa tệp | Sửa trên bản nháp, chờ bạn duyệt |
| Sửa tệp và chạy lệnh | Như trên, và yêu cầu chạy những lệnh bạn đã liệt kê, ví dụ `pytest -q` |

**Duyệt thay đổi.** AI không sửa thẳng vào thư mục của bạn. Khi có bản nháp, bấm **Xem thay đổi**, đọc kỹ, rồi chọn **Áp dụng vào thư mục** hoặc **Bỏ bản nháp**.

**Với dự án Git:**

- Bản nháp lấy từ commit mới nhất. Hãy commit trước khi giao việc, nếu không AI không thấy phần bạn đang sửa dở.
- Áp dụng sẽ tạo một commit merge trên nhánh hiện tại. AI Office không bao giờ push.
- `node_modules` và `.venv` không có trong bản nháp, nên một số lệnh test có thể lỗi vì thiếu thư viện.

## Giao việc cho cả đội

Ở ô **Cách làm** (hoặc `/team`), chọn một trong 10 đội, ví dụ *Cả đội: Kỹ thuật phần mềm*, rồi gửi việc. Sáu vai làm lần lượt:

1. **Tiếp nhận** chốt phạm vi, tiêu chí và chia việc. Nếu thiếu thông tin quan trọng, vai này hỏi lại bạn.
2. **Phân tích** tìm dữ liệu, tệp liên quan và rủi ro.
3. **Thực hiện** làm ra kết quả.
4. **Kiểm duyệt** đối chiếu với tiêu chí, duyệt hoặc trả lại. Sau 3 lần trả lại, đội dừng để bạn quyết định.
5. **Bàn giao** viết câu trả lời cho bạn.
6. **Kiểm tra nhật ký** xác nhận bản bàn giao đúng là bản đã duyệt. Bước này chạy bằng mã, không gọi AI.

Chọn từ hai AI trở lên để người làm và người duyệt là hai AI khác nhau.

**Xem đội làm việc.** Bấm **Xem mạng agent** trên ô chat, hoặc cuộn xuống dưới. Bấm vào một agent để xem việc được giao, tệp đã đọc và kết quả. Bấm vào vai tiếp nhận để xem việc được chia ra sao. Chọn **Lượt làm việc** để xem lại lượt cũ.

**Khi bị lỗi hoặc hết hạn mức,** bấm **Chạy tiếp**. Đội làm lại từ bước đang dở, không chạy lại các bước đã xong.

> Mỗi việc giao cả đội tốn ít nhất 5 lượt AI. Câu hỏi nhanh hoặc việc nhỏ nên để *Trả lời trực tiếp*.

## Bộ nhớ và kỹ năng

**Bộ nhớ chung** nằm bên phải khung chat, dùng cho mọi cuộc trò chuyện và cả ba AI. Bạn tự thêm, hoặc nói "nhớ giúp tôi là…". Ghim những điều AI phải luôn theo, như cách trả lời. Đừng lưu mật khẩu hay key vào đây.

**Kỹ năng** là bản hướng dẫn làm một loại việc. Gõ `/skills` rồi bấm **Tải bộ gợi ý**, hoặc nhập một kho GitHub có tệp `SKILL.md`. Kỹ năng do người khác viết, nên hãy đọc trước khi bật. AI Office chỉ lấy phần hướng dẫn, không tải hay chạy script đi kèm.

Để *Tự chọn kỹ năng* thì AI tự tìm kỹ năng hợp với từng tin nhắn, tốn thêm một lượt ngắn. Chọn *Không dùng kỹ năng* nếu muốn tiết kiệm.

## Các màn hình khác

| Màn hình | Dùng để |
| --- | --- |
| Tổng quan | Xem backend, kết nối AI và công việc đang ở trạng thái nào |
| Dự án & Soạn thảo | Mở thư mục, sửa tệp, nhờ trợ lý kiểm tra |
| Bảng công việc | Lập kế hoạch, theo dõi tiến độ và bằng chứng |
| Bàn giao agent | Giao việc cho công cụ AI bạn tự mở, mỗi việc một worktree riêng |
| Đội agent | Đặt model, xem kỹ năng, ràng buộc và công cụ MCP của từng vai |
| Mạng agent | Xem lượt làm việc thật, trực tiếp hoặc xem lại |
| Kết nối | Đăng nhập tài khoản AI, nhập API key nếu cần |

Model đặt trong **Đội agent** không áp dụng cho Chat chung. Ở Chat chung, dùng `/model`.

## An toàn và dữ liệu

- AI Office chỉ nghe trên `127.0.0.1`, máy khác trong mạng không vào được.
- Nội dung chat, bộ nhớ, tệp đính kèm và phần dự án AI đọc được gửi tới hãng của AI bạn chọn. Đừng mở dự án có dữ liệu bạn không được phép gửi ra ngoài.
- AI Office không đọc hay lưu mật khẩu, token của các CLI.
- Lệnh trong danh sách cho phép chạy bằng quyền của bạn và có thể chạy mã AI vừa viết. Chỉ thêm lệnh bạn hiểu rõ.
- Danh sách đó chỉ áp cho lệnh do AI Office chạy. Codex còn có thể tự chạy lệnh trong sandbox của nó, và Gemini theo cài đặt riêng của `agy`.
- Gỡ quyền một thư mục thì các tin nhắn sau không dùng được thư mục đó nữa.

Dữ liệu nằm trong `C:\Users\<tên bạn>\.ai-office\`: tệp `chat.db` và thư mục `attachments`. Muốn sao lưu, tắt AI Office rồi chép cả thư mục.

## Khi gặp lỗi

| Hiện tượng | Cách xử lý |
| --- | --- |
| Báo thiếu Python hoặc Node.js | Cài đúng phiên bản ở trên, mở lại cửa sổ rồi chạy lại `run.bat` |
| `Port 8000 is unavailable` | Đóng cửa sổ `run.bat` cũ, hoặc đổi cổng như bên dưới |
| "Chat chung chưa chạy" | Mở lại `run.bat`. Nếu vẫn lỗi, xem `.ai-office\backend.log` trong thư mục dự án |
| Một AI ghi "(chưa cài)" | Cài CLI, mở cửa sổ mới, chạy lại `run.bat` |
| Báo chưa đăng nhập | Đăng nhập trong **Kết nối**. Nếu không được, mở PowerShell và chạy `claude auth login`, `codex login` hoặc `agy` |
| `/model` không hiện model của GPT hay Gemini | Đăng nhập CLI đó, hoặc gõ tên model vào ô **Model** bên phải |
| Hộp chọn thư mục không mở | Dán đường dẫn vào ô bên dưới rồi bấm **Cấp quyền** |
| "Chưa áp dụng được…" | Dự án có thay đổi trùng với bản nháp. Commit phần đang làm rồi áp dụng lại |

**Đổi cổng** (PowerShell, trong thư mục AI Office):

```powershell
$env:AI_OFFICE_BACKEND_PORT = "8010"
$env:WORKFLOW_LAB_PORT = "8090"
.\run.bat
```

**CLI đã cài mà AI Office không tìm thấy:** đặt đường dẫn đầy đủ vào `AI_OFFICE_CLAUDE_BIN`, `AI_OFFICE_CODEX_BIN` hoặc `AI_OFFICE_AGY_BIN` trước khi chạy `run.bat`.

## Cho người phát triển

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

| Thư mục | Nội dung |
| --- | --- |
| `backend/app/chat/` | Chat chung: gọi CLI, bộ nhớ, kỹ năng, dự án, nhật ký lượt làm việc |
| `backend/app/graphs/office.py` | Quy trình sáu vai (LangGraph) |
| `backend/app/tools/isolation.py` | Bản nháp và bước áp dụng |
| `frontend/public/` | Giao diện |
| `frontend/workflow-lab-server/` | Server Node cho giao diện |
| `tests/` | Kiểm thử |

[`docs/developer.md`](docs/developer.md) (tiếng Anh) có cấu hình MCP, API key, luồng sự kiện và quản trị đội. [`CLAUDE.md`](CLAUDE.md) có kiến trúc và quy tắc viết mã.
