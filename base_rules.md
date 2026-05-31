Ran command: `./setup-antigravity.sh`
Viewed antigravity.config.yaml:1-37
Viewed antigravity.config.yaml:1-52
Listed directory .antigravity
Viewed README.md:1-100
Listed directory rules
Viewed 00-core.md:1-34
Viewed 01-requirements.md:1-38
Viewed 02-design-tasks.md:1-37
Viewed 03-memory.md:1-33
Listed directory workflows
Viewed standard-task.workflow.md:1-118
Viewed emergency-task.workflow.md:1-24
Viewed status.sh:1-41
Ran command: `bash .antigravity/commands/status.sh`
Viewed setup-antigravity.sh:1-800

Dưới đây là bảng tổng hợp chi tiết các **Yêu cầu (Requirements)**, **Ràng buộc (Constraints)** và **Quy trình làm việc (Workflow)** hiện tại của hệ thống **Antigravity AI Agent (v2.0)** trong dự án.

---

### 1. BẢNG LIỆT KÊ YÊU CẦU (REQUIREMENTS)
*Quy định chất lượng tài liệu trước khi thực thi công việc.*

| Hạng mục | Yêu cầu chi tiết | Trạng thái / Định dạng chuẩn |
| :--- | :--- | :--- |
| **Tài liệu Phase 1: Requirements** | Phải được viết dưới dạng tài liệu chuẩn PROD tại: `context/requirements-*.md` | Bắt buộc trước khi làm thiết kế. |
| **User Stories (US)** | Phải có ít nhất **1 User Story** chuẩn định dạng:<br>`As a [role], I want to [action], so that [benefit]` | Không dùng ngôn ngữ chung chung. |
| **Acceptance Criteria (AC)** | Phải có ít nhất **1 Acceptance Criteria cho mỗi câu chuyện** chuẩn định dạng:<br>`Given [context], When [action], Then [result]` | Dùng để đối chiếu khi review. |
| **Yêu cầu phi chức năng** | Liệt kê rõ các ràng buộc về: **Performance**, **Security**, **Accessibility** (nếu có). | Tránh bỏ sót các yếu tố kỹ thuật ngầm. |
| **Phạm vi loại trừ (Out of Scope)**| Chỉ rõ những gì **KHÔNG thực hiện** trong task hiện tại. | Rõ ràng ranh giới để tránh phình to scope. |
| **Phê duyệt từng Phase (Approval)**| Từng tài liệu Requirements, Design, Tasks phải được người dùng approve bằng cách chuyển trạng thái thành `APPROVED`. | Chạy lệnh `approve-plan.sh` tương ứng. |

---

### 2. BẢNG LIỆT KÊ RÀNG BUỘC (CONSTRAINTS / RULES)
*Các nguyên tắc bất biến mà Agent bắt buộc phải tuân thủ trong suốt vòng đời của task.*

| Ràng buộc | Nội dung chi tiết | Lệnh/File giám sát |
| :--- | :--- | :--- |
| **Nguyên tắc 3-Phase bắt buộc** | Agent **TUYỆT ĐỐI KHÔNG** được viết code khi chưa hoàn tất và được approve cả 3 phase:<br>`Phase 1 (Requirements) ➔ Phase 2 (Design) ➔ Phase 3 (Tasks)` | `antigravity.config.yaml` |
| **Đọc Steering Data** | Agent **PHẢI** đọc `memory/project.context.json` (chứa architecture patterns, coding standards, tech stack) trước khi viết design hoặc code. | `rules/03-memory.md` |
| **Tự động chạy Command** | Agent **PHẢI** tự động chạy các command tương ứng theo quy trình (ví dụ: `new-task.sh`, `create-design.sh`, `execute-plan.sh`). | `rules/00-core.md` |
| **Cập nhật tiến độ Live** | Sau mỗi step thực thi, Agent **PHẢI**:<br>1. Cập nhật checkbox `[x]` trong file tasks.<br>2. Ghi Progress Log vào file design.<br>3. Chạy hook `post-step.sh` để cập nhật tiến độ. | `hooks/post-step.sh` |
| **Không tự ý giả định** | Nếu yêu cầu hoặc thông tin nghiệp vụ bị mơ hồ, Agent **PHẢI** dừng lại hỏi ý kiến người dùng thay vì tự suy diễn. | `rules/00-core.md` |
| **Ghi Log kiểm toán (Audit)** | Mọi hành động của Agent phải được append tự động vào file log hệ thống. | `.antigravity/logs/agent.log` |
| **Ưu tiên an toàn** | Các lệnh có tính chất phá hoại (xóa file, ghi đè lớn, deploy) yêu cầu xác nhận trực tiếp từ người dùng. | `rules/00-core.md` |

---

### 3. QUY TRÌNH & WORKFLOW HIỆN TẠI
Hệ thống hỗ trợ 2 quy trình thực thi tùy thuộc vào mức độ khẩn cấp của công việc:

#### Workflow 1: Quy trình Chuẩn (Standard Task Workflow)
Quy trình chuẩn đi qua đầy đủ 7 bước kiểm soát chất lượng chặt chẽ:
```
[Nhận Task] 
    ➔ 1. Load Memory & Steering (đọc project.context.json)
    ➔ 2. Phase 1: Requirements (Tạo scaffold ➔ Soạn US/AC ➔ User APPROVED)
    ➔ 3. Phase 2: Design (Phân tích Architecture + File Map ➔ User APPROVED)
    ➔ 4. Phase 3: Tasks (Tạo Task Breakdown có liên kết US ➔ User APPROVED)
    ➔ 5. Execution (Thực thi code + Cập nhật [x] live + Ghi Progress Log)
    ➔ 6. Review (Đối chiếu kết quả với AC ban đầu)
    ➔ 7. Memory Update (Cập nhật decisions.log.md & đóng task)
```

#### Workflow 2: Quy trình Khẩn Cấp (Emergency Task Workflow)
Được kích hoạt khi người dùng yêu cầu rõ ràng (ví dụ: `"EMERGENCY: ..."` hoặc `"Khẩn cấp, bỏ qua hỏi đáp"`).
* **Quy trình rút gọn:** `TASK ➔ Mini-requirements (US + AC ngắn gọn) ➔ Mini-design (chỉ File Map) ➔ Execute ➔ Log`.
* *Lưu ý:* Vẫn **bắt buộc** tạo tài liệu rút gọn, không được phép bỏ qua hoàn toàn.

---

### 4. HỆ THỐNG COMMANDS & HOOKS HỖ TRỢ

#### Danh sách Lệnh nhanh (Commands)
Các công cụ tự động hóa được đặt trong thư mục `.antigravity/commands/`:

* `bash .antigravity/commands/init-project.sh`: Khởi tạo steering data ban đầu cho dự án.
* `bash .antigravity/commands/status.sh`: Xem nhanh trạng thái phê duyệt và tiến độ của cả 3 phase hiện tại.
* `bash .antigravity/commands/new-task.sh "<Mô tả task>"`: Khởi chạy task mới, tự động tạo scaffold 3 file (requirements, design, tasks).
* `bash .antigravity/commands/approve-plan.sh "<đường dẫn file>"`: Xác nhận phê duyệt (chuyển trạng thái sang `APPROVED`) cho tài liệu của phase.
* `bash .antigravity/commands/execute-plan.sh "<đường dẫn tasks-file>"`: Bắt đầu chạy code sau khi cả 3 file đều được duyệt.

#### Danh sách Lifecycle Hooks
Được kích hoạt tự động theo các sự kiện:

* `hooks/pre-task.sh`: Chạy trước khi bắt đầu để tải context và nhắc nhở quy trình.
* `hooks/pre-design.sh`: Kiểm tra xem tài liệu Requirements đã được `APPROVED` hay chưa trước khi cho phép thiết kế.
* `hooks/post-step.sh`: Cập nhật tiến độ trực tiếp sau khi hoàn thành mỗi step trong file tasks.
* `hooks/post-task.sh`: Chạy khi hoàn tất toàn bộ công việc để lưu log và cập nhật lịch sử quyết định (`decisions.log.md`).