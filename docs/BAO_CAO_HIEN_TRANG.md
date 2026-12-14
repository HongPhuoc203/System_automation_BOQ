# BÁO CÁO KIỂM TOÁN HIỆN TRẠNG KỸ THUẬT & ĐỘ CHÍNH XÁC
## Dự án: Hệ thống Bóc tách BOQ & Lập dự toán M&E (`MandE`)

- **Thời điểm khảo sát:** Bắt đầu `2026-12-11 21:18:34 +07:00` — Hoàn tất `2026-12-12 23:28:00 +07:00`
- **Thư mục khảo sát:** `c:\Users\admin\Documents\MandE`
- **Phiên bản commit (`git hash`):** `KHÔNG XÁC ĐỊNH` — Lệnh `git rev-parse HEAD` trả về `fatal: not a git repository (or any of the parent directories): .git` (thư mục dự án chưa khởi tạo kho Git).
- **Trạng thái sửa đổi mã nguồn / dữ liệu:** **Không sửa bất kỳ dòng code hay bản ghi DB nào.** Mọi phép thử can thiệp DB đều chạy trong transaction `ROLLBACK`; mọi file thử nghiệm tạm đặt ngoài workspace.
- **Quy ước 4 nhãn phân loại bắt buộc:**
  - `[ĐÃ CHẠY THẬT]` = Đã trực tiếp chạy lệnh/API/test và xác nhận kết quả thực tế đúng như thiết kế.
  - `[CÓ CODE, CHƯA KIỂM]` = Có mã nguồn trong dự án nhưng không thể chạy kiểm chứng đầu-cuối trong môi trường hiện tại.
  - `[MỘT PHẦN]` = Đã chạy kiểm chứng và xác nhận chỉ đáp ứng một phần yêu cầu (nêu rõ phần đạt và phần thiếu/lỗi).
  - `[CHƯA CÓ]` = Đã rà soát toàn bộ mã nguồn và xác nhận chưa được cài đặt.

---

## PHẦN A. TỔNG QUAN KỸ THUẬT

### A.1. Cấu trúc thư mục (2 cấp), ngôn ngữ, framework và phiên bản chính

**Cấu trúc thư mục 2 cấp** (xác nhận bằng `Get-ChildItem` tại `c:\Users\admin\Documents\MandE`):

```text
MandE/
├── .venv/                     # Môi trường ảo Python cục bộ trên Windows (Python 3.13.1)
├── backend/                   # Dịch vụ API, Celery workers, lõi CAD, AI RAG, tính giá, xuất Excel
│   ├── alembic/               # Cấu hình & 3 script migration CSDL (alembic/versions/)
│   ├── app/                   # Mã nguồn chính (api/, core/, db/, schemas/, services/, workers/)
│   ├── scripts/               # CLI nạp định mức hàng loạt & sinh embedding (import_norms.py)
│   ├── tests/                 # 6 file pytest tự động (21 test cases)
│   ├── Dockerfile             # Ảnh python:3.11-slim + biên dịch GNU LibreDWG 0.15
│   ├── alembic.ini            # Cấu hình kết nối Alembic
│   ├── pytest.ini             # Cấu hình đường dẫn pytest
│   └── requirements.txt       # Danh sách thư viện Python ghim phiên bản cố định
├── backups/                   # Chứa bản sao lưu pg_dump (me_boq_db_20261208_125911.dump)
├── docs/                      # Tài liệu & 3 bộ hồ sơ báo giá + bản vẽ DWG chuẩn đối chứng
│   ├── BG/                    # Bộ 1: Điều hòa Nhà máy Dongtai Bắc Giang (1 .xlsx + 1 .dwg)
│   ├── BN/                    # Bộ 2: M&E Toàn Cầu Plaza Bắc Ninh (1 .xls + 2 thư mục 3.Điện, 4.nước)
│   └── Vin/                   # Bộ 3: Văn phòng Vin Ocean Park (1 .xls + thư mục ĐLSH-97-105 gồm 3 .dwg)
├── exports/                   # Thư mục mẫu xuất file trên host
├── frontend/                  # Giao diện web Next.js App Router
│   ├── node_modules/          # Thư viện npm
│   ├── src/                   # Mã nguồn TypeScript/React (app/, components/, lib/)
│   ├── next.config.mjs        # Cấu hình Next.js
│   ├── package.json           # Khai báo dependencies frontend
│   ├── postcss.config.js      # Cấu hình PostCSS
│   ├── tailwind.config.ts     # Cấu hình TailwindCSS
│   └── tsconfig.json          # Cấu hình TypeScript strict
├── scripts/                   # Script vận hành trên Windows
│   └── backup_db.ps1          # Script PowerShell sao lưu PostgreSQL qua docker exec pg_dump
├── .env / .env.example        # Biến môi trường thực tế và file mẫu
├── docker-compose.yml         # Điều phối 7 container (postgres, redis, minio, backend, 2 workers, frontend)
├── README.md                  # Hướng dẫn kiến trúc và vận hành
└── generate_test_me.py, test_me_*.dxf, sample_historical_quote_2025.xlsx  # File dữ liệu mẫu thử nghiệm
```

**Ngôn ngữ, framework và phiên bản chính** (xác nhận từ `backend/requirements.txt:1-40`, `backend/Dockerfile:1-31`, `frontend/package.json:11-26`, `docker-compose.yml:1-147` và lệnh `docker exec me_backend_api python --version`, `docker exec me_postgres psql -V`):

| Thành phần | Công nghệ / Thư viện | Phiên bản thực tế | Bằng chứng xác nhận |
| :--- | :--- | :--- | :--- |
| Backend Runtime | Python | `3.11.18` (Docker) / `3.13.1` (`.venv`) | `backend/Dockerfile:1`, `docker exec me_backend_api python -V` |
| Web API | FastAPI + Uvicorn + Pydantic | `0.115.6` / `0.32.1` / `2.10.3` | `backend/requirements.txt:2-5` |
| ORM & Migration | SQLAlchemy + AsyncPG + Psycopg3 + Alembic | `2.0.36` / `0.30.0` / `3.2.3` / `1.14.0` | `backend/requirements.txt:8-11` |
| CSDL & Vector | PostgreSQL + `pgvector` | PG `16.16` + ext `vector 0.8.7` (lib `0.3.6`) | `docker-compose.yml:5`, `SELECT extversion FROM pg_extension` |
| Hàng đợi & Lưu trữ | Celery + Redis + MinIO | Celery `5.4.0` / Redis `7-alpine` / Chainguard MinIO | `docker-compose.yml:26-60`, `backend/requirements.txt:15-17` |
| Lõi hình học CAD | `ezdxf` + `shapely` + `rtree` + LibreDWG | `1.3.4` / `2.0.6` / `1.3.0` / `dwg2dxf 0.15` | `backend/requirements.txt:19-21`, `docker exec me_celery_cad_worker dwg2dxf --version` |
| AI & Xuất báo cáo | `litellm` + `openpyxl` + `xlrd` | `1.55.0` / `3.1.5` / `2.0.1` | `backend/requirements.txt:24-28`, `docker exec` kiểm tra `xlrd` |
| Frontend | Next.js + React + TypeScript + TailwindCSS | `14.2.18` / `18.3.1` / `5.6.3` / `3.4.15` | `frontend/package.json:12-24`, container `node:20-alpine` |

---

### A.2. Danh sách module Backend và Frontend

**Backend (`backend/app/` và `backend/scripts/`):**
- `app/main.py`: Khởi tạo ứng dụng FastAPI, cấu hình CORS, gắn router `/api/v1` và endpoint `/health`.
- `app/core/config.py`: Định nghĩa lớp `Settings` (Pydantic) đọc cấu hình DB, Redis, MinIO, LiteLLM, Ollama, ODA/LibreDWG và VAT.
- `app/db/base.py`: Định nghĩa lớp cơ sở `Base` (`DeclarativeBase`) và `TimestampMixin` (`created_at`, `updated_at`).
- `app/db/session.py`: Khởi tạo `async_engine`/`AsyncSessionLocal` cho FastAPI và `sync_engine`/`SyncSessionLocal` cho Celery workers.
- `app/db/models.py`: Khai báo 9 bảng ORM chính, các kiểu Enum (`ProjectMode`, `SystemCategory`, `MappingSource`...) và chỉ mục HNSW/GIN.
- `app/schemas/boq.py`: Khai báo Pydantic schemas cho request/response của Project, Drawing, Elevation, BoqItem, NormCatalog và Summary.
- `app/api/v1/router.py`: Gom 5 nhóm endpoint chính (`drawings`, `boq`, `norms`, `work_lists`, `knowledge_base`) vào prefix `/api/v1`.
- `app/api/v1/endpoints/drawings.py`: API tạo/sửa dự án (chuyển chế độ `STATE`/`PRIVATE`), tải bản vẽ CAD, sửa cao độ, xem nhanh DXF và tải `render.json`.
- `app/api/v1/endpoints/boq.py`: API truy vấn/sửa dòng BOQ, phê duyệt mã định mức lưu vào `MappingMemory`, chép giá từ KB và xuất Excel dự án/bản vẽ/thương mại.
- `app/api/v1/endpoints/norms.py`: API liệt kê/thêm mới `NormCatalog` và nạp mẫu 5 định mức + 10 đơn giá TP.HCM (`/norms/seed-sample`).
- `app/api/v1/endpoints/work_lists.py`: API nhập Excel list đầu việc, đối chiếu/gắn dòng CAD, bật/tắt chiến lược báo giá tủ điện, xem bản nháp & đối chiếu trước phát hành.
- `app/api/v1/knowledge_base.py`: API nạp file Excel báo giá lịch sử vào kho tri thức (`HistoricalQuote`), tìm kiếm lai (Vector + FTS) và xóa báo giá cũ.
- `app/services/dwg_converter.py`: Dịch vụ chuyển đổi `.dwg` sang `.dxf` (ưu tiên gọi `ODAFileConverter`, tự động hạ cấp sang `dwg2dxf` của LibreDWG).
- `app/services/cad_parser.py`: Lõi đọc DXF thuần Python: lọc layer kiến trúc/legend, giải mã TCVN3/VNI, đếm `INSERT` block, đo chiều dài tuyến, gắn text gần nhất qua R-tree và xuất `render_data`.
- `app/services/ai_mapper.py`: Đường ống ánh xạ thực thể CAD sang `NormCatalog`: tra `MappingMemory` -> Hybrid Search (pgvector + FTS) -> gọi LLM Structured Output.
- `app/services/embeddings.py`: Dịch vụ sinh vector nhúng 1536 chiều (gọi trực tiếp `/api/embed` của Ollama cắt Matryoshka hoặc gọi qua `litellm.embedding`).
- `app/services/calculator.py`: Tính đoạn đứng theo cao độ, nhân hao phí định mức VL/NC/M, tổng hợp chi phí xây dựng `STATE` và tổng hợp thương mại `PRIVATE`.
- `app/services/units.py`: Chuẩn hóa đơn vị đo (`cái`, `bộ`, `m`, `100m`...), kiểm tra tương thích đơn vị CAD - định mức và tính hệ số quy đổi (`100m` -> chia `100`).
- `app/services/work_list.py`: Đọc Excel list công việc nhiều sheet, dựng cây phân cấp/tủ điện, lưu quyết định chốt KL/đơn giá, tính vật tư phụ theo `%` nhóm và so sánh trước phát hành.
- `app/services/draft_quote.py`: Sinh bản nháp báo giá không ghi đè dữ liệu gốc: tự khớp chuỗi mô tả CAD, gợi ý giá đơn trị từ KB và gợi ý 2 quy tắc phụ kiện (`tai kẹp`, `đế âm`).
- `app/services/quote_kb_service.py`: Phân tích cấu trúc sheet Excel báo giá cũ (LLM + fallback từ khóa), bóc dòng vật tư/nhân công gộp ô, sinh embedding và truy vấn Hybrid RAG.
- `app/services/excel_exporter.py`: Xuất file `.xlsx` bằng `openpyxl` với công thức sống cho 4 mẫu: `STATE` (3 sheet), `PRIVATE` phẳng (2 sheet), `PRIVATE` thương mại theo bảng và `Draft`.
- `app/services/storage.py`: Lớp bọc `boto3` S3 tương tác với MinIO để tải lên/tải xuống bản vẽ gốc, file DXF đã chuyển đổi và JSON dựng hình 2D.
- `app/workers/celery_app.py`: Cấu hình Celery chia 2 hàng đợi tách biệt: `cad_queue` (xử lý hình học CPU) và `ai_queue` (gọi LLM/RAG I/O).
- `app/workers/tasks.py`: Định nghĩa 2 tác vụ nền `process_drawing_task` (chuyển DWG, bóc DXF, lưu thực thể & `render.json`) và `map_and_calculate_boq_task` (ánh xạ AI & tính tiền).
- `scripts/import_norms.py`: Công cụ dòng lệnh nạp hàng loạt định mức/đơn giá từ CSV/XLSX và điền bổ sung vector embedding (`--backfill-only`).

**Frontend (`frontend/src/`):**
- `src/app/layout.tsx`: Khung HTML gốc tiếng Việt, nạp font `Be Vietnam Pro` & `JetBrains Mono` và CSS toàn cục.
- `src/app/page.tsx`: Màn hình điều phối quy trình 3 bước (*1. Tiếp nhận hồ sơ -> 2. Lập báo giá & xác nhận -> 3. Kiểm tra & xuất file*) và đồng bộ trạng thái API.
- `src/components/ProjectHub.tsx`: Màn hình sảnh dự án cho phép lọc, tìm kiếm, mở dự án hiện có hoặc tạo dự án `PRIVATE`/`STATE` mới.
- `src/components/ProjectBar.tsx`: Thanh tiêu đề dự án hiển thị chế độ, tỉnh/ngày áp giá, hộp thoại chuyển đổi `PRIVATE` <-> `STATE` và nút xuất nhanh Excel.
- `src/components/DrawingSidebar.tsx`: Cột quản lý bản vẽ CAD: tải lên `.dwg`/`.dxf`, xem trước nhanh DXF không lưu DB và chỉnh 5 thông số cao độ tầng.
- `src/components/BoqTable.tsx`: Bảng BOQ bóc từ CAD hỗ trợ lọc hệ thống/trạng thái, sửa trực tiếp KL/mô tả/giá, mở ngăn tra KB và bấm duyệt mã định mức.
- `src/components/CadCanvasViewer.tsx`: Khung vẽ HTML5 `<canvas>` 2D dựng mặt bằng từ `render.json` và tô sáng layer/block ứng với dòng BOQ đang chọn.
- `src/components/WorkListPanel.tsx`: Không gian làm việc trung tâm khi có list Excel: lọc dòng cần xử lý, đối chiếu/gắn dòng CAD, chọn báo giá tủ trọn gói/chi tiết, đặt quy tắc `%` nhóm và xuất báo giá thương mại.
- `src/components/WorkListDraftPanel.tsx`: Hộp thông báo tổng tiền bản nháp tự động ở Bước 1 kèm nút tải file Excel nháp 4 sheet.
- `src/components/ReleaseComparisonPanel.tsx`: Bảng đối chiếu chênh lệch khối lượng và thành tiền giữa file Excel nguồn và phương án đang chốt trước khi xuất phát hành.
- `src/components/KbDrawer.tsx`: Ngăn trượt bên phải cho phép nạp thêm báo giá Excel lịch sử, tìm kiếm ngữ nghĩa Hybrid RAG và bấm áp đơn giá vào dòng đang chọn.
- `src/components/WorkspaceOverview.tsx`: Component thẻ tổng quan dự án (`73 dòng`) — hiện là **code chết** (không được import ở bất kỳ đâu trong `src/`).
- `src/lib/api.ts`: Thư viện client gọi REST API backend qua `fetch` và xử lý tải blob file Excel.
- `src/lib/types.ts`: Khai báo kiểu TypeScript đối xứng với schema backend và các hàm định dạng tiền Việt (`formatVND`), số lượng, màu độ tự tin.

---

### A.3. Cơ sở dữ liệu: các bảng chính, quan hệ và cơ chế Migration

- **Cơ chế Migration (`[ĐÃ CHẠY THẬT]`):** Có đầy đủ Alembic tại `backend/alembic/versions/` gồm **3 bản migration tuần tự**:
  1. `20261207_0001_initial_me_boq_schema.py`: Tạo extension `vector`, `pg_trgm`, các kiểu Enum và 7 bảng lõi ban đầu.
  2. `20261209_0002_add_historical_quotes_kb.py`: Bổ sung `ProjectMode` (`STATE`/`PRIVATE`), các cột giá thị trường vào `boq_items` và 2 bảng kho báo giá lịch sử (`historical_quotes`, `historical_quote_items`).
  3. `20261210_0003_add_project_work_list.py`: Bổ sung cột JSONB `work_list` vào bảng `projects`.
  - Kiểm tra thực tế trong container `me_postgres` (`SELECT version_num FROM alembic_version;`): DB đang ở đúng bản mới nhất **`20261210_0003`**.

- **Các bảng chính, số bản ghi hiện có và quan hệ khóa ngoại** (xác nhận từ `backend/app/db/models.py:92-648` và truy vấn `COUNT(*)` trực tiếp trên `me_postgres`):

| STT | Tên bảng | Số dòng hiện có | Vai trò & Quan hệ khóa ngoại chính |
| :---: | :--- | :---: | :--- |
| 1 | `projects` | **13** | Dự án gốc (`code` unique, `project_mode`, `province_code`, `pricing_date`, `work_list` JSONB). Quan hệ `1-N` (cascade delete) tới `drawings`, `boq_items`. |
| 2 | `drawings` | **11** | File CAD theo tầng (`project_id -> projects.id`), lưu key MinIO (`raw_cad_s3_key`, `converted_dxf_s3_key`, `render_json_s3_key`), 5 cột cao độ và `status`. |
| 3 | `extracted_entities` | **679** | Thực thể hình học thô bóc từ DXF (`drawing_id -> drawings.id`): `layer_name`, `block_name`, `raw_count`, `raw_length_m`, `nearest_text`, `bounding_box`. |
| 4 | `norm_catalogs` | **6** | Danh mục định mức Nhà nước (`norm_code`, `unit`, `material_norms` JSONB, `labor_norms` JSONB, `machine_norms` JSONB, `embedding Vector(1536)` HNSW, `search_vector` GIN). |
| 5 | `unit_prices` | **10** | Đơn giá địa phương cho từng mã hao phí VL/NC/M (`resource_code`, `province_code`, `effective_from`, `effective_to`). Kết nối mềm với `norm_catalogs` qua `resource_code`. |
| 6 | `boq_items` | **697** | Dòng dự toán/báo giá của bản vẽ (`project_id -> projects.id`, `drawing_id -> drawings.id`, `extracted_entity_id -> extracted_entities.id`, `norm_id -> norm_catalogs.id`). |
| 7 | `mapping_memories` | **1** | Bộ nhớ tự học quy tắc ánh xạ CAD sang định mức (`project_id -> projects.id` nullable để dùng chung toàn hệ thống, `norm_id -> norm_catalogs.id`). |
| 8 | `historical_quotes` | **3** | Hồ sơ file báo giá cũ đã nạp vào KB (`project_name`, `quote_type`, `quote_date`, `total_amount`, `s3_raw_file_key`). Quan hệ `1-N` tới `historical_quote_items`. |
| 9 | `historical_quote_items` | **451** | Từng dòng hạng mục & đơn giá lịch sử (`quote_id -> historical_quotes.id`, `item_name`, `material_unit_price`, `labor_unit_price`, `embedding Vector(1536)` HNSW, `search_vector` GIN). |

---

### A.4. Mô hình LLM: chạy cục bộ hay gọi API ngoài? Dữ liệu nào được gửi ra ngoài máy?

Hệ thống đang chạy **mô hình lai (Hybrid)**: **Embedding chạy cục bộ 100%**, nhưng **Chat/Reasoning LLM gọi API đám mây bên ngoài**.

1. **Nơi cấu hình & Tên model:**
   - File cấu hình mã nguồn: `backend/app/core/config.py:42-52`.
   - File cấu hình thực chạy: `.env:41-55` (đã kiểm tra tồn tại khóa thật dưới dạng che dấu `***`).
   - **Chat LLM đang kích hoạt:** `LITELLM_CHAT_MODEL=deepseek/deepseek-flash` (`.env:42`, gọi tới API đám mây của **DeepSeek** qua `litellm.completion`; ngoài ra trong `.env` còn cấu hình sẵn khóa dự phòng cho Gemini, OpenAI, Anthropic).
   - **Ollama cục bộ trên máy host (`http://localhost:11434/api/tags`):** Đang chạy 2 model cục bộ là `qwen3-embedding:4b` (2.5 GB) và `gemma3:270m` (291 MB), nhưng `gemma3:270m` không được dùng cho `LITELLM_CHAT_MODEL`.

2. **Dữ liệu thực tế được gửi ra ngoài máy (tới máy chủ DeepSeek API):**
   - **Luồng 1 — Khi bóc tách & ánh xạ bản vẽ CAD (`backend/app/services/ai_mapper.py:254-278`):** Với mỗi thực thể CAD chưa có trong `MappingMemory`, hệ thống gửi ra ngoài JSON gồm: `entity_type`, `layer_name`, `block_name`, `nearest_text` (chữ ghi chú trên bản vẽ nằm trong bán kính 1.5m), `attributes` (thuộc tính `ATTRIB` của block) cùng danh sách tối đa 8 ứng viên `NormCatalog` (`norm_code`, `name`, `unit`, `appendix_ref`, `category`). *Không gửi tọa độ hình học hay file DWG/DXF gốc.*
   - **Luồng 2 — Khi nạp file Excel báo giá cũ vào Kho tri thức KB (`backend/app/services/quote_kb_service.py:568-627`):** Hàm `_detect_layout_with_llm` gửi tên sheet, `quote_type` và **toàn bộ nội dung văn bản/con số của 25 dòng đầu tiên × 20 cột đầu tiên trên MỖI sheet không rỗng** của file Excel báo giá ra DeepSeek API để nhận diện vị trí dòng tiêu đề và chỉ số cột. **Rủi ro bảo mật thực tế:** 25 dòng đầu của báo giá thương mại chứa **tên chủ đầu tư, tên nhà thầu, địa chỉ dự án và cả tên thiết bị + đơn giá chào thầu thực tế của các hạng mục đầu bảng**.

---

### A.5. `pgvector` / Embedding: model nào, kho đang có bao nhiêu bản ghi?

- **Model embedding (`[ĐÃ CHẠY THẬT]`):** `ollama/qwen3-embedding:4b` chạy **cục bộ** qua Ollama tại `http://host.docker.internal:11434/api/embed` (`backend/app/services/embeddings.py:23-55`, `.env:43-44`). Vector gốc 2560 chiều của `qwen3-embedding:4b` được cắt Matryoshka còn **`1536` chiều** (`EMBEDDING_DIMENSION=1536`) và chuẩn hóa L2 trước khi lưu vào cột `Vector(1536)` đánh chỉ mục `HNSW (vector_cosine_ops)`.
- **Số lượng bản ghi đang có trong kho** (truy vấn SQL trực tiếp trên `me_postgres`):
  - Bảng `norm_catalogs`: **6 bản ghi** (`6/6` bản ghi đã có vector embedding 1536 chiều — bao gồm 5 mã định mức mẫu và 1 bản ghi rác `norm_code='string'`).
  - Bảng `historical_quote_items`: **451 bản ghi** thuộc **3 hồ sơ báo giá cũ** (`451/451` bản ghi đã có vector embedding 1536 chiều, đạt 100%).
  - **Tổng cộng toàn kho vector:** **457 vector embeddings**.

---

### A.6. Cách cài đặt & chạy, và kiểm chứng môi trường sạch

- **Các lệnh cài đặt và khởi chạy** (theo `README.md:36-85` và `docker-compose.yml:1-147`):
  ```powershell
  Copy-Item .env.example .env
  # Điền API key LLM và cài Ollama trên máy host: ollama pull qwen3-embedding:4b
  docker compose up --build -d
  docker compose exec backend alembic upgrade head
  Invoke-RestMethod -Method Post http://localhost:8000/api/v1/norms/seed-sample
  ```
- **Trạng thái hiện tại:** Cả 7/7 container (`me_postgres`, `me_redis`, `me_minio`, `me_backend_api`, `me_celery_cad_worker`, `me_celery_ai_worker`, `me_frontend`) đang chạy ổn định (`Up`, `GET http://127.0.0.1:8000/health` trả `{"status":"ok"}`).
- **Đã thử chạy từ đầu trên môi trường sạch (xóa trắng volume) chưa?**
  - **Chưa chạy lệnh xóa volume (`docker compose down -v`)** để bảo toàn nguyên vẹn dữ liệu hiện có của người dùng theo đúng nguyên tắc kiểm toán không phá hủy (`KHÔNG XÁC ĐỊNH` qua phép xóa trắng thực tế).
  - Tuy nhiên, đối chiếu tĩnh `docker-compose.yml:62-84`, `backend/Dockerfile:1-47`, `backend/app/main.py:13-33` và `README.md:36-85` phát hiện **2 điểm gãy chắc chắn nếu dựng từ môi trường sạch theo đúng thứ tự README**:
    1. `docker-compose.yml:65` chỉ chạy `uvicorn app.main:app` chứ **không tự chạy `alembic upgrade head`** khi khởi động, trong khi `README.md` lại đặt lệnh `alembic upgrade head` ở tận Mục 5 (dòng 77) sau Mục 2 & 3 ("Khởi chạy toàn bộ hệ thống" và mở Web UI ở dòng 47–58). Trên volume PostgreSQL trắng, mọi API sẽ lỗi `UndefinedTableError` cho tới khi người dùng chạy tay Mục 5.
    2. Trong `backend/Dockerfile:34-35`, bước cài `ODAFileConverter` đang bị comment (`# COPY vendor/ODAFileConverter.deb ...`), nên môi trường sạch thực tế chỉ có `dwg2dxf 0.15` của GNU LibreDWG chứ không có ODA như mặc định ở `config.py:53` (`/usr/bin/ODAFileConverter`).

---

## PHẦN B. LÕI BÓC TÁCH HÌNH HỌC

> **Nhận định kiến trúc cốt lõi (`backend/app/services/cad_parser.py:461-588`):** Bộ parser hình học DXF hiện tại **hoàn toàn không có logic hình học chuyên biệt theo từng hệ M&E**. Mọi bản vẽ — dù là Điện, Chiếu sáng, ĐHKK hay Cấp thoát nước — đều đi qua cùng một vòng lặp duy nhất:
> 1. Gom các thực thể `INSERT` cấp 1 theo khóa `(layer_name, block_name)` -> đếm số lượng (`cái` / `bộ`).
> 2. Gom các thực thể hình học tuyến (`LWPOLYLINE`, `POLYLINE`, `LINE`, `ARC`, `CIRCLE`, `SPLINE`) theo duy nhất `layer_name` -> cộng tổng chiều dài 2D (`m`).
> 3. Nhãn hệ thống (`ELECTRICAL_POWER`, `LIGHTING`, `POWER_SOCKET`, `HVAC`, `PLUMBING`) chỉ được gán **sau khi đã bóc xong hình học** thông qua LLM hoặc hàm từ khóa `_infer_category` (`backend/app/services/ai_mapper.py:299-316`).

### B.1. Đối tượng hỗ trợ theo từng hệ thống

| Hệ thống | Đối tượng ĐÃ hỗ trợ bóc được từ DXF | Đối tượng CHƯA hỗ trợ (thiếu hoàn toàn trong code) | Bằng chứng code & thực nghiệm |
| :--- | :--- | :--- | :--- |
| **1. Điện động lực & Điện nhẹ** (`ELECTRICAL_POWER`) | - Đếm block cấp 1 trên layer riêng (tủ điện, aptomat rời, camera, đầu báo...).<br>- Cộng tổng chiều dài 2D theo tên layer của tuyến dây/cáp/thang máng cáp (`m`). | - Không tách tiết diện cáp/kích thước máng cáp (`W250xH50` vs `W50xH50`) nếu vẽ chung 1 layer.<br>- Không đọc sơ đồ đơn tuyến tủ điện (44 aptomat/phụ kiện bên trong tủ ở bộ `BN`).<br>- Không đếm co/tê/cút máng cáp. | `cad_parser.py:472-588`, `ai_mapper.py:310-314`; kiểm trên `BN/3.Điện/DIEN  16.07.26.dwg` (`DAY DIEN` gộp 391 đoạn = `2,388.85m` thành 1 dòng duy nhất). |
| **2. Chiếu sáng & Ổ cắm** (`LIGHTING`, `POWER_SOCKET`) | - Đếm block đèn, công tắc, ổ cắm cấp 1.<br>- Đo chiều dài 2D tuyến ống/dây theo layer.<br>- Có cộng đoạn đứng thả từ trần xuống thiết bị và có 5 mã định mức mẫu trong DB. | - Không tách công suất đèn/số hạt công tắc nếu block động AutoCAD bị biến thành `*Uxxx`.<br>- Không nhân số sợi dây đơn (`2x1.5`, `3x2.5`) trong ống luồn. | `cad_parser.py:472-588`, `calculator.py:161-236`, `norms.py:43-199`; kiểm trên `DIEN  16.07.26.dwg` (`*U159..*U170`, `*U264`). |
| **3. ĐHKK & Thông gió** (`HVAC`) | - Đếm block cấp 1 của dàn nóng, dàn lạnh cassette, bộ chia gas (`refnet`).<br>- Cộng tổng chiều dài 2D cả layer ống đồng hoặc ống nước ngưng (`m`). | - **Không tính diện tích tôn ống gió (`m²`)**, không đọc kích thước `WxH` hay đường kính ống gió `D100..D200`, không bóc côn/cút/chân rẽ/van gió.<br>- **Không tách đường kính ống đồng** (`Ø9.5`..`Ø44.5`) vẽ chung trên layer `1. ỐNG ĐỒNG` (gộp cả 10 cỡ thành 1 con số `1,844.51m`).<br>- **Không tách cặp ống đồng đi/về (Hơi + Lỏng)**: tuyến ghi `G:Ф15.9,L:Ф9.52` chỉ được đo thành 1 đường tâm đơn. | `cad_parser.py:534-588`; kiểm thực tế trên `BG/CN1-2F New layout - A1 - Rev 12026.11.21.dwg` (`1. ỐNG ĐỒNG` = `1,844.5097m`, `PQE` = `261.8165m` có text `G:Ф15.9,L:Ф9.52`). |
| **4. Cấp thoát nước** (`PLUMBING`) | - Đếm block cấp 1 thiết bị vệ sinh (nếu layer không bị bộ lọc kiến trúc xóa nhầm).<br>- Cộng tổng chiều dài 2D theo tên layer ống cấp/thoát (`m`). | - Không tách đường kính ống cấp PPR (`D20/D25/D32`) và ống thoát PVC (`D42/D60/D90/D110`) vẽ chung trên 1 layer (`0-CAP NUOC`, `2`, `tim`).<br>- Không nhận diện/đếm phụ kiện nối ống (cút, tê, chếch, côn thu, van, phễu thu sàn) từ nút giao hình học.<br>- Bộ lọc kiến trúc chặn mất token `toilet`/`wc` làm rơi thiết bị vệ sinh trên layer `A-TOILET`. | `cad_parser.py:86-99, 534-588`; kiểm thực tế trên `BN/4.nước/NUOC 16.07.26.dwg` (`0-CAP NUOC` gộp `94.95m` cho cả PPR D32+D25). |

---

### B.2. Quy tắc tính đoạn đứng theo cao độ

- **Vị trí mã nguồn:** `backend/app/services/calculator.py:15-38, 161-236` và nơi truyền tham số đếm điểm thả tại `backend/app/workers/tasks.py:181-223`.
- **5 thông số cao độ đầu vào trên mỗi bản vẽ (`drawings` table & `DrawingSidebar.tsx:255-282`):** `floor_height_m` (mặc định `3.600m`), `ceiling_height_m` (`3.200m`), `socket_height_m` (`0.400m`), `switch_height_m` (`1.400m`), `panel_height_m` (`1.600m`), cộng hằng số cứng `fixture_mounting_height_m = 2.800m` trong `ElevationConfig` (`calculator.py:24`).
- **Kiểm tra 4 trường hợp đi tuyến theo yêu cầu:**

| Trường hợp đi tuyến | Hiện trạng | Quy tắc thực tế trong code & Bằng chứng |
| :--- | :---: | :--- |
| **1. Đi trần thả xuống thiết bị** | `[MỘT PHẦN]` | **Trường hợp DUY NHẤT có code** (`calculator.py:203-236`), và **chỉ chạy khi `category in (LIGHTING, POWER_SOCKET)`**:<br>- Ổ cắm (`POWER_SOCKET` hoặc mô tả chứa `socket/o cam/ổ cắm/power/oc`): `(ceiling_height_m - socket_height_m) × socket_count` (mặc định `(3.2 - 0.4) × N = 2.8m × N`).<br>- Công tắc (mô tả chứa `switch/cong tac/công tắc/ct` và `drop_points > 0`): `(ceiling_height_m - switch_height_m) × drop_points` (mặc định `1.8m × N`).<br>- Đèn (`LIGHTING`): `(ceiling_height_m - 2.800) × lighting_count` (mặc định `0.4m × N`). |
| **2. Đi âm sàn** | `[CHƯA CÓ]` | Không có tham số hay nhánh tính cao độ từ sàn đi lên ổ cắm/tủ điện. |
| **3. Đi âm tường ngang** | `[CHƯA CÓ]` | Chỉ đo hình chiếu 2D trên mặt bằng, không có quy tắc bù cao độ vòng qua cửa/dầm trên tường. |
| **4. Trục đứng thông tầng (Shaft / Riser)** | `[CHƯA CÓ]` | Cột `floor_height_m` (`3.600m`) có lưu trong DB (`models.py:205`) nhưng **không được tham chiếu ở bất kỳ phép tính nào** trong `calculator.py`; không có khái niệm kết nối điểm trục đứng giữa các bản vẽ tầng. |

- **Hai lỗi nghiêm trọng phát hiện khi chạy thật quy tắc đoạn đứng:**
  1. **Hệ Điện động lực (`ELECTRICAL_POWER`), ĐHKK (`HVAC`) và Cấp thoát nước (`PLUMBING`) luôn có `vertical_m = 0` (`calculator.py:194-200`):** Dù giao diện cho người dùng nhập *"Cao độ tủ điện (m) = 1.6"* (`DrawingSidebar.tsx:270`), biến `elevations.panel_height_m` **không hề được gọi tới ở bất cứ dòng nào** trong `calculator.py`!
  2. **Lỗi nhân lặp tổng số thiết bị của cả bản vẽ vào MỌI layer polyline (`tasks.py:181-213`):** Hệ thống cộng tổng toàn bộ block đèn của cả bản vẽ (`total_lighting_blocks`) rồi gán cùng con số đó làm `drop_points` cho **tất cả** các layer polyline nào được AI gán nhãn `LIGHTING` (tương tự `total_socket_blocks` cho mọi layer `POWER_SOCKET`).
     - *Bằng chứng thực tế trong DB (`PRJ-BN-2026`):* Ở bản vẽ `DIEN  16.07.26.dwg`, `total_lighting_blocks = 14` (`14 × 0.4m = 5.6000m`), dẫn tới **`16` layer khác nhau** (kể cả layer rác `Level 38`, `8`, `TRU DEN`, `i_kyhieu`, `RAHMEN025`) đều bị cộng thêm đúng `V = 5.6000m`! Nghiêm trọng hơn, ở bản vẽ cấp thoát nước `NUOC 16.07.26.dwg`, AI phân loại nhầm layer nét đứt `i_Dut` và `p lodg` thành `POWER_SOCKET`, khiến đường nét đứt bản vẽ nước bị cộng thêm **`V = 8.4000m` đoạn đứng ổ cắm điện**!

---

### B.3. Quy tắc quy đổi dây / phụ kiện

1. **Trong luồng bóc tách trực tiếp từ CAD (`cad_parser.py`, `tasks.py`, `calculator.py`): `[CHƯA CÓ]`**
   - Không tồn tại bất kỳ bảng quy đổi nào từ `1m` tuyến ống/máng trên CAD ra `N` sợi dây đơn (`2×1.5`, `3×2.5 + E2.5`), hộp chia ngả, kẹp ống, đai treo, bảo ôn, ga lạnh hay phụ kiện nối ống.
   - *(Lưu ý phân biệt)*: Ở chế độ `STATE`, bảng `norm_catalogs` có lưu định mức hao phí vật tư nhà nước trong cột JSONB `material_norms` (ví dụ mã `BB.21101` tại `norms.py:130-139` quy định `100m` công tác rải **1 sợi** dây tốn `103m` dây đơn + `51m` ống PVC D20), nhưng đó là hao phí thi công cho 1 sợi dây đơn chứ không phải bộ quy đổi số mạch/số ruột dây từ ký hiệu CAD (`2x1.5`, `3x2.5`).
2. **Trong luồng gợi ý bản nháp khi ĐÃ CÓ file Excel List công việc (`backend/app/services/draft_quote.py:220-261`, hàm `suggest_accessories`): `[MỘT PHẦN]`**
   - Chỉ chạy khi người dùng nhập sẵn một file Excel List công việc mà trong đó dòng phụ kiện đã có tên nhưng **đang để trống cột khối lượng**. Toàn bộ hệ thống chỉ có **đúng 2 quy tắc cứng tỷ lệ `1 : 1` cùng sheet**:

| STT | Điều kiện nhận diện dòng đích (đang trống KL) | Điều kiện tìm dòng thiết bị nguồn (cùng sheet) | Công thức quy đổi đang dùng | Vị trí code |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Mô tả chứa `"tai kẹp"` VÀ `"panel"` | Có **đúng 1 dòng** trên cùng sheet bắt đầu bằng `"đèn"` (hoặc `"den"`) và chứa `"panel"` đã có khối lượng | `KL tai kẹp = 1.0 × KL đèn panel` (`"1 bộ theo mỗi đèn panel cùng bảng"`) | `draft_quote.py:232-246` |
| 2 | Mô tả bắt đầu bằng `"đế âm"` hoặc `"đế nổi"` | Tất cả các dòng trên cùng sheet bắt đầu bằng `"công tắc"` hoặc `"ổ cắm"` đã có khối lượng | `KL đế âm = 1.0 × Tổng(KL công tắc + KL ổ cắm)` | `draft_quote.py:247-259` |

   - Ngoài ra, ở màn hình `WorkListPanel` (`backend/app/services/work_list.py:332-423`), người dùng có thể tự cấu hình bằng tay quy tắc tính thành tiền cho các dòng `"Vật tư phụ"` đơn vị `lô`/`gói` theo `%` tổng vật tư hoặc `%` tổng trực tiếp của một nhóm mục cha (`group_rate`), nhưng hệ thống không tự sinh dòng này nếu chỉ có CAD.

---

### B.4. Xử lý làm sạch bản vẽ CAD và công cụ chuyển đổi `.dwg`

| Kỹ thuật xử lý | Nhãn | Chi tiết cơ chế & Hạn chế phát hiện qua code + thực nghiệm | Bằng chứng |
| :--- | :---: | :--- | :--- |
| **1. Lọc layer kiến trúc / khung tên** | `[MỘT PHẦN]` | Khai báo `IGNORED_LAYERS`, `ARCH_IGNORED_PREFIXES` (`kt_`, `kt-`, `a-`, `a_`, `arch`, `s-`, `kc`, `dim`, `axis`, `grid`, `truc`, `khung`, `title`, `border`, `hatch`, `furniture`, `xref`...) và `ARCH_IGNORED_TOKENS` (`tuong`, `wall`, `cua`, `door`, `window`, `stair`, `column`, `cot`, `beam`, `dam`, `san`, `toilet`, `wc`, `noithat`...), có cắt tiền tố XREF (`\|`, `$0$`).<br>**Lỗi thực tế:** Không lọc layer `'0'`, `'2'`, `'6'`, `'8'`, `'Level 10'`, `'i_Dut'`, `'i_ThietBi'`, `'@SAN VUON-CQUAN'`, làm lọt hàng chục nghìn mét nét kiến trúc/quy hoạch vào BOQ; ngược lại lọc quá tay làm **mất trắng thiết bị M&E** vẽ trên layer `'A-Light'`, `'A-TOILET'`, `'WALL_LIGHT'`. | `cad_parser.py:32-114, 267-304`; thực nghiệm trên `BG`, `BN` và mẫu xấu. |
| **2. Giải mã font CAD cũ (TCVN3, VNI)** | `[MỘT PHẦN]` | Giải mã `\U+XXXX`, ký tự AutoCAD `%%C`/`%%D`/`%%P`, lọc surrogate lỗi do LibreDWG sinh ra (`0xD800..0xDFFF`), và dịch bảng mã **TCVN3** (`.Vn*`, `VN*`, `VH*`, `ABC`) + **VNI** (`VNI*`) dựa vào tên font trong `doc.styles` hoặc heuristic nguyên âm.<br>**Hạn chế:** Chưa giải mã chuỗi MIF `\M+5XXXX` (xuất hiện thật ở layer `RC-\M+5BFD5\M+5B5F7` của `BG_CN1_2F`); nếu style CAD khai báo `Standard`/`Arial` nhưng gõ chữ TCVN3 không trúng cặp dấu đặc trưng thì chuỗi vẫn bị giữ nguyên mã lỗi. | `cad_parser.py:146-264, 412-426`; `BG_CAD_PRIVATE_recalc.xlsx` dòng 165. |
| **3. Chống đếm lặp** | `[MỘT PHẦN]` | Bỏ qua layer đang tắt (`is_off()`), đóng băng (`is_frozen()`), block XREF (`blk.is_xref`) và các block có tên/chữ gần kề trùng từ khóa bảng chú dẫn (`legend`, `ghi chu`, `ky hieu`, `khung ten`, `so do nguyen ly`...).<br>**Thiếu sót lớn:** **Không có khử trùng lặp hình học** (2 đoạn thẳng hoặc 2 block nằm đè khít lên cùng tọa độ `(x, y)` vẫn bị tính gấp đôi); **không tách vùng khung nhìn/mặt bằng** khi 1 file DWG dàn nhiều mặt bằng/chi tiết cạnh nhau trên cùng Modelspace (làm `NUOC 16.07.26.dwg` đếm `36` bệ xí `xb` trên nhiều mặt bằng kiến trúc thay vì `10` cái của báo giá!). | `cad_parser.py:290-292, 472-527, 728-731`; thực nghiệm Case 3 & `BN_NUOC`. |
| **4. Bung block lồng & Dynamic Block** | `[CHƯA CÓ]` | Chỉ duyệt `msp` cấp 1 (`for entity in msp:` -> `if dxftype == "INSERT"`), **không gọi `virtual_entities()`** để bung block lồng (nested blocks). Hàm `_resolve_block_name` (`cad_parser.py:849-859`) cố đọc `insert_entity.block().name` cho block ẩn danh `*Uxxx`, nhưng trong cấu trúc DXF thì `block().name` của `*Uxxx` chính là `*Uxxx` và LibreDWG làm rỗng `BLOCKLOOKUPPARAMETER`, khiến hàng loạt thiết bị bị xé lẻ thành `*U159`, `*U160`, `*U264`, `*U565..*U650`. | `cad_parser.py:472-531, 849-859`. |
| **5. Nhận diện đơn vị (`mm`/`cm`/`m`)** | `[MỘT PHẦN]` | Đọc biến header `$INSUNITS` của DXF (`4 -> 0.001` mm, `5 -> 0.01` cm, `6 -> 1.0` m, `1 -> 0.0254` inch, `2 -> 0.3048` ft; nếu `0`/không khai báo thì mặc định `0.001` mm).<br>**Hạn chế:** Không có kiểm tra hợp lý kích thước mặt bằng (bounding-box sanity check) khi kỹ sư vẽ theo mét nhưng để template `$INSUNITS=4` (mm) hoặc `$INSUNITS=1` (inch), và endpoint `POST /drawings/upload` không cho phép người dùng truyền `unit_scale_override`. | `cad_parser.py:23-30, 399-404`, `drawings.py:199-215`. |
| **6. Công cụ chuyển đổi `.dwg` -> `.dxf`** | `[ĐÃ CHẠY THẬT]` | Code thiết kế 2 tầng trong `dwg_converter.py:18-83`: ưu tiên `ODAFileConverter`, nếu không có binary thì fallback sang `dwg2dxf` (GNU LibreDWG).<br>**Thực tế trong container:** `/usr/bin/ODAFileConverter` **không được cài**; toàn bộ 100% file `.dwg` đang được chuyển đổi bằng **GNU LibreDWG `dwg2dxf 0.15`** (biên dịch từ mã nguồn trong `backend/Dockerfile:23-31`). Khi thử chuyển cả 6 file `.dwg` của 3 bộ chuẩn (`AC1018`, `AC1021`, `AC1032`), `dwg2dxf` đều xuất ra DXF đọc được nhưng sinh nhiều cảnh báo đối tượng mở rộng AutoCAD và làm mất tên gốc của Dynamic Block (`*Uxxx`). | `dwg_converter.py:29-83`, `backend/Dockerfile:23-35`; chạy thật trên 6 file `.dwg` trong `docs/`. |

---

### B.5. Thử nghiệm thực tế với bản vẽ xấu: Hệ thống báo lỗi hay âm thầm tính sai?

Đã viết script tạo 6 file DXF mô phỏng các lỗi bản vẽ thực tế và chạy trực tiếp qua `CadParserService().parse_dxf_file()` cũng như gọi thật API `POST http://127.0.0.1:8000/api/v1/drawings/parse-preview`:

| Kịch bản thử nghiệm thực tế | Dữ liệu đầu vào chuẩn (Ground Truth) | Kết quả hệ thống trả về thực tế | Báo lỗi hay âm thầm tính sai? |
| :--- | :--- | :--- | :--- |
| **1. Layer lẫn lộn** (`case1_mixed_layers.dxf`) | - 40m tường vẽ nhầm trên layer `'0'` + 20m tường vẽ nhầm trên `'ME_LIGHT'`, chỉ có 10m dây thật.<br>- 5 đèn vẽ trên layer `'WALL_LIGHT'` + 3 đèn trên `'KT_DEN'`. | - Đo chiều dài = **`70.0000 m`** (`'0'`: `40.0m`, `'ME_LIGHT'`: `30.0m` — ăn trọn 60m tường thành ống/dây M&E!).<br>- Đếm thiết bị = **`0 cái` (`BLOCKS: []`)** — xóa sạch 100% cả 8 bộ đèn! | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **2. Block lồng nhau** (`case2_nested_blocks.dxf`) | 2 block căn hộ điển hình `'CAN_HO_DIEN_HINH_A'`, bên trong mỗi block chứa 4 đèn (`DEN_LED_12W`) + 2 ổ cắm + 15m dây (tổng thật: **8 đèn, 4 ổ cắm, 30m dây**). | Trả về đúng `2 cái` block `'CAN_HO_DIEN_HINH_A'` và **`0.0000 m` dây** — mất trắng 100% đèn, ổ cắm và dây nằm bên trong block căn hộ. | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **3A. Đường rời từng đoạn nối đầu mút** (`case3_broken_lines.dxf`) | Tuyến 10m bị vỡ thành 10 đoạn `LINE` 1m chạm đầu mút liên tiếp. | Cộng tổng = **`10.0000 m`** (`segment_count=10`) — **ĐÚNG** về tổng chiều dài. | Tính đúng chiều dài tổng. |
| **3B. Đường nét đứt bị explode thành nét rời** (`case3_broken_lines.dxf`) | Tuyến ống âm 10m vẽ nét đứt bị `EXPLODE` thành 20 vạch `300mm` cách nhau khoảng trắng `200mm`. | Chỉ cộng phần nét vạch = **`6.0000 m`** (hụt **`-40.0%`** chiều dài tuyến thực!). | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **3C. Vẽ đè trùng đối tượng** (`case3_broken_lines.dxf`) | 1 ổ cắm và 1 đoạn dây 10m bị copy đè khít lên chính tọa độ của nó. | Đếm thành **`2 cái` ổ cắm** và **`20.0000 m` dây** (nhân đôi **`+100.0%`** khối lượng!). | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **4A. Sai `$INSUNITS` (vẽ hệ mét, header để mm)** (`case4a_wrong_units.dxf`) | Tuyến 25.0m vẽ bằng đơn vị mét (`25.0`), nhưng header DXF để mặc định `$INSUNITS = 4` (mm). | Nhân `0.001` -> trả về **`0.0250 m`** (sai lệch **chia 1.000 lần**!). | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **4B. Sai `$INSUNITS` (vẽ hệ mm, header để inch)** (`case4b_inch_units.dxf`) | Tuyến 10m vẽ bằng mm (`10000`), nhưng template CAD Mỹ để `$INSUNITS = 1` (inch). | Nhân `0.0254` -> trả về **`254.0000 m`** (phóng đại **gấp 25.4 lần**!). | **Âm thầm tính sai** (`HTTP 200`, 0 cảnh báo). |
| **5. File DXF hỏng cấu trúc** (`corrupted.dxf`) | Chuỗi văn bản không đúng chuẩn DXF gửi vào `POST /api/v1/drawings/parse-preview`. | Văng ngoại lệ `ezdxf.DXFStructureError` không được `try/except` tại `drawings.py:159`. | **Sập API `HTTP 500 Internal Server Error`**. |

---

### B.6. Mức độ hỗ trợ tổng hợp theo từng hệ thống M&E

- **Hệ Chiếu sáng & Ổ cắm (`LIGHTING` / `POWER_SOCKET`):** `[MỘT PHẦN]` — Đã chạy thật đếm block cấp 1, đo tuyến theo layer, cộng đoạn đứng từ trần xuống và áp được 5 mã định mức mẫu; nhưng chưa bung block lồng, chưa giải được tên gốc Dynamic Block `*Uxxx` qua LibreDWG, chưa nhân số sợi dây trong ống và bị lỗi cộng lặp đoạn đứng trên nhiều layer.
- **Hệ Điện động lực & Điện nhẹ (`ELECTRICAL_POWER`):** `[MỘT PHẦN]` — Đếm được block cấp 1 và tổng chiều dài layer, nhưng `0` mã định mức trong DB, bỏ quên không tính đoạn đứng `panel_height_m`, không tách được các cỡ cáp/máng vẽ chung layer và không đọc được vật tư trong sơ đồ tủ điện.
- **Hệ Điều hòa không khí & Thông gió (`HVAC`):** `[MỘT PHẦN]` — Đếm được dàn lạnh/dàn nóng/bộ chia gas cấp 1, nhưng `0` mã định mức trong DB, `0` đoạn đứng, **không tính được diện tích `m²` ống gió & phụ kiện ống gió**, gộp toàn bộ 10 cỡ ống đồng vào 1 dòng và không nhân đôi tuyến ống đồng đôi (hơi + lỏng).
- **Hệ Cấp thoát nước (`PLUMBING`):** `[MỘT PHẦN]` — Đếm được một số block và tổng chiều dài layer, nhưng `0` mã định mức trong DB, `0` đoạn đứng, gộp chung mọi đường kính ống cấp/thoát vẽ cùng layer, không trích xuất được co/tê/van từ hình học và xóa nhầm thiết bị vệ sinh trên layer `A-TOILET`.

---

## PHẦN C. ĐỘ CHÍNH XÁC TRÊN 3 BỘ BÁO GIÁ CHUẨN

### C.1. Danh sách 3 bộ báo giá chuẩn làm đối chứng trong `docs/`

Đã mở và kiểm tra toàn bộ các sheet của cả 3 file Excel chuẩn trong `docs/BG`, `docs/BN`, `docs/Vin` bằng `openpyxl` và `xlrd`:

| Bộ chuẩn | Tên dự án & File báo giá chuẩn | Hệ thống bao gồm & File CAD đi kèm | Số dòng chuẩn | Tổng tiền chuẩn (VNĐ) | Chế độ phù hợp |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **Bộ 1 (`BG`)** | **Hệ thống Điều hòa Nhà máy Dongtai Bắc Giang**<br>`docs/BG/2026.12.02 BG Dieu Hoa nha may Bac Giang.xlsx` | **ĐHKK (VRF, cục bộ, hút ẩm, ống đồng, nước ngưng) + Nguồn/Tủ điện ĐHKK**.<br>CAD: `CN1-2F New layout - A1 - Rev 12026.11.21.dwg` (`9.33 MB`, `AC1018`). | **102 dòng có KL/tiền** trên 2 nhà máy (`Nhà máy số 3`: 51 dòng chính + 15 dòng diễn giải tủ/KL=0; `Nhà máy số 5 `: 51 dòng chính + 15 dòng phụ). *(52 đầu mục duy nhất)*. | - `Nhà máy số 3`: Trước thuế `1,300,423,314 đ` / Sau VAT 8%: `1,404,457,179 đ`.<br>- `Nhà máy số 5 `: Trước thuế `1,323,637,200 đ` / Sau VAT 8%: `1,429,528,176 đ`.<br>- **Tổng 2 nhà máy (sheet `Tổng `):** Trước thuế **`2,624,060,514 đ`** / VAT 8%: `209,924,841 đ` / Sau thuế: **`2,833,985,355 đ`**. | **`PRIVATE`** |
| **Bộ 2 (`BN`)** | **TTTM Dịch vụ Ô tô Toàn Cầu Plaza Bắc Ninh**<br>`docs/BN/BG-ME TOAN CAU BN  (2026.11.21).xls` | **3 hệ M&E:**<br>- `B1-DIEN, DIEN NHE` (Điện, Chiếu sáng, Chống sét, Camera/LAN) -> CAD: `3.Điện/DIEN  16.07.26.dwg` (`2.90 MB`).<br>- `B2-CAP THOAT` (Cấp thoát nước & TBVS — *tiêu đề sheet ghi "VILLA VƯỜN ĐÀO"*) -> CAD: `4.nước/NUOC 16.07.26.dwg` (`1.60 MB`).<br>- `B3-DHKK` (VRV & Thông gió) -> **KHÔNG CÓ FILE CAD TRONG `docs/BN/`**. | **235 dòng tính tiền** trên toàn bộ 3 bảng (`B1`: 82 dòng chính + 44 dòng linh kiện tủ điện; `B2`: 75 dòng; `B3`: 78 dòng chính + 11 dòng KL=0/điều chỉnh = 290 dòng tổng).<br>*(Riêng `B1 + B2` có CAD: **157 dòng tính tiền**)*. | - **Tổng 3 bảng `B1+B2+B3`:** Trước thuế **`2,428,594,549 đ`** (`B1`: `1,745,399,585` + `B2`: `169,309,219` + `B3`: `513,885,746`) / Sau VAT 8%: **`2,622,882,113 đ`**.<br>- **Tổng `B1+B2` (có CAD, khớp sheet `TONG HOP`):** Trước thuế **`1,914,708,803 đ`** / Sau VAT 8%: **`2,067,885,507 đ`** *(sheet `TONG HOP` gốc bỏ quên không cộng `B3` và bỏ quên 2 dòng gián tiếp `114,901,264 đ` khỏi hàm `SUM`)*. | **`PRIVATE`** |
| **Bộ 3 (`Vin`)** | **Cải tạo Văn phòng Vin Ocean Park (Gia Lâm, Hà Nội)**<br>`docs/Vin/2026.12.07 BG Van phong Vin Ocean Park.xls` | **100% XÂY DỰNG DÂN DỤNG & HOÀN THIỆN NỘI THẤT** (Phá dỡ, Kết cấu thép/bê tông bịt ô thang, Xây trát, Ốp lát, Trần thạch cao, Sơn bả — **KHÔNG CÓ HẠNG MỤC M&E NÀO!**).<br>CAD (`ĐLSH-97-105/`): 3 bản vẽ Kiến trúc `KT-1101_MB.dwg` (mặt bằng `7.00 MB`), `KT-2001_MD.dwg` (mặt đứng `2.22 MB`), `KT-3001_MC.dwg` (mặt cắt `1.81 MB`). | **33 dòng tính tiền** trên sheet `CHào giá` *(sheet `Giá nét` chứa 31 dòng giá vốn nội bộ của cùng dự án)*. | - Tổng in ở dòng `R51 TỔNG CỘNG` sheet `CHào giá`: **`3,448,481,289 đ`** (làm tròn `3,448,481,000 đ`, chưa gồm VAT).<br>- **Tổng thực cộng đủ 33 dòng:** **`3,583,613,201 đ`** *(file Excel chuẩn bị lỗi công thức `SUM` mục Kết cấu bỏ sót dòng chèn thêm `13a Xây tường ngăn phòng = 135,131,912 đ` tại `R30`)*. | **`PRIVATE`** *(Ngoài phạm vi M&E)* |

---

### C.2. Kết quả chạy hệ thống từ bản vẽ CAD so với 3 bộ báo giá chuẩn

Đã chuyển đổi toàn bộ **6 file `.dwg`** trong `docs/` sang `.dxf` bằng `dwg2dxf` trong `me_celery_cad_worker`, chạy `CadParserService` bóc tách hình học, đồng thời kiểm tra đối chiếu với các dự án đã chạy đầy đủ cả pipeline Celery + AI trong PostgreSQL (`PRJ-BG-2026`, `PRJ-BN-2026`, `PRJ-BN-CAD-UAT-2026`, `PRJ-BN-CAD-UNIT-UAT-2026`, `PRJ-VIN-2026`).

> **Cảnh báo minh bạch về dữ liệu có sẵn trong DB:**
> - Trong DB có các dự án `PRJ-BN-UAT-2026` và `PRJ-BN-QUOTE-2026` đạt tổng tiền `2,428,594,543.53 đ` khớp 100% báo giá chuẩn Bắc Ninh, **NHƯNG** kiểm tra JSONB `projects.work_list` xác nhận `with_cad_ids = 0 / 290` — tức là 100% khối lượng và đơn giá của 2 dự án đó được **đọc nguyên xi từ chính file Excel báo giá chuẩn nạp vào qua tính năng `WorkList`**, **không có một con số nào lấy từ bản vẽ CAD**!
> - Tương tự, trong `PRJ-BG-2026`, có duy nhất 1/163 dòng (`1. ỐNG ĐỒNG`) có tiền `429,768,417.58 đ` là do thao tác tay bấm `copy-from-kb` áp giá `Ống đồng Ø15.9` (`232,998.73 đ/m`) cho toàn bộ `1,844.5097m` tổng hợp của 10 đường kính ống đồng.
> - Dưới đây báo cáo trung thực **kết quả tự động thực chất khi chạy từ bản vẽ CAD**, kèm thêm phân tích đối chiếu thủ công từng nhóm đối tượng hình học tương ứng trên bản vẽ để làm rõ sai số của riêng tầng hình học.

#### Bảng tổng hợp độ chính xác tự động (CAD -> BOQ) trên 3 bộ chuẩn

| Chỉ số đo lường (Chạy tự động từ CAD) | Bộ 1: Bắc Giang (`BG` - 1 file DWG) | Bộ 2: Bắc Ninh (`BN` - 2 file DWG Điện & Nước; thiếu CAD ĐHKK) | Bộ 3: Vin Ocean Park (`Vin` - 3 file DWG Kiến trúc `KT`) |
| :--- | :--- | :--- | :--- |
| **Số dòng BOQ báo giá chuẩn (có tính tiền)** | **102 dòng** (2 nhà máy; **51 dòng**/nhà máy; **52 mục** gộp) | **235 dòng** (`B1+B2+B3`) / **157 dòng** (`B1+B2` có CAD) | **33 dòng** (Xây dựng & Hoàn thiện nội thất) |
| **Số dòng BOQ hệ thống sinh ra từ CAD** | **163 dòng** (`145` block + `18` tuyến layer) | **164 dòng duy nhất** (`DIEN`: `106` + `NUOC`: `58`) *(DB `PRJ-BN-2026` nạp lặp `DIEN` 2 lần -> `270` dòng)* | **66 dòng** trên 3 DWG (`MB`: `9` thực thể — bị nhân đôi thành `18` dòng trong DB do race condition; `MD`: `49`; `MC`: `8`) |
| **Số dòng TỰ ĐỘNG KHỚP đúng hạng mục chuẩn** | **0 dòng** | **0 dòng** *(nếu nới lỏng gộp nhóm đèn/công tắc/ổ cắm ở `STATE`, chỉ khớp thô được **1 dòng** đèn downlight `*U264 = 33 cái` nhưng không có tên thương mại)* | **0 dòng** |
| **Số dòng chuẩn bị hệ thống BỎ SÓT (tự động)** | **102 / 102 dòng** (52/52 đầu mục) | **235 / 235 dòng** (hoặc 157/157 dòng ở `B1+B2`) | **33 / 33 dòng** |
| **Số dòng hệ thống SINH THỪA / RÁC không dùng được** | **163 dòng thô** (trong đó **~156 dòng** là block `*Uxxx` vỡ mảnh, nét layer `'0'`, text leader, bu lông; chỉ ~7 dòng chứa tổng hình học liên quan) | **164 dòng thô** (trong đó **~135+ dòng** là nét đứt `i_Dut` `13,138m`, layer `'0'` `4,754m`, cây xanh/quy hoạch/khung/ký hiệu) | **66 dòng** (100% là block lô đất `SH1 BL14`, ký hiệu mặt cắt `*U233..*U245`, trục chữ) |
| **Tổng tiền trước thuế Chuẩn (VNĐ)** | **`2,624,060,514 đ`** (2 NM) / `1,300,423,314 đ` (NM3) | **`2,428,594,549 đ`** (3 hệ) / `1,914,708,803 đ` (`B1+B2`) | **`3,583,613,201 đ`** (cộng thực) / `3,448,481,289 đ` (in trên bảng) |
| **Tổng tiền trước thuế Hệ thống tự động (VNĐ)** | **`0 đ`** *(Chế độ `PRIVATE` tự động = `0 đ`; nếu tính cả 1 dòng gán tay từ KB trong DB: `429,768,418 đ`)* | **`0 đ`** ở `PRIVATE` (và `0 đ` ở `STATE` mã tỉnh Bắc Ninh `27`; khi ép mã tỉnh `79` trên `DIEN`, hệ thống ra `500,147,066 đ` nhưng **57% tiền đến từ việc áp nhầm dây điện cho 14.3km nét đứt `i_Dut` & layer `'0'`**) | **`0 đ`** (cả `PRIVATE` lẫn `STATE` mã tỉnh Hà Nội `01`) |
| **Chênh lệch tổng tiền so với chuẩn (%)** | **`-100.00%`** tự động *(hoặc `-83.62%` so với 2 NM nếu tính dòng gán giá tay trong DB)* | **`-100.00%`** ở `PRIVATE` | **`-100.00%`** |
| **Tỷ lệ tự động khớp theo SỐ DÒNG (%)** | **`0.00%`** | **`0.00%`** | **`0.00%`** |
| **Tỷ lệ tự động khớp theo GIÁ TRỊ TIỀN (%)** | **`0.00%`** | **`0.00%`** | **`0.00%`** |

#### Đối chiếu sâu sai lệch khối lượng trên các nhóm đối tượng hình học thực sự có mặt trên CAD (khi đối sánh thủ công bằng mắt kỹ sư)

Vì pipeline tự động không tự nối được tên layer/block thô (`1. BỘ CHIA GAS | *U614`, `C-天15-电-灯具 | *U264`) vào tên thương mại trong báo giá chuẩn nên số dòng tự động khớp bằng `0`. Để đánh giá khách quan riêng **độ chính xác đo đếm hình học của `CadParserService`**, bảng dưới đối chiếu các thực thể CAD tương ứng trực tiếp với hạng mục trong báo giá chuẩn của Bộ 1 (`BG`) và Bộ 2 (`BN`):

| Bộ | Thực thể CAD bóc được (`Layer / Block`) | Khối lượng Hệ thống bóc từ CAD | Hạng mục tương ứng trong Báo giá chuẩn | Khối lượng Chuẩn | Sai lệch tuyệt đối | Sai lệch `%` & Nguyên nhân gốc |
| :---: | :--- | ---: | :--- | ---: | ---: | :--- |
| **BG** | `1. DÀN LẠNH / cset` (gộp thêm `*U613=1`, `5.6D=1`) | **`67.0 cái`** (`69` nếu gộp) | Dàn lạnh Cassette VRF + Cassette cục bộ (NM3: `30+5=35`; NM3+NM5: `30+5+30+3=68`) | **`68.0 dàn`** (2 NM) / `35.0` (NM3) | **`-1.0 cái`** (so với 2 NM) | **`-1.47%`** so với tổng 2 nhà máy (bản vẽ `CN1-2F` vẽ mặt bằng của cả 2 nhà máy; nhưng hệ thống không chia theo ranh giới Nhà máy 3 / Nhà máy 5 và không tách được công suất `7.1kW`..`16.0kW`). |
| **BG** | `1. BỘ CHIA GAS` (`*U614` + `refnet` + `*U619` + `*U633..650`) | **`60.0 cái`** | Bộ chia gas dàn lạnh + dàn nóng (NM3: `26+2=28`; NM3+NM5: `52+4=56`) | **`56.0 bộ`** (2 NM) | **`+4.0 bộ`** | **`+7.14%`** (do 19 block động `*Uxxx` bị vỡ tên, không phân biệt được bộ chia nhánh và ký hiệu ghi chú trên cùng layer). |
| **BG** | `1. DÀN NÓNG / ODU 42K` | **`8.0 cái`** | Tổ dàn nóng VRF + dàn nóng cục bộ (NM3: `3+4=7`; NM3+NM5: `6+6=12`) | **`12.0 tổ/dàn`** (2 NM) | **`-4.0 dàn`** | **`-33.33%`** (1 tổ VRF 40–52HP ghép từ nhiều module đơn hoặc dàn nóng cục bộ vẽ bằng block `*U` trên layer `'0'`). |
| **BG** | `1. TỦ ĐIỆN` (`*U574=2`, `*U588=1`) | **`3.0 cái`** | Tủ cấp nguồn tầng 2 + Tủ ĐK dàn nóng (NM3+NM5: `2 + 2 = 4`, hoặc tủ nguồn: `2`) | **`4.0 tủ`** (tổng) / `2.0` (tủ nguồn) | **`-1.0 tủ`** (hoặc `+1.0`) | **`-25.00%`** so với tổng 4 tủ (block động `*U574`, `*U588` mất tên gốc). |
| **BG** | `1. ỐNG ĐỒNG` (`1,844.51m`) + `PIPE_VRF` (`514.88m`) + `PQE` (`261.82m`) | **`2,359.39 m`** *(gộp 1 dòng/layer)* | Tổng 10 đường kính ống đồng Ø6.4..Ø44.5 cộng lại (NM3: `879m`; NM3+NM5: `1,848m`) | **`1,848.0 m`** (gộp 10 cỡ, 2 NM) | **`+511.39 m`** *(và sai 100% theo từng cỡ)* | **`+27.67%` tổng gộp**, nhưng **không dùng được để áp giá** vì đơn giá từ `129k/m` (Ø6.4) đến `1.17M/m` (Ø44.5) bị gộp chung vào 1 layer! Khi gán nhầm giá `Ø15.9` trong DB (`1,844.51m` vs chuẩn `469m` 2 NM / `216m` NM3), khối lượng `Ø15.9` sai **`+293.29%`** (2 NM) / **`+753.94%`** (NM3)! |
| **BG** | `1. ỐNG NƯỚC NGƯNG` | **`589.44 m`** *(gộp 1 dòng)* | Ống thoát nước ngưng PVC D27 + D48 + D60 (NM3: `572m`; NM5: `591m`; 2 NM: `1,163m`) | **`1,163.0 m`** (2 NM) / `591.0 m` (NM5) | **`-573.56 m`** (2 NM) / `-1.56 m` (1 NM) | **`-49.32%`** so với 2 NM (hoặc `-0.26%` nếu riêng 1 xưởng, và bị gộp chung cả 3 cỡ D27, D48, D60 vào 1 dòng). |
| **BN** | `C-天15-电-灯具 / *U264` (`DIEN  16.07.26.dwg`) | **`33.0 cái`** | `B1 R103`: Đèn led âm trần 12W lỗ khoét D90 | **`33.0 Bộ`** | **`0.0 cái`** | **`0.00%` (Khớp chính xác số lượng hình học)** — nhưng do tên block là `*U264` trên layer tiếng Trung `C-天15-电-灯具` nên ở `PRIVATE` không khớp được vào dòng báo giá chuẩn. |
| **BN** | `EQUIP-照明 / $equip$00001160` (`DIEN`) | **`129.0 bộ`** | `B1 R101`: Đèn led Panel hộp 48W lắp âm trần (`98 Bộ`) + đèn khu vực phụ | **`98.0 Bộ`** | **`+31.0 bộ`** | **`+31.63%`** (file CAD `DIEN` chứa nhiều mặt bằng/bản vẽ con trong cùng 1 Modelspace mà hệ thống không khoanh vùng bóc tách). |
| **BN** | `0-CAP NUOC` (`NUOC 16.07.26.dwg`) | **`94.95 m`** *(gộp 1 dòng)* | `B2 R13+R14`: Ống cấp PPR D32 (`16.0m`) + PPR D25 (`64.55m`) | **`80.55 m`** (gộp D32+D25) | **`+14.40 m`** | **`+17.88%`** tổng chiều dài ngang, đồng thời không tách được D32 với D25 và thiếu toàn bộ cút/tê/măng sông PPR. |
| **BN** | `i_ThietBi / xb` (`NUOC 16.07.26.dwg`) | **`36.0 cái`** (`45` ở file `DIEN`) | `B2 R75`: Xi bệt + vòi xịt Viglacera V823 | **`10.0 Cái`** | **`+26.0 cái`** | **`+260.00%`** (bản vẽ nền kiến trúc dàn đồng thời nhiều mặt bằng tầng/mặt bằng cải tạo trên cùng Modelspace trên layer `i_ThietBi` không có tiền tố `KT_`). |

---

### C.3. Top 10 dòng sai lệch giá trị lớn nhất mỗi bộ và nguyên nhân gốc

#### 1. Bộ 1 — Bắc Giang (`docs/BG/` — Đối chiếu với chuẩn 2 nhà máy `2,624,060,514 đ`)

| Hạng | Dòng chuẩn / Thực thể | Hạng mục | KL Chuẩn | KL Hệ thống (CAD tự động) | Sai lệch tiền (VNĐ) | Nguyên nhân gốc cụ thể (Quy tắc / Bản vẽ / Thiếu tính năng) |
| :---: | :--- | :--- | ---: | ---: | ---: | :--- |
| 1 | `NM3:R67` + `NM5:R68` | Cáp Cu/XLPE/PVC 4x(1x150) + E120 mm2 | `70 m` | `0 m` (Bỏ sót) | **`-311,341,010 đ`** | **Do bản vẽ & thiếu tính năng:** Tuyến cáp nguồn tổng từ trạm về tủ tầng 2 không vẽ tách layer riêng theo tiết diện trên `CN1-2F.dwg` (layer `POWER` chỉ có `189.74m` cho cáp nhánh dàn nóng `MCA=21A`), và hệ thống không có bộ đọc sơ đồ cấp nguồn / định giá `PRIVATE` tự động. |
| 2 | *(Dòng gán tay DB)* / `NM3:R22+NM5:R23` | `1. ỐNG ĐỒNG` gán thành *Ống đồng Ø15.9 dày 0.81mm* (trong `PRJ-BG-2026`) | `469 m` (`109,276,404 đ`) | `1,844.5097 m` (`429,768,418 đ` khi gán KB) | **`+320,492,014 đ`** *(hoặc `-109,276,404 đ` nếu thuần tự động)* | **Do lỗi gộp layer trong `cad_parser.py:573-588`:** Cả 10 cỡ ống đồng (Ø6.4 đến Ø44.5) đều vẽ chung trên layer `1. ỐNG ĐỒNG` và phân biệt bằng text ghi chú trên tuyến (`G:Ф15.9,L:Ф9.52`...), nhưng parser cộng dồn cả layer thành 1 dòng duy nhất. |
| 3 | `NM3:R69` + `NM5:R70` | Cáp Cu/XLPE/PVC (4x16) + E10 mm2 | `442 m` | `0 m` *(nằm lẫn trong `POWER = 189.74m` UNMAPPED)* | **`-222,964,861 đ`** | **Do thiếu tách tuyến theo text (`cad_parser.py:582`) + thiếu tự gắn giá KB (`tasks.py:258-262`):** Layer `POWER` gộp mọi lộ cáp nguồn dàn nóng thành 1 dòng `UNKNOWN` đơn giá `0 đ`. |
| 4 | `NM3:R70` + `NM5:R71` | Cáp Cu/XLPE/PVC (4x4) + E2.5 mm2 | `924 m` | `0 m` (Bỏ sót) | **`-150,964,164 đ`** | **Cùng nguyên nhân:** Cáp cấp nguồn dàn lạnh/hút ẩm không được tách tiết diện từ text ghi chú hoặc không vẽ thành layer riêng; không có quy tắc suy diễn dây nguồn theo tuyến ống. |
| 5 | `NM3:R49` + `NM5:R50` | Tủ cấp nguồn có công tơ tính tiền điện riêng cho tầng 2 | `2 tủ` | `0 tủ` *(bị vỡ thành `1. TỦ ĐIỆN \| *U574 = 2 cái`, `0 đ`)* | **`-150,248,427 đ`** | **Do LibreDWG + `cad_parser.py:849`:** Dynamic block tủ điện bị biến thành `*U574` không giải được tên gốc và không có cơ chế tự động khớp/áp giá `PRIVATE` từ KB. |
| 6 | `NM3:R29` + `NM5:R30` | Ống đồng 44,5 dày 1,5mm, kèm bảo ôn dày 25mm | `128 m` | `0 m` *(bị gộp vào `1. ỐNG ĐỒNG` / `PIPE_VRF`)* | **`-149,825,956 đ`** | **Do `cad_parser.py:534-588`:** Không cắt mạng lưới polyline theo nhãn kích thước ống đồng ghi cạnh từng đoạn nhánh VRF. |
| 7 | `NM3:R24` + `NM5:R25` | Ống đồng Ø22.2 dày 1.2mm, kèm bảo ôn dày 25mm | `208 m` | `0 m` *(bị gộp vào `1. ỐNG ĐỒNG`)* | **`-105,117,109 đ`** | **Do `cad_parser.py:534-588`:** Gộp chung toàn bộ đường kính trên cùng layer + không tách đường ống hơi và ống lỏng đi song song. |
| 8 | `NM3:R68` | Cáp Cu/XLPE/PVC (4x25) + E16 mm | `127 m` | `0 m` (Bỏ sót) | **`-99,150,764 đ`** | **Do thiếu đọc sơ đồ điện & tách tiết diện cáp nguồn** trên layer `POWER`. |
| 9 | `NM3:R20` + `NM5:R21` | Ống đồng Ø9.5 dày 0.81mm, kèm bảo ôn dày 19mm | `442 m` | `0 m` *(bị gộp vào `1. ỐNG ĐỒNG`)* | **`-73,829,092 đ`** | **Do `cad_parser.py:534-588`:** Không đọc nhãn `L:Ф9.52` để nhân chiều dài nhánh có ống lỏng Ø9.52. |
| 10 | `NM3:R32` + `NM5:R33` | Phụ kiện ống đồng (`gói`) | `2 gói` | `0 gói` (Bỏ sót) | **`-72,431,738 đ`** | **Do thiếu tính năng sinh hạng mục vật tư phụ đi kèm từ CAD (`Phần B.3` / `D.3`):** Phụ kiện dạng `gói`/`lô` không tồn tại dưới dạng hình học trên CAD và hệ thống chưa có quy tắc tự sinh theo `%` nhóm ống đồng khi bóc từ CAD. |

#### 2. Bộ 2 — Bắc Ninh (`docs/BN/` — Đối chiếu với chuẩn `2,428,594,549 đ`)

| Hạng | Dòng chuẩn / Thực thể | Hạng mục | KL Chuẩn | KL Hệ thống (CAD tự động) | Sai lệch tiền (VNĐ) | Nguyên nhân gốc cụ thể (Quy tắc / Bản vẽ / Thiếu tính năng) |
| :---: | :--- | :--- | ---: | ---: | ---: | :--- |
| 1 | `B1 R63` | Cáp Cu/XLPE/PVC/DSTA/PVC 4x95mm2 (Cadisun) | `150.0 m` | `0 m` *(layer `capdienngam` chỉ bóc ra `0.35m`, `0 đ`)* | **`-322,328,565 đ`** | **Do bản vẽ & thiếu tính năng:** Cáp ngầm tổng 4x95mm2 tính theo tuyến ngoài nhà + dự phòng đầu cáp, không vẽ đủ tỷ lệ 1:1 trên layer riêng và `PRIVATE` mode không tự gắn đơn giá KB. |
| 2 | *(Dòng sinh thừa CAD)* | Layer `i_Dut` trên `DIEN` (`11,750.69m`) + `NUOC` (`1,387.47m`) bị AI gán mã `BB.21101` *Rải dây điện <=2.5mm2* | `0 m` | **`13,146.57 m`** *(khi áp giá tỉnh `79` trên `DIEN` sinh khống `246,823,338 đ`!)* | **`+246,823,338 đ`** *(ở `STATE` tỉnh 79)* | **Do lỗi kép bộ lọc layer (`cad_parser.py:32-100`) + AI RAG cưỡng bức (`ai_mapper.py:217-297`):** Layer nét đứt kiến trúc `i_Dut` không bị lọc bỏ, sau đó vì `NormCatalog` chỉ có duy nhất 1 mã đơn vị `m`/`100m` là `BB.21101` nên LLM gán cả 11.75 km nét đứt thành dây điện! |
| 3 | `B1 R77` | Máng cáp sơn tĩnh điện W50xH50, tôn dày 1.2mm có nắp | `1,190.14 m` | `0 m` (Bỏ sót / nằm lẫn layer không tên chuẩn) | **`-187,280,430 đ`** | **Do bản vẽ `DIEN  16.07.26.dwg` đặt tên layer tự do (`DAY DIEN`, `0`, `Level 38`) + thiếu phân tích kích thước máng cáp.** |
| 4 | `B1 R65` | Cáp Cu/XLPE/PVC/DSTA/PVC 4x10mm2 (Cadisun) | `515.80 m` | `0 m` (Bỏ sót) | **`-143,021,896 đ`** | **Do gộp tuyến cáp vào layer chung và không có quy tắc tách lộ cáp từ sơ đồ nguyên lý.** |
| 5 | `B3-DHKK R13` *(đại diện toàn bảng B3)* | Dàn nóng trung tâm Daikin VRV IVs 5HP `RXYMQ5BVM` *(cùng 77 dòng còn lại của `B3-DHKK` = `513.89M đ`)* | `2.0 Dàn` | `0 Dàn` (Thiếu bản vẽ) | **`-123,080,800 đ`** *(toàn B3: `-513,885,746 đ`)* | **Do thiếu dữ liệu đầu vào trong `docs/BN/`:** Thư mục `docs/BN` chỉ có `3.Điện` và `4.nước`, **không có thư mục bản vẽ CAD Điều hòa thông gió** cho bảng `B3-DHKK`. |
| 6 | `B1 R97` | Đào đất đặt đi ngầm ống gen HDPE | `391.0 m` | `0 m` (Bỏ sót) | **`-97,750,000 đ`** | **Do thiếu quy tắc sinh công tác xây dựng phụ trợ (đào/lấp rãnh cáp ngầm)** đi kèm tuyến ống ngầm. |
| 7 | `B1 R107` | Cột đèn cao áp H=8m, cần 1.5m | `12.0 Cột` | `0 Cột` *(vỡ thành nhiều layer polyline `TRU DEN`, `TONEN`, `DUONG` bị cộng đoạn đứng trần nhà 5.6m!)* | **`-92,921,215 đ`** | **Do hình vẽ cột đèn ngoài nhà không đóng thành 1 block chuẩn tên rõ ràng** và bị hàm `_infer_category` hiểu nhầm là tuyến dây chiếu sáng trong nhà. |
| 8 | `B1 R101` | Đèn led Panel hộp 48W lắp âm trần (`Kingled PLH-48SS-6060T`) | `98.0 Bộ` | `129.0 bộ` trên `EQUIP-照明 \| $equip$00001160` (`0 đ` ở `PRIVATE`) | **`-64,800,749 đ`** *(KL lệch `+31.6%`)* | **Do đa mặt bằng trong 1 Modelspace (`cad_parser.py:472`) + thiếu tự khớp ngữ nghĩa sang KB (`tasks.py:258`):** Đếm thừa `+31 bộ` từ mặt bằng phụ trên cùng file DWG và để đơn giá `0 đ` ở chế độ `PRIVATE`. |
| 9 | `B1 R67` & `B1 R72` | Dây đơn `Cu/PVC 1x4mm2` (`2,124.28m`) & `Dây tiếp địa 1x4mm2` (`2,124.28m`) | `4,248.55 m` (2 dòng) | `0 m` *(chỉ đo 1 lần đường tâm `DAY DIEN = 2,388.85m`, `0 đ`)* | **`-128,393,460 đ`** (`64.20M × 2`) | **Do thiếu hoàn toàn bảng quy tắc nhân số sợi dây đơn + dây tiếp địa từ tuyến ống/máng (`Phần B.3`).** |
| 10 | `B1 R76` | Máng cáp sơn tĩnh điện W250xH50, tôn dày 1.2mm có nắp | `220.49 m` | `0 m` (Bỏ sót) | **`-60,939,516 đ`** | **Do không bóc tách kích thước máng cáp `W250xH50` và không tự gắn giá thương mại.** |

#### 3. Bộ 3 — Vin Ocean Park (`docs/Vin/` — Đối chiếu với chuẩn `3,583,613,201 đ`)

> **Ghi chú kiểm toán quan trọng (Mục C.4):** Bộ `Vin` không thể khớp được bằng một phần mềm bóc tách M&E vì **cả báo giá chuẩn lẫn 3 bản vẽ `KT-1101_MB.dwg`, `KT-2001_MD.dwg`, `KT-3001_MC.dwg` đều là hồ sơ Phá dỡ - Kết cấu - Xây trát - Hoàn thiện nội thất (0% M&E)**, tính theo diện tích `m²`, thể tích `m³`, khối lượng thép `kg`, số `lỗ` khoan cấy Ramset và số `chuyến` xe đổ trạc. Tuy nhiên, hệ thống **không hề phát hiện hay cảnh báo bản vẽ trái chuyên ngành** mà vẫn chạy bóc ra 66 dòng rác và thậm chí AI còn gán nhầm 2 block kiến trúc thành đèn LED và công tắc điện!

| Hạng | Dòng chuẩn (`CHào giá`) | Hạng mục báo giá chuẩn | KL & ĐVT Chuẩn | KL Hệ thống (CAD) | Sai lệch tiền (VNĐ) | Nguyên nhân gốc cụ thể |
| :---: | :--- | :--- | ---: | ---: | ---: | :--- |
| 1 | `R38` (Mục 19) | Lát nền gạch 800x800mm bằng keo dán gạch chuyên dụng | `1,961.93 m2` | `0` | **`-703,351,905 đ`** | Lõi `cad_parser.py` chỉ đếm `INSERT` (`cái`) và đo chiều dài `m`, không có thuật toán tính diện tích vùng kín / `HATCH` (`m²`) và ngoài phạm vi M&E. |
| 2 | `R34` (Mục 16) | Trát tường trong nhà dày 1.5–2cm, vữa mác 75# | `1,811.45 m2` | `0` | **`-473,277,594 đ`** | Ngoài phạm vi M&E; hơn nữa bộ lọc `ARCH_IGNORED_TOKENS` chủ động loại bỏ tường kiến trúc (`tuong`, `wall`) và không nhân chiều cao tường ra `m²`. |
| 3 | `R35` (Mục 17) | Cán nền sàn bằng vữa xi măng dày trung bình 3cm | `1,989.20 m2` | `0` | **`-458,053,939 đ`** | Không hỗ trợ bóc diện tích sàn `m²`; toàn bộ mặt bằng căn hộ trong `KT-1101_MB.dwg` còn nằm gọn trong block lồng `SH1 BL14` không được bung (`cad_parser.py:472`). |
| 4 | `R43` (Mục 22) | Trần phẳng thạch cao khung xương Hà Nội dày 9mm | `1,961.81 m2` | `0` | **`-431,597,936 đ`** | Không bóc diện tích trần `m²`; ngoài phạm vi M&E. |
| 5 | `R11` (Mục 4) | Phá dỡ tường xây gạch <=110mm | `1,554.27 m2` | `0` | **`-217,597,968 đ`** | Không phân biệt nét tường phá dỡ và không tính diện tích `m²`. |
| 6 | `R19` (Mục 9) | Khoan cấy thép D<14, bơm keo Ramset Epcon G5 Pro | `4,664.00 lỗ` | `0` | **`-140,328,100 đ`** | Hạng mục kết cấu suy diễn từ chi tiết dầm/sàn liên kết, không có trong 3 bản vẽ kiến trúc `KT` và ngoài phạm vi M&E. |
| 7 | `R30` (Mục 13a) | Xây tường ngăn phòng bằng gạch chỉ, vữa mác 75# | `30.84 m3` | `0` | **`-135,131,912 đ`** | Không hỗ trợ thể tích xây `m³` *(lưu ý: ngay cả dòng `TỔNG CỘNG` của file Excel chuẩn cũng cộng sót dòng `13a` này!)*. |
| 8 | `R21` (Mục 11) | Gia công lắp dựng cốt thép sàn đổ thêm bịt ô cầu thang | `4,100.00 kg` | `0` | **`-125,562,500 đ`** | Không có bản vẽ kết cấu thép (`KC`) và lõi parser không bóc thống kê cốt thép (`kg`). |
| 9 | `R37` (Mục 18) | Trát cạnh ô thang, cạnh cột vị trí phá dỡ, cạnh cửa | `497.90 md` | `0` | **`-122,176,445 đ`** | Ngoài phạm vi M&E. |
| 10 | `R46` (Mục 25) | Sơn dầm, trần, cột, tường trong nhà không bả (Sunpro bóng) | `1,250.75 m2` | `0` | **`-112,567,878 đ`** | Ngoài phạm vi M&E; không tính diện tích sơn `m²`. |

---

### C.4. Minh bạch các trường hợp thiếu dữ liệu / lệch miền đối chứng

1. **Bộ 2 (`BN`):** Báo giá chuẩn có 3 bảng (`B1` Điện, `B2` Cấp thoát nước, `B3` ĐHKK = `2,428.59M đ`), nhưng thư mục `docs/BN/` **thiếu hoàn toàn bản vẽ CAD của phần Điều hòa thông gió (`B3-DHKK`, 78 dòng = `513.89M đ`)**. Ngoài ra, tiêu đề bên trong sheet `B2-CAP THOAT` ghi *"HẠNG MỤC: CẤP THOÁT NƯỚC - DỰ ÁN: VILLA VƯỜN ĐÀO"* (khác tên dự án Toàn Cầu Plaza Bắc Ninh ở `TONG HOP` và `B1`), cho thấy bản thân file báo giá chuẩn `BN` cũng là file ghép từ dự án khác.
2. **Bộ 3 (`Vin`):** Cả file Excel báo giá lẫn 3 file `.dwg` (`KT-1101_MB`, `KT-2001_MD`, `KT-3001_MC`) đều là **100% Xây dựng & Hoàn thiện nội thất kiến trúc**, không có bất kỳ bản vẽ hay dòng báo giá M&E nào.
3. **Bộ 1 (`BG`):** Báo giá chia làm 2 sheet giống hệt cấu trúc cho `Nhà máy số 3` và `Nhà máy số 5`, trong khi `docs/BG/` chỉ có 1 file DWG `CN1-2F New layout - A1 - Rev 12026.11.21.dwg` (số lượng cassette = `67` và bộ chia gas = `60` trên bản vẽ này khớp xấp xỉ **tổng của cả 2 nhà máy gộp lại**: `68` cassette và `56` bộ chia gas).

---

### C.5. Script benchmark tự động: hiện trạng và đề xuất thiết kế

- **Hiện trạng (`[CHƯA CÓ]`):** Đã rà soát toàn bộ `backend/tests/`, `backend/scripts/` và `scripts/` — chưa có bất kỳ script nào tự động chạy bóc tách các bản vẽ trong `docs/BG`, `docs/BN`, `docs/Vin` để chấm điểm đối chiếu với 3 file Excel báo giá chuẩn.
- **Đề xuất nơi đặt và cách viết:**
  1. **Nơi đặt:**
     - Manifest chuẩn hóa dữ liệu đối chứng: `docs/benchmarks/ground_truth_manifest.json` (khai báo từng bộ chuẩn, danh sách file DWG, sheet Excel chuẩn, cột dữ liệu, phạm vi hệ thống có CAD và bảng từ điển đồng nghĩa chuẩn hóa tên hạng mục).
     - Script thực thi CLI & cổng kiểm thử CI: `backend/scripts/benchmark_accuracy.py` (kèm cờ `--fail-under-row-recall`, `--output-md docs/benchmarks/latest_report.md`).
  2. **Cách viết (4 bước độc lập, không làm bẩn DB thật):**
     - *Bước 1 (Parse Ground Truth):* Tái sử dụng `parse_work_list_workbook()` (`work_list.py:72`) để trích xuất danh sách dòng `billable` chuẩn `(item_name, spec, unit, qty, unit_price, amount)` và kiểm tra chéo tổng tiền thực cộng so với ô `SUM` cuối bảng.
     - *Bước 2 (Run CAD -> BOQ Pipeline in-memory/temp transaction):* Gọi `DwgConverterService.convert_dwg_to_dxf()` -> `CadParserService.parse_dxf_file()` -> pipeline AI/KB mapping trong một DB transaction `ROLLBACK` (tránh tạo rác trong bảng `projects`).
     - *Bước 3 (Bipartite Matching 2 tầng):* Khớp dòng hệ thống với dòng chuẩn cùng nhóm đơn vị (`are_units_compatible` tại `units.py:74`) bằng điểm kết hợp `0.7 * cosine(qwen3_embedding) + 0.3 * token_jaccard` (giải thuật Hungarian `scipy.optimize.linear_sum_assignment`, ngưỡng `>= 0.78`) để phân loại rõ: *Matched*, *Missed (FN)*, *Extra/Noise (FP)*.
     - *Bước 4 (Xuất chỉ số định lượng):* Tính tự động `Row Precision`, `Row Recall`, `Row F1`, `MAPE` / `WMAPE` của khối lượng trên tập dòng khớp, `Value Match %`, `Total Pre-tax Error %` và xuất bảng Top-10 dòng sai số tiền lớn nhất ra Markdown/JSON.

---

## PHẦN D. TẦNG AI DỰ ĐOÁN DANH MỤC & ĐƠN GIÁ

### D.1. Kho dự án cũ (`HistoricalQuote` / `HistoricalQuoteItem`): số lượng, định dạng và chất lượng

Truy vấn trực tiếp bảng `historical_quotes` và `historical_quote_items` trên `me_postgres` (`[ĐÃ CHẠY THẬT]`):

| STT | Tên hồ sơ trong KB (`project_name`) | Định dạng gốc | Ngày báo giá | Số dòng đã nạp | Tổng tiền ghi nhận | Đánh giá chất lượng dữ liệu thực tế trong KB |
| :---: | :--- | :---: | :---: | ---: | ---: | :--- |
| 1 | `BG Dieu Hoa Nha May Bac Giang` | `.xlsx` | `2026-12-02` | **102 dòng** (`100%` có vector) | `2,624,060,514.19 đ` | **Trung bình - Lặp & Thiếu cột `specification`:** Nạp cả 2 sheet `Nhà máy số 3` (51 dòng) và `Nhà máy số 5` (51 dòng trùng hệt đơn giá -> gây nhân đôi trọng số khi tìm kiếm); `102/102` dòng bị `specification = NULL` (do thông số nằm chung trong cột Tên, còn cột Xuất xứ được map vào `brand_origin`); có `20` dòng `material_unit_price = 0` do chủ đầu tư cấp thiết bị. |
| 2 | `ME Toan Cau Plaza Bac Ninh` | `.xls` (BIFF8, đọc qua `xlrd`) | `2026-11-21` | **285 dòng** (`100%` có vector) | `2,541,516,471.36 đ` | **Khá nhưng lẫn giá linh kiện tủ:** Nạp `B1` (121 dòng), `B2` (75 dòng), `B3` (89 dòng). Bao gồm cả **44 dòng vật tư con của tủ điện** (lấy từ cột *Đơn giá nét* ẩn bên phải dù cột *Thành tiền* chính để trống), làm `total_amount` trong KB cao hơn tổng báo giá thực (`2,428.59M đ`) là `112.92M đ`. |
| 3 | `Van phong Vin Ocean Park` | `.xls` (BIFF8, đọc qua `xlrd`) | `2026-12-07` | **64 dòng** (`100%` có vector) | `6,620,663,884.08 đ` | **Ô NHIỄM DỮ LIỆU NGHIÊM TRỌNG:**<br>1) Hệ thống nạp **cả sheet `Giá nét` (31 dòng giá vốn nội bộ) LẪN sheet `CHào giá` (33 dòng giá bán cho khách)** của cùng một công trình vào chung kho mà không gắn nhãn phân biệt (ví dụ *Phá dỡ cầu thang* vừa có dòng `2,500,000 đ` vừa có dòng `2,950,000 đ`, tổng tiền bị cộng đúp lên `6.62 tỷ`!).<br>2) Cả 64 dòng đều là công tác xây trát/ốp lát dân dụng, không phải M&E. |

- **Tổng kết kho KB:** Đang có **3 file**, **451 dòng** (`100%` có vector `1536d` và `search_vector` tiếng Việt). Tuy nhiên, **cả 3 file trong KB chính là 3 file báo giá chuẩn trong thư mục `docs/`** (hiện có **0 dự án lịch sử độc lập** ngoài tập benchmark!).

---

### D.2. Khi dự án CHỈ CÓ CAD (không có List công việc): AI đề xuất được bao nhiêu đầu mục?

> **Sự thật kiến trúc (`backend/app/workers/tasks.py:173-265` & `ai_mapper.py:132-159`):** Hệ thống **CHƯA CÓ tầng AI sinh danh mục BOQ hoàn chỉnh từ bản vẽ CAD**. Khi chỉ nạp CAD:
> 1. Hệ thống tạo đúng **1 dòng `BoqItem` cho mỗi cụm `(layer, block)` hoặc `layer` polyline** bóc được.
> 2. `AiMapperService` **chỉ tìm kiếm trong bảng `norm_catalogs` (hiện chỉ có 5 mã định mức đèn/công tắc/ổ cắm/dây `<=2.5mm2`)** — hoàn toàn **không tra cứu sang 451 dòng của `HistoricalQuoteItem` (KB)**!
> 3. Bất kỳ thực thể nào không khớp 5 mã định mức trên sẽ bị đổ nguyên chuỗi thô `"<Tên Layer> | <Tên Block> | <Chữ gần nhất>"` vào cột mô tả BOQ với mã `UNMAPPED` và đơn giá `0 đ`.

Kết quả thống kê thực tế từ DB trên cả 3 bộ chuẩn khi chỉ nạp CAD:

| Bộ chuẩn (Chỉ nạp CAD) | Số đầu mục hệ thống sinh ra | Số đầu mục AI ánh xạ ra tên công tác (`AI_RAG`) | Đánh giá ĐÚNG / THIẾU / THỪA so với danh mục chuẩn |
| :--- | :---: | :---: | :--- |
| **1. Bắc Giang (`BG` - 1 DWG ĐHKK)** | **163 dòng** | **0 dòng** ở `PRJ-BG-2026` (`162 UNMAPPED` + `1` gán tay). *(Thử live với tỉnh `79`: AI gán **1 dòng sai** — biến block hộp kỹ thuật `*U566` `600*150*1200` thành `BA.11205` Đèn LED panel văn phòng!)* | - **Đúng tên danh mục chuẩn:** **`0` mục**.<br>- **Thiếu:** **`52 / 52`** đầu mục chuẩn (100% đầu mục ĐHKK & cáp nguồn).<br>- **Thừa / Nhiễu:** **`163` dòng** tên layer/block thô (`0 \| *U565`, `TO \| E-Bolt-D12`...). |
| **2. Bắc Ninh (`BN` - 2 DWG Điện & Nước)** | **164 dòng duy nhất** (`DIEN`: `106`, `NUOC`: `58`) | **`45` dòng** (`DIEN`: `34` dòng; `NUOC`: `11` dòng) — tất cả đều bị ép vào đúng 5 mã định mức đèn/ổ cắm/dây `<=2.5mm2`! | - **Đúng bản chất nhóm thiết bị:** **`14` dòng block trên `DIEN`** thực sự là đèn/công tắc/ổ cắm (nhưng bị tách vụn theo từng block `*U159..*U264` và gộp chỉ còn 4 tên định mức chung, không phân biệt được 19 dòng quy cách đèn/công tắc thực tế của bảng `B1`).<br>- **Ánh xạ SAI hoàn toàn (Ảo giác AI):** **`31 / 45` dòng AI gán sai**, gồm **11/11 dòng ở bản vẽ `NUOC`** (gán đường bao đất `@bodat`, `Level 10`, nét đứt `i_Dut` thành dây điện `BB.21101`; gán block vệ sinh thành đèn panel `BA.11205`!) và **~20 dòng polyline ở `DIEN`** (gán `11,750m` nét đứt `i_Dut`, layer `'0'`, `Level 38`, `i_kyhieu` thành dây điện `BB.21101`).<br>- **Thiếu:** **`>220 / 235`** dòng chuẩn (100% tủ điện, cáp lực, máng cáp, ELV, cấp thoát nước, ĐHKK).<br>- **Thừa / Nhiễu:** **`~150` dòng**. |
| **3. Vin Ocean Park (`Vin` - 1 DWG `MB` trong DB / 3 DWG tổng)** | **9 thực thể** *(18 dòng lặp trong DB; 66 dòng nếu chạy đủ 3 DWG)* | **`2` dòng** (`4` dòng lặp trong DB): gán block lô đất kiến trúc `SH1 BL14` thành *Đèn LED âm trần `BA.11101`* và block `SH1.3` thành *Công tắc điện `BA.12101`*! | - **Đúng:** **`0` mục**.<br>- **Thiếu:** **`33 / 33`** đầu mục chuẩn.<br>- **Thừa / Ảo giác:** **`100%` số dòng sinh ra** (`18` dòng DB / `66` dòng cả 3 DWG). |

---

### D.3. Hạng mục đi kèm (dây đơn, đế âm, đai treo, vật tư phụ, công tác lắp đặt): đề xuất đúng bao nhiêu `%`?

Thống kê tỷ trọng thực tế của 5 nhóm hạng mục đi kèm trong 3 bộ chuẩn và kiểm thử trực tiếp khả năng tự đề xuất của hệ thống ở cả 2 chế độ:

| Bộ chuẩn | Tổng số dòng hạng mục đi kèm trong báo giá chuẩn (và tỷ trọng tiền) | Chế độ 1: Chỉ có CAD (`%` đề xuất đúng) | Chế độ 2: Đã có List tên đầu việc nhưng để trống KL (`suggest_accessories` tại `draft_quote.py:220`) |
| :--- | :--- | :---: | :--- |
| **1. Bắc Giang (`BG`)** | **38 / 102 dòng (`37.25%` số dòng; `474,627,421 đ` = `18.09%` tổng tiền)**:<br>- Vật tư phụ & phụ kiện ống đồng, bảo ôn, ga R410A: `16` dòng (`285.34M`)<br>- Đai treo / giá đỡ dàn nóng, dàn lạnh, ống đồng: `8` dòng (`83.65M`)<br>- Công tác lắp đặt, cẩu máy lên mái, thử kín: `14` dòng (`105.63M`) | **`0.00%`** (`0 / 38` dòng) | **`0.00%`** (`0 / 38` dòng — không có dòng nào là `tai kẹp panel` hay `đế âm`). |
| **2. Bắc Ninh (`BN`)** | **47 / 235 dòng (`20.00%` số dòng; `488,243,618 đ` = `20.10%` tổng tiền)**:<br>- Dây đơn `Cu/PVC 1x1.5..1x6mm2` & tiếp địa: `9` dòng (`231.85M`)<br>- Đế âm / hộp chia ngả / tai kẹp đèn panel: `3` dòng (`9.46M`)<br>- Đai treo / phụ kiện kẹp ống, quang treo, giá đỡ bơm: `9` dòng (`23.56M`)<br>- Vật tư phụ (vít nở, băng keo, dây thít...): `19` dòng (`204.26M`)<br>- Công tác lắp đặt / cài đặt / cắt đục / đào rãnh: `7` dòng (`19.12M`) | **`0.00%`** (`0 / 47` dòng) | - **Có đề xuất theo quy tắc:** **`2 / 47` dòng (`4.26%`)**.<br>- **Đề xuất ĐÚNG CHÍNH XÁC 100% khối lượng:** **`1 / 47` dòng (`2.13%`)** — dòng `B1 R102 Tai kẹp lắp âm đèn led panel`: hệ thống đề xuất **`98 bộ`**, khớp chuẩn **`98 bộ`**.<br>- **Đề xuất GẦN ĐÚNG (lệch `+6.49%`):** **`1 / 47` dòng** — dòng `B1 R120 Đế âm/ đế nổi cho ổ cắm công tắc`: hệ thống cộng tất cả dòng bắt đầu bằng `"ổ cắm"`/`"công tắc"` ra **`82 cái`** so với chuẩn **`77 cái`** (thừa `+5 cái` do cộng lẫn `3` ổ cắm mạng RJ45 và `2` ổ cắm điện thoại ở phần Điện nhẹ).<br>- **Không đề xuất được:** **`45 / 47` dòng (`95.74%`)** gồm 100% dây đơn, đai treo, hộp chia ngả, vật tư phụ lô và nhân công biện pháp. |
| **3. Vin (`Vin`)** | **2 / 33 dòng (`6.06%` số dòng; `102,484,270 đ` = `2.86%` tổng tiền)**:<br>- Bốc trạc vận chuyển xe 5 tấn & vận chuyển vật tư lên sàn: `2` dòng | **`0.00%`** (`0 / 2` dòng) | **`0.00%`** (`0 / 2` dòng). |

---

### D.4. Cơ chế gắn đơn giá, cảnh báo `>180 ngày` và hiển thị độ tương đồng dự án

1. **Nguồn gắn đơn giá hiện có:**
   - **Chế độ `STATE` (`calculator.py:251-368`):** Tra bảng `unit_prices` theo `(resource_code, province_code, effective_from <= pricing_date <= effective_to)` cho từng mã hao phí VL/NC/M trong `NormCatalog`. *(Hiện DB chỉ có 10 đơn giá của duy nhất `province_code='79'` TP.HCM; chọn tỉnh khác như Bắc Giang `24`, Bắc Ninh `27`, Hà Nội `01` đều ra `0 đ`)*.
   - **Chế độ `PRIVATE`:**
     - Khi bóc tách từ CAD: **Mặc định `0 đ`** (hệ thống không tự động gán giá KB). Người dùng phải bấm nút kính lúp trên từng dòng BOQ mở `KbDrawer`, tìm kiếm Hybrid RAG (`0.75 * vector_cosine + 0.25 * FTS_rank`, `quote_kb_service.py:293-336`) rồi bấm `"Áp dụng giá"` (`POST /api/v1/boq/{id}/copy-from-kb/{kb_item_id}`).
     - Khi nạp List công việc Excel (`draft_quote.py:22-39, 101-113`): Nếu dòng Excel chưa có giá, hàm `draft_kb_price` chỉ tự điền giá khi tìm thấy trong KB các dòng trùng khít chuỗi chuẩn hóa `(item_name, unit, group_title)` và tất cả các dòng trùng đó có **duy nhất 1 cặp giá `(material_unit_price, labor_unit_price)`** không mâu thuẫn.

2. **Cảnh báo đơn giá cũ `>180 ngày` (`[ĐÃ CHẠY THẬT]`):**
   - **Mã nguồn:** `OUTDATED_THRESHOLD_DAYS = 180` tại `backend/app/services/quote_kb_service.py:31, 324` (`is_outdated = (date.today() - row.quote_date).days > 180`), `draft_quote.py:111-112` và hiển thị nhãn cam `"⚠ Giá cũ >6 tháng"` kèm hộp cảnh báo trượt giá trên giao diện `frontend/src/components/KbDrawer.tsx:272-276, 294-299`.
   - **Kiểm chứng thực tế:** Vì cả 3 báo giá trong DB hiện có ngày `2026-11-21`..`2026-12-07` (`<180 ngày`), đã chạy test thực tế trong DB transaction `ROLLBACK`: cập nhật tạm `quote_date = 2026-05-25` (cách `>180 ngày`) và gọi `QuoteKnowledgeBaseService.search_similar_items("Ống đồng Ø15.9")` -> kết quả trả về chính xác **`is_outdated = True`** (`similarity_score = 0.6461`), sau đó `ROLLBACK` trả nguyên trạng DB.

3. **Hiển thị độ tương đồng dự án (`[MỘT PHẦN]`):**
   - Trong `KbDrawer.tsx:279-289`, giao diện đã hiển thị `project_name`, `quote_date` và huy hiệu **`"Khớp {Math.round(kb.similarity_score * 100)}%"`**, nhưng đây là **độ tương đồng câu chữ/vector của từng dòng hạng mục (`item-level similarity`)**, **chưa có chỉ số độ tương đồng cấp dự án (`project-level similarity`** theo quy mô, loại hình nhà máy/văn phòng, địa phương).
   - Ngoài ra, ở luồng `WorkListPanel.tsx:800-818` gọi `GET /api/v1/projects/{id}/work-list/price-suggestions` (`work_lists.py:273-298`), API này chỉ tìm chuỗi `ILIKE` đơn giản và **không trả về `similarity_score` cũng không trả về cờ cảnh báo `is_outdated` `>180 ngày`**.

---

### D.5. `MappingMemory`: số bản ghi hiện có, khả năng áp dụng cho dự án sau và kiểm thử tự động

- **Số bản ghi hiện đang lưu trong DB:** **`1` bản ghi duy nhất** trong bảng `mapping_memories` (truy vấn thực tế trên `me_postgres`):
  - `id = 0500fbda-...`, `project_id = NULL` (quy tắc dùng chung toàn hệ thống), `entity_type = 'BLOCK'`, `layer_pattern = 'ME_CHIEU_SANG'`, `block_name_pattern = 'DEN_PANEL_40W'`, `text_keyword = NULL` -> ánh xạ tới mã định mức `BA.11205` (*Lắp đặt đèn tuýp LED / panel 600x600 chiếu sáng văn phòng*), `hit_count = 3`, `created_by = 'QS_Engineer'`.
- **Áp dụng cho dự án sau đã hoạt động thật chưa? (`[ĐÃ CHẠY THẬT]` cho chế độ `STATE`, nhưng `[MỘT PHẦN]` về phạm vi):**
  - **Bằng chứng chạy thật:**
    1. Trong DB hiện tại, dự án `PRJ-2026-001` đã có 2 bản ghi `boq_items` mang `mapping_source = 'MEMORY'` và `confidence_score = 1.0`.
    2. Đã chạy kiểm chứng trực tiếp `AiMapperService.map_entities_batch()` với một `project_id = uuid4()` hoàn toàn mới chứa thực thể `(BLOCK, layer='ME_CHIEU_SANG', block='DEN_PANEL_40W')` trong transaction `ROLLBACK`: hệ thống lập tức trả về **`source = MEMORY`**, **`norm_code = BA.11205`**, **`confidence = 1.0`**, không cần gọi LLM và tăng `hit_count` từ `3` lên `4`.
  - **Hạn chế lớn:** `MappingMemory` chỉ có khóa ngoại `norm_id -> norm_catalogs.id` (`models.py:568-572`), nghĩa là **chỉ nhớ được mã định mức Nhà nước (`STATE`)**, **hoàn toàn không nhớ được tên hạng mục thương mại hay đơn giá `HistoricalQuoteItem` cho các dự án tư nhân (`PRIVATE`)**!
- **Có test tự động chứng minh vòng đời học & tái sử dụng sang dự án sau không?**
  - **Chưa có test tích hợp chứng minh vòng đời thật (`[MỘT PHẦN]`):** Trong `backend/tests/test_cad_norm_units.py:70-78`, test `test_ai_mapper_rejects_incompatible_memory_unit` chỉ dùng `monkeypatch` giả lập hàm `_lookup_memory` để kiểm tra chặn lệch đơn vị; **chưa có bất kỳ test nào kiểm tra luồng `POST /boq/{id}/approve` ghi vào bảng `mapping_memories` rồi tạo dự án thứ hai đọc lại từ DB**.


---

## PHẦN E. KIỂM TOÁN EXCEL XUẤT RA

### E.1. Xuất file thật cho cả 3 bộ chuẩn ở các chế độ phù hợp

Đã gọi trực tiếp REST API đang chạy của hệ thống (`GET /api/v1/projects/{id}/export?mode=PRIVATE|STATE` và `POST /api/v1/projects/{id}/commercial-export`) để xuất **11 file `.xlsx` thật**, sau đó mở và chạy lệnh **`CalculateFull()` bằng Microsoft Excel 2016 COM headless** (`Excel.Application` trên Windows, tương đương LibreOffice headless) rồi đọc kiểm tra từng ô bằng `openpyxl` (`data_only=False` song song với `data_only=True`):

| STT | Bộ chuẩn & Dự án xuất | Chế độ xuất | Tên Sheet thực tế trong file `.xlsx` | Số Sheet | Tổng số ô công thức sống | Số ô lỗi (`#REF!`, `#VALUE!`, `#NAME?`...) | Tổng trước thuế / Trực tiếp Excel tính lại (VNĐ) | Tổng sau thuế VAT 8% Excel tính lại (VNĐ) |
| :---: | :--- | :---: | :--- | :---: | ---: | :---: | ---: | ---: |
| 1 | **Bộ 1 (`BG`)** — `PRJ-BG-2026` (CAD) | `PRIVATE` | `Bang bao gia chao thau`, `Dien giai khoi luong` | **2** | **657** (`494 + 163`) | **0** | `429,768,417.58` | `464,149,890.58` |
| 2 | **Bộ 1 (`BG`)** — `PRJ-BG-2026` (CAD) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **183** (`8 + 12 + 163`) | **0** | `T = 429,768,417.58`<br>`G = 496,932,625.58` | `Gxd = 536,687,235.58` |
| 3 | **Bộ 2 (`BN`)** — `PRJ-BN-2026` (CAD, tỉnh `27`) | `PRIVATE` | `Bang bao gia chao thau`, `Dien giai khoi luong` | **2** | **1,085** (`815 + 270`) | **0** | `0.00` | `0.00` |
| 4 | **Bộ 2 (`BN`)** — `PRJ-BN-2026` (CAD, tỉnh `27`) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **1,245** (`963 + 12 + 270`) | **0** | `0.00` | `0.00` |
| 5 | **Bộ 2 (`BN`)** — `PRJ-BN-CAD-UNIT-UAT-2026` (CAD `DIEN`, tỉnh `79`) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **547** (`429 + 12 + 106`) | **0** | `T = 432,548,401.45`<br>`G = 500,147,065.45` | `Gxd = 540,158,830.45` |
| 6 | **Bộ 2 (`BN`)** — `PRJ-BN-UAT-2026` (Work-list 3 bảng) | `PRIVATE` *(grouped)* | `Tong hop`, `B1-DIEN, DIEN NHE`, `B2-CAP THOAT`, `B3-DHKK`, `Dien giai khoi luong` | **5** | **768** (`14+249+228+267+10`) | **0** | `2,428,594,543.53` | `2,622,882,106.53` |
| 7 | **Bộ 2 (`BN`)** — `PRJ-BN-UAT-2026` (Work-list 3 bảng) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **1,738** (`1716 + 12 + 10`) | **0** | `0.00` | `0.00` |
| 8 | **Bộ 2 (`BN`)** — `commercial-export` (`B1+B2` kèm 2 dòng gián tiếp) | `PRIVATE` *(commercial)* | `Tong hop`, `B1-DIEN, DIEN NHE`, `B2-CAP THOAT` | **3** | **491** (`14 + 249 + 228`) | **0** | `2,029,610,067.27` | `2,191,978,872.27` |
| 9 | **Bộ 3 (`Vin`)** — `PRJ-VIN-2026` (CAD) | `PRIVATE` | `Bang bao gia chao thau`, `Dien giai khoi luong` | **2** | **77** (`59 + 18`) | **0** | `0.00` | `0.00` |
| 10 | **Bộ 3 (`Vin`)** — `PRJ-VIN-2026` (CAD) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **53** (`23 + 12 + 18`) | **0** | `0.00` | `0.00` |
| 11 | **Dự án mẫu** — `PRJ-2026-001` (tỉnh `79`) | `STATE` | `Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong` | **3** | **63** (`23 + 12 + 28`) | **0** | `T = 9,542,400.00`<br>`G = 11,033,686.00` | `Gxd = 11,916,381.00` |

---

### E.2. Kiểm tra chi tiết công thức sống, khớp tổng UI, phép thử sửa ô và cấu trúc Sheet

1. **Công thức sống hay giá trị tĩnh? (`[ĐÃ CHẠY THẬT]` — Dùng công thức sống toàn diện):**
   - `PRIVATE` (`excel_exporter.py:478-503`): Mỗi dòng dùng `=ROUND(F{row}*G{row},2)` (thành tiền vật tư), `=ROUND(F{row}*H{row},2)` (thành tiền nhân công), `=I{row}+J{row}` (tổng dòng); cuối bảng dùng `=SUM(I5:I{n})`, `=ROUND(K{sub}*0.08,0)`, `=K{sub}+K{vat}`.
   - `STATE` (`excel_exporter.py:293-391`): Có quy đổi hệ số đơn vị định mức `=G{row}/100` tại cột ẩn `L` (khi mã định mức tính cho `100m`), dòng hao phí con VL/NC/M dùng `=G{parent}`, `=ROUND(F{r}*L{parent},4)`, `=ROUND(H{r}*I{r},2)`, tổng công tác `=SUM(J{first}:J{last})`, tổng chi phí trực tiếp `=SUMIF($D$5:$D${n},"CÔNG TÁC",$J$5:$J${n})`, và Sheet 2 liên kết chéo sang Sheet 1 bằng `=SUMIF('Du toan chi tiet VL-NC-M'!$D$5:$D${n},"VL",...)`.
   - **2 ngoại lệ nhỏ ghi tĩnh đã phát hiện trong code:**
     - Tại `excel_exporter.py:364-371`: Khi một dự án `STATE` không có bất kỳ dòng nào có `resource_breakdown` (ví dụ `BG_CAD_STATE`), 3 ô `E5:E7` (VL, NC, M) bên Sheet 2 ghi số tĩnh `0.0` thay vì công thức `=SUMIF(...)`.
     - Tại `excel_exporter.py:699`: Ở sheet `Dien giai khoi luong` của dự án nạp từ `WorkList` (`BN_LIST_UAT_PRIVATE`), do `horizontal_qty = 0` và `vertical_qty = 0` nên `total_qty != H + V`, hệ thống ghi số tĩnh vào cột `Tổng KL` thay vì công thức `=G{r}+H{r}` (chỉ có 10/245 dòng có KL=0 mới có công thức `=G+H`).

2. **Tổng trong Excel có khớp tổng trên giao diện / API không? (`[MỘT PHẦN]` — Khớp phần trực tiếp, lệch `0.41 – 0.45 VNĐ` ở tổng sau thuế do quy tắc làm tròn khác nhau):**
   - **Tổng trực tiếp / Trước thuế:** Khớp chính xác tuyệt đối với `BoqTable.tsx:161` và API (`BG_CAD_PRIVATE`: `429,768,417.58 đ` -> UI làm tròn hiển thị `429.768.418 đ`; `BN_CAD_PROV79_STATE`: `T = 432,548,401.45 đ` -> UI hiển thị `432.548.401 đ`; `BN_LIST_UAT_PRIVATE`: `2,428,594,543.53 đ` khớp API).
   - **Phát hiện sai lệch làm tròn dưới 1 đồng ở Tổng sau thuế:** Trong Python (`backend/app/services/calculator.py:422-443, 505`), các khoản chi phí gián tiếp `C, LT, TT, TL` và thuế `VAT` được làm tròn tới **2 chữ số thập phân** (`Decimal("0.01")`), trong khi công thức Excel (`backend/app/services/excel_exporter.py:385-390, 500, 612`) lại dùng **`=ROUND(..., 0)` (0 chữ số thập phân)**:
     - Ví dụ 1 (`BG_CAD_PRIVATE`): API Python trả tổng sau thuế = `464,149,890.99 đ`, còn Excel tính lại `K170` = `464,149,890.58 đ` (lệch `0.41 đ`, làm tròn nguyên lệch `1 đ`).
     - Ví dụ 2 (`BN_CAD_PROV79_STATE`): API Python trả `Gxd = 540,158,830.88 đ`, còn Excel tính lại `E15` = `540,158,830.45 đ` (lệch `0.43 đ`).

3. **Thử nghiệm sửa khối lượng & đơn giá rồi tính lại bằng Microsoft Excel COM (`[ĐÃ CHẠY THẬT]`):**
   - **Phép thử 1 (`BG_CAD_PRIVATE.xlsx`):** Sửa dòng 5 từ `KL=1, ĐG=0` thành `F5 = 10`, `G5 (ĐG Vật tư) = 200,000`, `H5 (ĐG Nhân công) = 50,000` -> gọi `CalculateFull()`:
     - Ô `K5` tự động cập nhật `0 -> 2,500,000`.
     - Tổng trước thuế `K168` tự động tăng đúng `+2,500,000` (`429,768,417.58 -> 432,268,417.58`).
     - Thuế VAT 8% `K169` tăng `+200,000` (`34,381,473 -> 34,581,473`) và Tổng sau thuế `K170` tăng đúng **`+2,700,000`** (`464,149,890.58 -> 466,849,890.58`).
   - **Phép thử 2 (`BN_CAD_PROV79_STATE.xlsx` — Kiểm tra dây chuyền quy đổi đơn vị `100m` xuyên 2 Sheet):** Tăng khối lượng CAD ô `G9` (mã `BB.21101`, đơn vị định mức `100m`) thêm `+100.0m` (`0.7366 -> 100.7366`) -> gọi `CalculateFull()`:
     - Ô quy đổi `L9` (`=G9/100`) tăng từ `0.007366 -> 1.007366`.
     - Ba dòng hao phí con VL (`Dây 2.5mm2`, `Ống D20`), NC (`Thợ bậc 3.5/7`), M (`Máy khoan`) và tổng công tác `J9` tăng chính xác `+2,099,500.00 đ` (`15,478.35 -> 2,114,978.35`).
     - Tổng trực tiếp Sheet 1 `J231` và Sheet 2 `E4` (`T`) cập nhật `432,548,401.45 -> 434,647,901.45`; Tổng dự toán xây dựng sau thuế `E15` (`Gxd`) cập nhật chính xác lên **`542,780,650.45 đ`**.
   - *(Lưu ý riêng ở bản `commercial-export`)*: Dòng *"Bằng chữ"* (`Tong hop!B12`, `excel_exporter.py:628-630`) dùng công thức bảo vệ `=IF(ROUND(D11,0)=2191978872,"Hai tỷ...","Tổng tiền đã thay đổi. Xuất lại để cập nhật bằng chữ.")` — cơ chế này rất an toàn để tránh in nhầm chữ cũ khi sửa số trong Excel.

4. **Kiểm tra cấu trúc Sheet (`PRIVATE` 2 sheet và `STATE` 3 sheet):**
   - `STATE`: **Luôn đúng 3 sheet** (`Du toan chi tiet VL-NC-M`, `Bang tong hop kinh phi`, `Dien giai khoi luong`) — khớp đặc tả kỹ thuật *(chỉ có `README.md:65` ghi nhầm thông tin cũ là 2 sheet)*.
   - `PRIVATE`:
     - Khi xuất dự án thuần CAD (`_build_private_workbook` tại `excel_exporter.py:424`): **Đúng 2 sheet** (`Bang bao gia chao thau`, `Dien giai khoi luong`).
     - Khi dự án có nạp `WorkList` nhiều bảng và gọi `GET /export?mode=PRIVATE` (`grouped_private=True` tại `boq.py:218`, `_build_grouped_private_workbook` tại `excel_exporter.py:514`): Xuất ra **`N + 2` sheet** (`Tong hop` + `N` sheet chi tiết từng hệ + `Dien giai khoi luong`, ví dụ `BN` ra **5 sheet**).
     - Khi gọi `POST /commercial-export`: Xuất ra **`N + 1` sheet** (`Tong hop` + các sheet được chọn, lược bỏ `Dien giai khoi luong` để gửi khách hàng).
   - **Số ô lỗi Excel (`#REF!`, `#VALUE!`, `#NAME?`, `#DIV/0!`, `#N/A`):** **`0` ô lỗi** trên toàn bộ 11 file đã tính lại.

---

### E.3. Chế độ `STATE`: Định mức TT 38/2026/TT-BXD, quy tắc chi phí gián tiếp & nguồn gốc hệ số

1. **Định mức TT 38/2026/TT-BXD đã số hóa chưa, bao nhiêu mã? (`[MỘT PHẦN]` — Mới chỉ có 5 mã mẫu):**
   - Truy vấn thực tế bảng `norm_catalogs` trên `me_postgres` trả về **6 dòng**, gồm **đúng 5 mã định mức mẫu** được nạp từ hàm cứng `seed_sample_norms` (`backend/app/api/v1/endpoints/norms.py:43-199`, trùng với 5 mã trong `backend/scripts/import_norms.py:119-203`) và **1 dòng rác** (`norm_code = 'string'`, `name = 'string'`, `unit = 'string'`):
     1. `BA.11101` — Lắp đặt đèn LED âm trần / downlight công suất `<= 24W` (`cái`)
     2. `BA.11205` — Lắp đặt đèn tuýp LED / panel 600x600 chiếu sáng văn phòng (`bộ`)
     3. `BA.12101` — Lắp đặt công tắc 1 hạt / 2 hạt âm tường 10A-250V (`cái`)
     4. `BA.13101` — Lắp đặt ổ cắm đôi 3 chấu âm tường 16A-250V (`cái`)
     5. `BB.21101` — Rải dây dẫn điện bọc PVC/XLPE tiết diện `<= 2.5mm2` (1 sợi) trong ống (`100m`)
   - **Chưa số hóa/nạp bộ định mức lắp đặt M&E đầy đủ** (hàng nghìn mã phần Lắp đặt điện, ống cấp thoát nước, ống gió, điều hòa, PCCC) và mới chỉ có **10 dòng đơn giá VL/NC/M mẫu của duy nhất TP.HCM (`province_code = '79'`)**.

2. **Quy tắc tính chi phí gián tiếp và thuế ở chế độ `STATE`:**
   - **Vị trí code:** `backend/app/services/calculator.py:100-106, 422-447` và `backend/app/services/excel_exporter.py:373-392`.
   - **Bảng hệ số cố định đang áp dụng:**
     - Chi phí trực tiếp: `T = VL + NC + M`
     - Chi phí chung: `C = T × 6.50%` (`STATE_GENERAL_COST_RATE = 0.065`)
     - Chi phí nhà tạm để ở và điều hành thi công: `LT = T × 1.10%` (`STATE_TEMP_HOUSING_RATE = 0.011`)
     - Chi phí một số công việc không xác định được khối lượng từ thiết kế: `TT = T × 2.00%` (`STATE_UNQUANTIFIED_DESIGN_RATE = 0.020`)
     - Cộng chi phí gián tiếp: `GT = C + LT + TT` (`= 9.60% × T`)
     - Thu nhập chịu thuế tính trước: `TL = (T + GT) × 5.50%` (`STATE_TAXABLE_INCOME_RATE = 0.055`)
     - Chi phí xây dựng trước thuế: `G = T + GT + TL`
     - Thuế GTGT: `GTGT = G × 8.00%` (`DEFAULT_VAT_RATE = 0.08`, cấu hình tại `config.py:57`)
     - Tổng chi phí xây dựng sau thuế: `Gxd = G + GTGT`

3. **Nguồn gốc của số hiệu `"Thông tư 38/2026/TT-BXD"` và các hệ số:**
   - Rà soát toàn bộ repo (`docs/`, `backend/`, `README.md`): **Không tồn tại bất kỳ văn bản pháp quy, bảng tra CSV/JSON hay phụ lục Bộ Xây dựng nào trong mã nguồn.** Chuỗi `"TT 38/2026/TT-BXD - Phụ lục Lắp đặt điện"` và các tỷ lệ `6.5%`, `1.1%`, `2.0%`, `5.5%` là **các hằng số giả lập MVP do lập trình viên tự gán cứng trong code** (`norms.py:50, 72, 95, 117, 141`, `config.py:56`, `calculator.py:101-106`, `README.md:5, 65`).
   - **Sai khác nghiệp vụ dự toán Nhà nước cần lưu ý:** Theo quy định dự toán xây dựng thực tế của Bộ Xây dựng (như hệ thống Thông tư `11/2021/TT-BXD`, `12/2021/TT-BXD`, `09/2024/TT-BXD`), tỷ lệ định mức chi phí chung (`C`), nhà tạm (`LT`), `TT` và `TL` **không phải một hằng số cố định** mà phải **tra bảng nội suy theo Loại công trình** (Dân dụng / Công nghiệp / Hạ tầng kỹ thuật...) và **Quy mô chi phí trực tiếp `T`** (hoặc tính trên chi phí nhân công `NC` đối với một số công tác lắp đặt thiết bị công nghệ). Hiện code chưa có bảng tra nội suy này.

---

## PHẦN F. MÀN HÌNH ĐỐI CHIẾU 2 CHIỀU (BOQ <-> BẢN VẼ 2D)

### F.1. Click dòng BOQ -> bản vẽ 2D phóng tới và tô sáng: đã hoạt động chưa?

- **Phân loại:** **`[MỘT PHẦN]`** (**Đã có tô sáng**, nhưng **CHƯA CÓ phóng tới / zoom-to-entity** và **chưa nối với màn hình `WorkListPanel`**).
- **Bằng chứng mã nguồn:**
  - Khi người dùng ở bảng BOQ thuần CAD (`frontend/src/components/BoqTable.tsx:219`) bấm vào một dòng, sự kiện `onSelectRow(item.id)` cập nhật `selectedBoqId` tại `frontend/src/app/page.tsx:100, 323-325, 918` rồi truyền `activeLayer = selectedBoqItem?.cad_layer` và `activeBlock = selectedBoqItem?.cad_block_name` xuống `frontend/src/components/CadCanvasViewer.tsx:18-20`.
  - `CadCanvasViewer.tsx:48-84` vẽ lại `<canvas>` và **tô sáng** các polyline khớp layer bằng màu cam `#f59e0b` (nét dày `3px`) cùng các block khớp bằng chấm tròn xanh `#38bdf8` bán kính `6.5px` kèm vòng sáng vàng `#facc15` bán kính `10.5px`.
  - **Phần THIẾU 1 (Không phóng tới / không zoom-pan):** Hàm chiếu tọa độ `project()` tại `CadCanvasViewer.tsx:28-35, 39-44` luôn cố định tỷ lệ `scale` ôm trọn toàn bộ khung bao `renderData.bounds_m` của cả bản vẽ vào khung `<canvas width={920} height={300}>` (`CadCanvasViewer.tsx:128-129`). Không có biến `zoom`, `panOffset`, sự kiện lăn chuột `onWheel` hay tự động zoom vào `bounding_box` của đối tượng đang chọn.
  - **Phần THIẾU 2:** Khi dự án làm việc ở giao diện `WorkListPanel.tsx` (như dự án Bắc Ninh có list Excel), click dòng trong `WorkListPanel` **không hề liên kết hay tô sáng** trên `CadCanvasViewer`.

---

### F.2. Kiểm tra thực tế `>= 5` dòng BOQ: số đối tượng tô sáng có khớp khối lượng không? Có sót hoặc thừa không?

Đã tải trực tiếp các gói `render.json` thật từ MinIO của 3 bản vẽ (`test_me_complex.dxf`, `DIEN  16.07.26.dwg`, `CN1-2F New layout - A1 - Rev 12026.11.21.dwg`) và chạy đúng biểu thức điều kiện tô sáng của `CadCanvasViewer.tsx:48` (`Boolean(activeLayer && poly.layer === activeLayer)`) và `CadCanvasViewer.tsx:69-73` (`blk.layer === activeLayer && (!activeBlock || blk.name === activeBlock)`) trên **8 dòng BOQ thực tế**:

| STT | Bản vẽ & Dòng BOQ kiểm tra (`cad_layer / cad_block_name`) | Khối lượng ghi trên dòng BOQ | Số đối tượng thực tế được tô sáng trên Canvas 2D | Kết luận Khớp / Sót / Thừa & Nguyên nhân gốc trong code |
| :---: | :--- | :---: | :--- | :--- |
| 1 | `test_me_complex.dxf`<br>`ME_CHIEU_SANG / DEN_DL_12W` | **`24.0000 cái`** | **`24` block** + `0` polyline | **KHỚP 100%** (vì layer `ME_CHIEU_SANG` không chứa polyline nào). |
| 2 | `test_me_complex.dxf`<br>`ME_O_CAM / O_CAM_DOI_16A` | **`12.0000 cái`** | **`12` block** + `0` polyline | **KHỚP 100%**. |
| 3 | `test_me_complex.dxf`<br>`ME_ONG_PVC_D20 / None` | **`60.0000 m`** (`H=60, V=0`, 7 đoạn) | `0` block + **`7` polyline = `60.0000 m`** | **KHỚP phần ngang 2D** *(Lưu ý: ở bản vẽ `07ad1101` khi có cộng đoạn đứng `V=14.4m` -> BOQ ghi `74.4000m`, Canvas 2D chỉ hiện `60.0000m` hình chiếu bằng)*. |
| 4 | `BN: DIEN  16.07.26.dwg`<br>`DAY DIEN / *U164` *(Công tắc)* | **`1.0000 cái`** | `1` block + **`391` polyline (`2,388.85 m`)** | **TÔ SÁNG THỪA NGHIÊM TRỌNG (`+391` tuyến dây!):** Lỗi logic tại `CadCanvasViewer.tsx:48`: khi chọn 1 dòng **thiết bị block** (`activeBlock = '*U164'`), vòng lặp vẽ polyline chỉ kiểm tra `poly.layer === activeLayer` mà **quên kiểm tra `!activeBlock`**, làm rực sáng toàn bộ 2.39 km dây điện nằm cùng layer `DAY DIEN`! (Lỗi y hệt xảy ra trên mọi block của layer `'0'` ở `BG` làm sáng thừa `9,306` polyline!). |
| 5 | `BN: DIEN  16.07.26.dwg`<br>`DAY DIEN / None` *(Tuyến dây)* | **`2,394.4525 m`** (`H=2,388.8525, V=5.6`) | `391` polyline (`2,388.85 m`) + **`87` block thiết bị** | **TÔ SÁNG THỪA NGHIÊM TRỌNG (`+87` block thiết bị!):** Lỗi logic ngược lại tại `CadCanvasViewer.tsx:69-73`: khi chọn 1 dòng **tuyến dây** (`activeBlock = null`), biểu thức `(!activeBlock \|\| blk.name === activeBlock)` luôn đúng (`!null === true`), khiến toàn bộ 87 ổ cắm/công tắc/đèn trên layer `DAY DIEN` bị tô sáng theo tuyến dây! |
| 6 | `BG: CN1-2F...dwg`<br>`PIPE_VRF / None` *(Ống đồng VRF)* | **`514.8800 m`** (116 đoạn) | **`0` block + `0` polyline (`0.0000 m`)** | **BỎ SÓT 100% (`0 / 116` đoạn được tô sáng!):** Lỗi cắt mảng cứng tại `backend/app/services/cad_parser.py:666` (`"polylines": render_polylines[:10000]`). Trên bản vẽ `BG`, riêng layer rác `'0'` (`9,306` đoạn) và layer `'6'` (`675` đoạn) nằm đầu file DXF đã chiếm mất **`9,981 / 10,000` chỗ**, làm toàn bộ 116 đoạn ống `PIPE_VRF` bị cắt bỏ khỏi `render.json`! |
| 7 | `BG: CN1-2F...dwg`<br>`1. ỐNG ĐỒNG / None` | **`1,844.5097 m`** (245 đoạn) | `0` block + **`17` polyline (`9.9846 m`)** | **BỎ SÓT `99.46%` chiều dài (`228 / 245` đoạn bị cắt mất!)** — Cùng nguyên nhân giới hạn cứng `render_polylines[:10000]` tại `cad_parser.py:666` chỉ còn thừa đúng 17 chỗ cuối cùng trước khi chạm trần `10,000`! |
| 8 | `BG: CN1-2F...dwg`<br>`1. ỐNG NƯỚC NGƯNG / None` | **`589.4433 m`** (53 đoạn) | `0` block + **`2` polyline (`1.3986 m`)** | **BỎ SÓT `99.76%` chiều dài (`51 / 53` đoạn bị cắt mất!)** — Cùng nguyên nhân trần `[:10000]` tại `cad_parser.py:666` (15/18 layer tuyến của `BG` bị mất trắng `0` đoạn trên Canvas!). |

---

### F.3. Hiệu năng với bản vẽ lớn nhất hiện có

- **Kích thước file và số đối tượng của 2 bản vẽ lớn nhất hiện có trong dự án:**
  1. **Lớn nhất theo kích thước file CAD (`BG_CN1_2F` — `CN1-2F New layout - A1 - Rev 12026.11.21.dwg`):**
     - File `.dwg` gốc: **`9,331,942 bytes` (`8.90 MB`)** -> File `.dxf` sau LibreDWG: **`80,992,528 bytes` (`77.24 MB`)**.
     - Tổng thực thể trong Modelspace: **`20,802` thực thể** -> Gói `render.json` xuất ra: **`1,409,818 bytes` (`1.34 MB`)** chứa **`11,446` đối tượng vẽ** (`351` blocks, `10,000` polylines chạm trần, `1,095` texts).
     - **Thời gian phản hồi thực tế API `GET /api/v1/drawings/{id}/render-json` (tải từ MinIO + parse JSON):** Đo thực tế = **`461.4 ms`**.
  2. **Lớn nhất theo dung lượng gói `render.json` (`BN_DIEN` — `DIEN  16.07.26.dwg`):**
     - File `.dwg` gốc: **`2,904,192 bytes` (`2.77 MB`)** -> File `.dxf`: **`39,587,252 bytes` (`37.75 MB`)**.
     - Gói `render.json` xuất ra: **`1,878,509 bytes` (`1.79 MB`)** chứa **`12,475` đối tượng vẽ** (`1,720` blocks, `9,575` polylines, `1,180` texts).
     - **Thời gian phản hồi thực tế API `GET /api/v1/drawings/{id}/render-json`:** Đo thực tế = **`548.5 ms`**.
- **Thời gian dựng frame Canvas 2D bên trong trình duyệt:** **`KHÔNG XÁC ĐỊNH` bằng DevTools thực tế** (do Chrome trên máy host không bật cổng remote debugging `DevToolsActivePort` nên subagent trình duyệt không gắn vào đo FPS trực tiếp được). Phân tích độ phức tạp mã `CadCanvasViewer.tsx:46-93`: mỗi lần click đổi dòng BOQ, `useEffect` chạy đồng bộ trên luồng chính UI duyệt **2 lượt qua mảng `10,000` polylines (`20,000` vòng lặp `beginPath/stroke` riêng lẻ)** + `1,720` blocks + `120` nhãn chữ trên Canvas 2D `920×300` (không gộp `Path2D` theo layer, không dùng WebGL).

---

### F.4. Chiều ngược lại (click đối tượng trên bản vẽ -> nhảy tới dòng BOQ)

- **Phân loại:** **`[CHƯA CÓ]`**.
- **Bằng chứng mã nguồn:** Thẻ `<canvas>` tại `frontend/src/components/CadCanvasViewer.tsx:128-133` không khai báo bất kỳ sự kiện chuột nào (`onClick`, `onPointerDown`, `onMouseMove`), `CadCanvasViewerProps` (`dòng 8-12`) không có callback `onSelectEntity`/`onSelectBoq`, và các đối tượng trong `render.json` (`cad_parser.py:665-668`) chỉ lưu `{layer, points}` hoặc `{name, layer, x, y}` chứ chưa gắn `extracted_entity_id` hay `boq_item_id` để tra ngược.

---

## PHẦN G. KIỂM THỬ VÀ CHẤT LƯỢNG MÃ NGUỒN

### G.1. Số lượng test tự động, kết quả chạy thật và độ phủ code

- **Phân bổ test hiện có:** Tổng cộng **21 test tự động** nằm trong **6 file** tại `backend/tests/`:
  - **Unit / Service tests:** **19 tests** (`test_cad_parser.py`: 1, `test_cad_norm_units.py`: 4, `test_quote_kb.py`: 4, `test_work_list.py`: 7, `test_draft_quote.py`: 1, cộng 2 hàm helper/service trong `test_project_hub_and_mode_switch.py`).
  - **API Endpoint tests (dùng `TestClient` với Fake DB in-memory):** **2 tests** trong `test_project_hub_and_mode_switch.py`.
  - **Integration tests với PostgreSQL/pgvector/Celery/MinIO thật:** **`0` tests**.
  - **Frontend tests (Jest / Vitest / Playwright / Cypress) & E2E tests:** **`0` tests** (`frontend/package.json:5-10` không có script `test`; kiểm tra biên dịch tĩnh `npx tsc --noEmit` tại `frontend/` đạt **`0` lỗi TypeScript**).
- **Kết quả chạy toàn bộ test suite (`[ĐÃ CHẠY THẬT]`):**
  1. Chạy trong container chuẩn của hệ thống (`docker exec me_backend_api pytest -v`):
     - Kết quả: **`21 passed, 14 warnings in 8.11s`** (**Pass `21 / 21 = 100%`**, Fail `0`).
  2. Chạy trên `.venv` Windows host (`pytest -v`):
     - Kết quả: **`15 passed, 6 errors`** — cả 6 lỗi `ERROR at setup` đều do quyền ACL thư mục tạm Windows của fixture `tmp_path` trong sandbox, không phải lỗi logic code.
- **Độ phủ mã nguồn (Code Coverage) đo thật bằng module `trace` của Python khi chạy cả 21 tests trên `backend/app/`:**
  - **Độ phủ dòng lệnh thực thi toàn backend:** **`63.8%` (`2,206 / 3,457` dòng thực thi)**.
  - *Các module phủ cao:* `services/excel_exporter.py` (`96.3%`), `services/units.py` (`90.5%`), `services/work_list.py` (`87.9%`), `services/draft_quote.py` (`87.3%`), `services/cad_parser.py` (`86.1%`), `services/calculator.py` (`79.3%`), `services/quote_kb_service.py` (`59.5%`), `services/ai_mapper.py` (`51.4%`).
  - *Các vùng mù `0%` – `18%` chưa có test:* `api/v1/endpoints/boq.py` (`0.0%`), `endpoints/work_lists.py` (`0.0%`), `endpoints/norms.py` (`0.0%`), `api/v1/knowledge_base.py` (`0.0%`), `endpoints/drawings.py` (`13.7%`), `workers/tasks.py` (`14.2%`), `services/dwg_converter.py` (`18.6%`).

---

### G.2. Các test thực sự kiểm tra độ chính xác số liệu

Trong 21 test, có **14 test kiểm tra trực tiếp tính đúng đắn toán học & số liệu** (không có test UI nào, nhưng tất cả đều chạy trên dữ liệu giả lập nhỏ chứ chưa kiểm trên DWG thật):
1. `test_cad_parser.py:86-127`: Kiểm đếm đúng `3` đèn, `2` ổ cắm, lọc bỏ block trong bảng chú dẫn/layer tắt/layer `KT_TUONG`, đo đúng `6.0000m` ống thẳng và `10.0000m` polyline vuông góc `(6m + 4m)` theo hệ số `mm -> m`.
2. `test_cad_norm_units.py:82-151`: Kiểm quy đổi `250m` dây CAD sang định mức đơn vị `100m` (`norm_quantity = 2.5000`, `total_cost = 1,250,000`, công thức Excel `=G5/100`).
3. `test_quote_kb.py:21-98, 129-165`: Kiểm tổng trực tiếp `STATE` (`2,200,000`), tổng thương mại `PRIVATE` (`subtotal = 2,400,000`, `VAT 8% = 192,000`, `grand_total = 2,592,000`), và bóc tách chính xác đơn giá lẻ `190,150.73` từ file Excel gộp 2 dòng Vật tư + Nhân công.
4. `test_work_list.py:72-377`: Kiểm làm tròn số thập phân vô hạn tuần hoàn (`42.4800`, `13.3333`), chống tính trùng tiền khi chuyển đổi báo giá tủ điện trọn gói (`125.00`) sang linh kiện chi tiết, tính vật tư phụ `5%` vật tư (`10.00`) & `2%` trực tiếp (`6.00`), và kiểm đối chiếu chênh lệch trước phát hành (`-133,900.00` về `0.00`).
5. `test_draft_quote.py:13-73`: Kiểm quy tắc cộng đế âm (`5 công tắc + 3 ổ cắm = 8 cái`) và tổng tiền bản nháp (`3,100.00`).

---

### G.3. Danh sách lỗi đã biết, `TODO` / `FIXME`, hack tạm và bug phát hiện trong code

1. **Kết quả quét `grep` từ khóa `TODO`, `FIXME`, `HACK`, `XXX` trên toàn bộ `backend/` và `frontend/src/`:** **`0` kết quả**.
2. **Các chú thích đánh dấu giới hạn tạm thời (`MVP` / `Phase 1` / `Giai đoạn 1`) trong code:**
   - `backend/app/db/models.py:204` & `backend/app/services/calculator.py:17, 179`: Ghi rõ cao độ hiện tại chỉ nhập tay cho MVP và đoạn đứng Giai đoạn 1 chỉ áp dụng cho Chiếu sáng & Ổ cắm.
3. **Danh sách 7 lỗi kỹ thuật thực tế (Bugs) phát hiện và chứng minh trong đợt kiểm toán này:**
   - **Bug #1 (Race condition nhân đôi dòng `boq_items` trong DB — `backend/app/workers/tasks.py:157, 178`):** `map_and_calculate_boq_task` khóa dòng `Project` (`with_for_update()`), nhưng nếu 2 task của cùng 1 bản vẽ được xếp hàng gần nhau (ví dụ vừa xong `process_drawing_task` vừa gọi `PATCH /elevations`), hoặc transaction đọc trước khi commit, dữ liệu bị ghi đúp. *Bằng chứng sống trong DB:* Bản vẽ `47f32f03` (`PRJ-VIN-2026`) và `07ad1101` (`PRJ-2026-001`) đều chỉ có **9 `extracted_entities`** nhưng có tới **18 `boq_items` bị nhân đôi y hệt nhau**!
   - **Bug #2 (Sập `HTTP 500` trên `/drawings/parse-preview` — `backend/app/api/v1/endpoints/drawings.py:159`):** Không bắt ngoại lệ `ezdxf.DXFStructureError` khi người dùng tải nhầm file DXF hỏng hoặc file DWG đổi đuôi.
   - **Bug #3 (Cho phép chèn dữ liệu rác vào `norm_catalogs` — `backend/app/api/v1/endpoints/norms.py:32-40`):** Không kiểm tra tính hợp lệ của `unit` và `norm_code`, dẫn tới trong DB đang tồn tại dòng rác `norm_code='string'`, `unit='string'` (do ai đó bấm thử nút Execute mặc định trên Swagger UI).
   - **Bug #4 (Không chặn/cảnh báo nạp trùng cùng 1 file bản vẽ vào dự án — `drawings.py:199`):** Khiến dự án `PRJ-BN-2026` bị nạp `DIEN  16.07.26.dwg` 2 lần, làm file Excel xuất dự án bị nhân đôi lên `270` dòng.
   - **Bug #5 (Cắt mất ống M&E trên bản vẽ 2D do trần cứng `[:10000]` trước khi lọc layer rác — `cad_parser.py:666`):** Làm mất 99.5%–100% nét ống đồng và ống nước ngưng trên bản vẽ `BG` (xem Mục F.2).
   - **Bug #6 (Tô sáng chéo sai giữa Block và Polyline cùng layer — `CadCanvasViewer.tsx:48, 69-73`):** Xem Mục F.2.
   - **Bug #7 (Code chết & Cảnh báo bảo mật container):** `frontend/src/components/WorkspaceOverview.tsx` không được sử dụng; 2 container `me_celery_cad_worker` và `me_celery_ai_worker` chạy dưới quyền `uid=0 (root)` trong Docker (xuất hiện `SecurityWarning` trong log Celery).

---

### G.4. Xử lý lỗi và Log: khi lõi bóc tách hoặc AI gặp lỗi, người dùng thấy gì?

- **Khi lỗi xảy ra trong pipeline nền chuyển đổi DWG / bóc tách DXF / tính toán (`tasks.py:128-133, 270-276`):**
  - Worker ghi `logger.exception(...)` kèm full stack trace ra `stdout` của container Docker, cập nhật `drawing.status = 'FAILED'` và ghi nguyên chuỗi `str(exc)` vào cột `drawing.error_message`.
  - Trên giao diện web, vòng lặp polling 2.5 giây (`frontend/src/app/page.tsx:246-258`) phát hiện trạng thái `FAILED`, bật thông báo đỏ trên đầu màn hình và hiển thị hộp chữ đỏ ngay dưới thẻ bản vẽ ở `DrawingSidebar.tsx:208-212` với nguyên văn thông báo lỗi kỹ thuật Python/CLI.
- **Khi lỗi xảy ra ở tầng LLM hoặc Ollama Embedding (`ai_mapper.py:284-286`, `embeddings.py:120-122`, `quote_kb_service.py:629-631`):**
  - Hệ thống bắt `Exception`, chỉ ghi `logger.warning(...)` vào log server rồi **âm thầm hạ cấp** (bỏ qua vector search chỉ dùng FTS, hoặc trả về `UNMAPPED` / dùng bộ đoán cột từ khóa). **Người dùng trên giao diện KHÔNG nhận được bất kỳ thông báo nào** cho biết dịch vụ AI hay Ollama đang mất kết nối.

---

## PHẦN H. VẬN HÀNH CHO MỘT NGƯỜI DÙNG NỘI BỘ

### H.1. Thời gian xử lý trung bình một dự án từ lúc nạp bản vẽ đến lúc có Excel (đo thật trên 3 bộ chuẩn)

Kết hợp đo thực tế từng công đoạn trong container (`dwg2dxf`, `CadParserService.parse_dxf_file`, `GET /export`) và dấu thời gian thực tế `drawings.created_at -> drawings.updated_at` (khi đạt trạng thái `CALCULATED`) lưu trong PostgreSQL trên cả 3 bộ chuẩn:

| Bộ chuẩn | Dung lượng DWG | 1. Chuyển DWG -> DXF (`dwg2dxf`) | 2. Bóc hình học & xuất `render.json` | 3. Tổng thời gian Upload -> `CALCULATED` (gồm cả AI Queue thực tế trong DB) | 4. Xuất file Excel (`GET /export`) | Tổng thời gian tự động CAD -> Excel |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **1. Bắc Giang (`BG` - 1 file DWG)** | `9.33 MB` | `1.86 s` | `15.00 s` | **`21.42 s`** *(do 0 ứng viên HVAC khớp đơn vị/FTS nên ít gọi LLM; nếu gọi LLM tuần tự đủ 163 dòng mất ~5–9 phút)* | `0.35 s` | **`~21.8 giây`** |
| **2. Bắc Ninh (`BN` - 2 file DWG `DIEN` + `NUOC`)** | `2.90 MB` + `1.60 MB` | `0.53 s` + `0.39 s` (`0.92 s`) | `5.98 s` + `3.56 s` (`9.54 s`) | **`6.98 s` + `4.13 s` = `11.11 s`** *(chạy song song/nối tiếp qua Celery)* | `0.45 s` | **`~11.6 giây`** |
| **3. Vin Ocean Park (`Vin` - `KT-1101_MB.dwg`)** *(cộng thêm `MD` + `MC` nếu nạp đủ 3 file)* | `7.00 MB` *(+`4.03 MB`)* | `0.80 s` *(+`0.79 s`)* | `5.74 s` *(+`5.14 s`)* | **`158.73 s`** trên `KT-1101_MB` *(do chờ phản hồi API DeepSeek tuần tự từng thực thể ở `ai_mapper.py:139`)* | `0.15 s` | **`~158.9 giây`** *(~165s nếu đủ 3 DWG)* |
| **Trung bình cộng 3 dự án chuẩn** | `6.61 MB / bộ` | **`1.19 s`** | **`10.09 s`** | **`63.75 s`** | **`0.32 s`** | **`~64.1 giây` (~1.1 phút / dự án)** |

*(Ghi chú: Con số `~64.1 giây` là thời gian máy xử lý tự động; chưa bao gồm thời gian kỹ sư QS phải tra tay/gắn giá trên giao diện).*

---

### H.2. Sao lưu dữ liệu (DB, kho dự án cũ, `MappingMemory`)

- **Phân loại:** **`[MỘT PHẦN]`**.
- **Đã có (`scripts/backup_db.ps1:1-74`):** Script PowerShell chạy `docker exec me_postgres pg_dump -U $DbUser -d $DbName -Fc` nén toàn bộ PostgreSQL (bao gồm cả `projects`, `boq_items`, `norm_catalogs`, `historical_quotes`, `historical_quote_items` cùng vector `pgvector` và `mapping_memories`), kiểm tra dung lượng `> 100 bytes` và xoay vòng giữ tối đa 14 ngày (luôn giữ ít nhất 3 bản gần nhất). Thực tế trong thư mục `backups/` đang có 1 bản sao lưu thật: `backups/me_boq_db_20261208_125911.dump` (`2026-12-08`).
- **Phần còn thiếu:**
  1. Lệnh đặt lịch tự động hằng ngày mới chỉ là dòng comment hướng dẫn `Register-ScheduledTask` ở `scripts/backup_db.ps1:14`, chưa được tự động đăng ký.
  2. **Toàn bộ kho file nhị phân MinIO (`minio_data` volume — chứa file `.dwg`/`.dxf` gốc, `render.json` và file `.xls`/`.xlsx` báo giá cũ gốc) CHƯA có cơ chế sao lưu.** Nếu hỏng volume MinIO thì bản vẽ 2D không xem lại được.
  3. Chưa có script kiểm thử khôi phục (`pg_restore`) hoặc nút sao lưu trên giao diện.

---

### H.3. Log kiểm duyệt (Audit Log: ai duyệt dòng nào, khi nào)

- **Phân loại:** **`[MỘT PHẦN]`**.
- **Đã có:** Bảng `boq_items` (`backend/app/db/models.py:482-486`) có 3 cột trạng thái đơn lẻ: `is_approved` (`bool`), `approved_by` (`varchar(100)`), `approved_at` (`timestamptz`), được ghi khi gọi `POST /api/v1/boq/{boq_item_id}/approve` (`boq.py:96-98`).
- **Hạn chế lớn trong thực tế:**
  1. Hệ thống chưa có đăng nhập/xác thực người dùng; giao diện `frontend/src/app/page.tsx:426` truyền cứng chuỗi **`approved_by: "QS_Engineer"`** cho mọi thao tác duyệt.
  2. Không có bảng lịch sử kiểm duyệt (`audit_trail`): khi sửa tay khối lượng/đơn giá qua `PATCH /api/v1/boq/{id}` (`boq.py:55-76`) hoặc khi duyệt/chốt khối lượng và đơn giá bên `WorkList` (`work_lists.py:301-356`), hệ thống **không lưu lại ai sửa, giá trị trước/sau là gì, vào thời điểm nào**. Khi đổi tỉnh/chế độ làm mã định mức hết hiệu lực (`drawings.py:106-108`), `approved_by` và `approved_at` cũ bị xóa trắng về `None`. *(Hiện trong DB có `0 / 697` dòng `boq_items` mang `is_approved = True`)*.

---

### H.4. Quản lý Revision: nạp lại bản vẽ cập nhật thì xác nhận cũ có được giữ không?

- **Phân loại:** **`[MỘT PHẦN]`** (**Không giữ được chỉnh sửa trên dòng BOQ; dễ gây nhân đôi hoặc đứt liên kết UUID**).
- **Kiểm chứng mã nguồn (`drawings.py:199-247`, `tasks.py:79-81, 178`, `work_list.py:231-242`):**
  1. **Khi tải file bản vẽ mới lên (`POST /api/v1/drawings/upload`):** Hệ thống **luôn tạo thêm một bản ghi `Drawing` mới** chứ không có cơ chế cập nhật phiên bản (`Rev 1 -> Rev 2`) đè lên bản vẽ cũ của cùng tầng. Đáng chú ý, toàn bộ API **chưa có endpoint `DELETE /api/v1/drawings/{drawing_id}`** để xóa bản vẽ cũ — dẫn tới nếu người dùng nạp lại bản vẽ sửa đổi vào cùng dự án, file Excel xuất dự án sẽ **cộng dồn khối lượng của cả bản vẽ cũ lẫn bản vẽ mới** (đúng như lỗi đã xảy ra ở `PRJ-BN-2026`!).
  2. **Khi kích hoạt tính lại trên cùng một `Drawing` (`tasks.py:80, 178`):** Worker chạy lệnh **`DELETE FROM extracted_entities WHERE drawing_id = ...`** và **`DELETE FROM boq_items WHERE drawing_id = ...`** rồi sinh mới hoàn toàn với `UUID` mới. Hệ quả:
     - **Mất 100%** các chỉnh sửa tay trên `boq_items` (khối lượng sửa tay `user_modified_quantity`, mô tả sửa tay, đơn giá chép từ KB, trạng thái `is_approved`).
     - Chỉ duy nhất mã định mức Nhà nước nào đã được bấm `"Duyệt"` lưu vào bảng `MappingMemory` là được tự động gán lại cho thực thể cùng `(layer, block)`.
     - Bên `WorkList`, mảng `cad_ids` lưu UUID của `boq_items` cũ sẽ bị đứt tham chiếu; hàm `enrich_work_list_for_project` (`work_list.py:231-242`) phát hiện mất UUID / lệch khối lượng sẽ đánh dấu cảnh báo `needs_review = True` buộc người dùng phải chọn gắn lại dòng CAD bằng tay.

---

### H.5. Cập nhật bộ định mức / đơn giá theo thời gian: có cơ chế kiểm soát phiên bản không?

- **Phân loại:** **`[ĐÃ CHẠY THẬT]`** ở tầng CSDL & Engine tính toán *(nhưng chưa có giao diện quản trị phiên bản trên Web UI)*.
- **Bằng chứng mã nguồn & DB:**
  - Cả 2 bảng `norm_catalogs` (`models.py:267-293`) và `unit_prices` (`models.py:354-376`) đều được thiết kế chuẩn theo thời gian hiệu lực với cặp cột `effective_from` (`Date`), `effective_to` (`Date`, nullable) và ràng buộc duy nhất theo phiên bản: `uq_norm_code_effective_prov (norm_code, effective_from, province_code)` và `uq_unit_price_res_prov_date (resource_code, province_code, effective_from)`.
  - Mỗi dự án lưu mốc `pricing_date` và `province_code`; cả `AiMapperService` (`ai_mapper.py:165-175`) lẫn `BoqCalculatorService._load_unit_price_map` (`calculator.py:263-278`) đều lọc đúng bản ghi có `effective_from <= project.pricing_date <= effective_to` và ưu tiên bản có `effective_from` mới nhất. Khi đổi `pricing_date` qua `PATCH /api/v1/projects/{id}` (`drawings.py:85-120`), toàn bộ dự án được tự động tính lại theo bộ giá của thời điểm đó.

---

## PHẦN I. TỔNG KẾT KIỂM TOÁN

### I.1. Bảng tổng hợp phân loại toàn bộ tính năng (Phần B đến Phần H)

| Mã | Tính năng kiểm toán | Nhãn hiện trạng | Tóm tắt bằng chứng cốt lõi |
| :---: | :--- | :---: | :--- |
| **B.1a** | Bóc tách hình học hệ Chiếu sáng & Ổ cắm (`LIGHTING` / `POWER_SOCKET`) | `[MỘT PHẦN]` | Đếm block cấp 1, đo tuyến theo layer, có 5 định mức mẫu; thiếu bung block lồng, thiếu giải `*Uxxx`, thiếu nhân ruột dây. |
| **B.1b** | Bóc tách hình học hệ Điện động lực & Điện nhẹ (`ELECTRICAL_POWER`) | `[MỘT PHẦN]` | Đếm block/layer thô; `0` định mức, không tách tiết diện cáp/máng chung layer, không đọc linh kiện trong sơ đồ tủ điện. |
| **B.1c** | Bóc tách hình học hệ ĐHKK & Thông gió (`HVAC`) | `[MỘT PHẦN]` | Đếm dàn lạnh/nóng cấp 1; **không tính được `m²` ống gió**, gộp 10 cỡ ống đồng làm 1, không tách cặp ống hơi + lỏng VRF. |
| **B.1d** | Bóc tách hình học hệ Cấp thoát nước (`PLUMBING`) | `[MỘT PHẦN]` | Đo tổng layer; gộp mọi đường kính ống PPR/PVC chung layer, không bóc cút/tê/van, lọc nhầm layer `A-TOILET`. |
| **B.2** | Tính đoạn đứng theo cao độ (trần / sàn / tường / trục shaft) | `[MỘT PHẦN]` | Chỉ có nhánh thả từ trần cho đèn/ổ cắm/công tắc (`calculator.py:203`); `0` cho sàn/tường/shaft/HVAC/Plumbing/Tủ điện; lỗi nhân lặp mọi layer (`tasks.py:208`). |
| **B.3** | Quy tắc tự động quy đổi dây đơn & phụ kiện đi kèm | `[MỘT PHẦN]` | Từ CAD = `0` quy tắc (`[CHƯA CÓ]`); từ Work-list chỉ có 2 quy tắc cứng `1:1` cho `tai kẹp panel` và `đế âm` (`draft_quote.py:220`). |
| **B.4a** | Lọc layer kiến trúc & giải mã font CAD cũ (TCVN3, VNI) | `[MỘT PHẦN]` | Dịch được TCVN3/VNI theo style, nhưng lọt layer `'0'`, `'i_Dut'`, `'Level 10'`, xóa nhầm `'WALL_LIGHT'`/`'A-TOILET'` và chưa dịch `\M+5XXXX`. |
| **B.4b** | Chống đếm lặp hình học & khoanh vùng đa mặt bằng trong 1 DWG | `[MỘT PHẦN]` | Chỉ lọc chữ `legend`/layer tắt; đối tượng vẽ đè trùng tọa độ bị tính gấp đôi (`+100%`), nhiều mặt bằng trong 1 DWG bị cộng dồn (`+260%` bệ xí `BN`). |
| **B.4c** | Bung block lồng (Nested Blocks) & giải tên gốc Dynamic Block (`*Uxxx`) | `[CHƯA CÓ]` | Không gọi `virtual_entities()`, mất 100% thiết bị/dây trong block căn hộ; LibreDWG biến dynamic block thành `*U159..*U650`. |
| **B.4d** | Chuyển đổi `.dwg -> .dxf` bằng GNU LibreDWG `dwg2dxf 0.15` | `[ĐÃ CHẠY THẬT]` | Đã chuyển thành công cả 6/6 file `.dwg` (`AC1018`–`AC1032`) trong `docs/` (`ODAFileConverter` chưa được cài trong Docker). |
| **B.5** | Cảnh báo / bắt lỗi khi gặp bản vẽ xấu (lẫn layer, đứt nét, sai `$INSUNITS`) | `[CHƯA CÓ]` | Âm thầm tính sai `HTTP 200` (sai từ `-40%` đến `×1000` lần) trên cả 4 kịch bản hình học; sập `HTTP 500` trên `/parse-preview` khi DXF hỏng. |
| **C.2** | Độ chính xác tự động đầu-cuối từ CAD so với 3 bộ báo giá chuẩn | `[MỘT PHẦN]` | Khớp tự động `0.00%` số dòng & `0.00%` giá trị tiền trên cả 3 bộ `BG`, `BN`, `Vin` khi chỉ nạp CAD. |
| **C.5** | Script benchmark tự động chấm điểm độ chính xác trên tập chuẩn | `[CHƯA CÓ]` | Chưa tồn tại trong repo. |
| **D.1** | Nạp báo giá Excel cũ vào Kho tri thức (`pgvector` + FTS tiếng Việt) | `[ĐÃ CHẠY THẬT]` | Đã nạp 3 file `.xlsx`/`.xls` = 451 dòng (100% có vector `1536d`), nhưng bị lẫn cả sheet `Giá nét` và `CHào giá` ở bộ `Vin`. |
| **D.2** | AI tự dự đoán danh mục BOQ chuẩn cho dự án chỉ có CAD | `[MỘT PHẦN]` | Chỉ gán vào 5 mã định mức đèn/ổ cắm/dây `<=2.5mm2` của `STATE`; không tra KB để đặt tên/gắn giá `PRIVATE`; sinh nhiều ảo giác trên layer rác. |
| **D.4a** | Cảnh báo đơn giá lịch sử quá hạn `> 180 ngày` | `[ĐÃ CHẠY THẬT]` | Đã kiểm chứng trả về `is_outdated = True` khi `quote_date > 180 ngày` ở `QuoteKnowledgeBaseService` & `KbDrawer` (nhưng thiếu ở `WorkListPanel`). |
| **D.4b** | Hiển thị độ tương đồng dự án khi tham chiếu đơn giá cũ | `[MỘT PHẦN]` | Mới hiển thị `%` tương đồng câu chữ cấp dòng hạng mục (`item-level`) trên `KbDrawer`, chưa có độ tương đồng cấp dự án. |
| **D.5** | `MappingMemory` ghi nhớ quy tắc ánh xạ cho các dự án sau | `[ĐÃ CHẠY THẬT]` | Có 1 bản ghi trong DB, đã chạy kiểm chứng tự khớp `MEMORY` (`confidence=1.0`) cho dự án mới ở `STATE` (chưa hỗ trợ `PRIVATE` và chưa có integration test). |
| **E.1–2** | Xuất Excel công thức sống (`PRIVATE` & `STATE`) và tự cập nhật khi sửa ô | `[ĐÃ CHẠY THẬT]` | Đã xuất 11 file `.xlsx`, tính lại bằng MS Excel 2016 COM: `53–1,738` ô công thức sống/file, `0` ô lỗi, sửa KL/đơn giá cập nhật chuẩn xác xuyên sheet (chỉ lệch `0.41–0.45 đ` làm tròn VAT so với Python). |
| **E.3** | Số hóa bộ định mức Nhà nước & bảng nội suy chi phí gián tiếp `STATE` | `[MỘT PHẦN]` | Mới có 5 mã định mức mẫu + 10 đơn giá TP.HCM; tỷ lệ chi phí gián tiếp đang gắn cứng (`6.5%`, `1.1%`, `2.0%`, `5.5%`) theo số hiệu giả lập `"TT 38/2026/TT-BXD"`. |
| **F.1–2** | Click dòng BOQ -> phóng tới và tô sáng chính xác đối tượng trên bản vẽ 2D | `[MỘT PHẦN]` | Có tô sáng nhưng **chưa có zoom/pan**; bị lỗi tô sáng thừa chéo Block/Polyline cùng layer và bị trần `[:10000]` cắt mất `99.5%–100%` ống đồng bản vẽ `BG`. |
| **F.4** | Click đối tượng trên bản vẽ 2D -> nhảy ngược tới dòng BOQ | `[CHƯA CÓ]` | `<canvas>` không có sự kiện chuột và không có ánh xạ ID ngược. |
| **G.1–2** | Bộ kiểm thử tự động (`pytest` + kiểm tra số liệu) | `[ĐÃ CHẠY THẬT]` | `21 / 21` test PASS trong Docker (`8.11s`), độ phủ backend `63.8%`, `tsc --noEmit` `0` lỗi; nhưng `0` test E2E/integration trên DWG thật. |
| **H.2** | Cơ chế sao lưu dữ liệu (PostgreSQL + MinIO) | `[MỘT PHẦN]` | Có `scripts/backup_db.ps1` và 1 file `.dump` thật; chưa lập lịch tự động và chưa sao lưu file CAD/Excel gốc trong MinIO. |
| **H.3** | Nhật ký kiểm duyệt (ai duyệt/sửa dòng nào, khi nào) | `[MỘT PHẦN]` | Chỉ lưu 1 trạng thái `approved_by='QS_Engineer'` cứng trên `boq_items`; không có bảng lịch sử sửa đổi và không lưu người chốt bên `WorkList`. |
| **H.4** | Giữ lại xác nhận cũ khi nạp bản vẽ Revision mới | `[MỘT PHẦN]` | Nạp file mới tạo `Drawing` trùng lặp (chưa có API xóa `Drawing`); chạy lại trên cùng `Drawing` sẽ xóa sạch `boq_items` làm mất giá/KL sửa tay. |
| **H.5** | Kiểm soát phiên bản định mức và đơn giá theo ngày hiệu lực | `[ĐÃ CHẠY THẬT]` | Đã có `effective_from`, `effective_to`, `province_code` và tự tính lại theo `project.pricing_date`. |

---

### I.2. Top 5 điểm yếu lớn nhất ảnh hưởng trực tiếp đến độ chính xác (xếp theo mức nghiêm trọng giảm dần)

1. **[Nghiêm trọng #1] Lõi hình học gom toàn bộ tuyến theo `layer_name` đơn thuần và không bung block lồng / không giữ được tên Dynamic Block (`cad_parser.py:472-588, 849`):**
   - Trong thực tế CAD M&E Việt Nam (`BG_CN1_2F`, `BN_DIEN`, `BN_NUOC`), kỹ sư vẽ cả 10 đường kính ống đồng (`Ø6.4`..`Ø44.5`), cặp ống đôi `Hơi + Lỏng` (`G:Ф15.9,L:Ф9.52`), hoặc nhiều cỡ ống cấp/thoát nước trên cùng 1 layer và ghi kích thước bằng `TEXT`/`MTEXT` cạnh đoạn ống. Việc cộng dồn cả layer thành 1 con số duy nhất khiến sai số theo từng quy cách lên tới **`100%` – `+754%`**, đồng thời LibreDWG làm vỡ hàng chục thiết bị thành `*U159..*U650` và mất sạch thiết bị nằm trong block căn hộ lồng nhau.
2. **[Nghiêm trọng #2] Đứt gãy hoàn toàn cầu nối tự động giữa CAD và Kho báo giá `PRIVATE` (`tasks.py:233-265`, `ai_mapper.py:160`, `draft_quote.py:84`) + Kho định mức `STATE` chỉ có 5 mã mẫu:**
   - Khi bóc CAD cho dự án `PRIVATE` (chiếm 100% cả 3 bộ chuẩn), hệ thống không hề dùng `HistoricalQuoteItem` để đặt tên thương mại hay gợi ý đơn giá tự động (để `0 đ` toàn bộ), còn `draft_quote` chỉ so khớp bằng chuỗi ký tự giống hệt nhau (`0/290` dòng khớp). Ở chế độ `STATE`, việc chỉ có 5 mã định mức chiếu sáng khiến mọi hạng mục cáp lực, tủ điện, cấp thoát nước, ĐHKK bị `UNMAPPED` hoặc bị AI ép nhầm sang dây điện `<=2.5mm2`.
3. **[Nghiêm trọng #3] Bộ lọc rác CAD ngây thơ, không khử trùng lặp hình học và không khoanh vùng khung mặt bằng (`cad_parser.py:32-114, 267-304`):**
   - Cho lọt nguyên layer `'0'` (`4,085m` ở `BG`, `4,754m` ở `BN`), nét đứt `'i_Dut'` (`13,138m` ở `BN`), đường quy hoạch/cây xanh vào bảng dự toán (thậm chí được AI tính thành hàng trăm triệu đồng tiền dây điện!), cộng dồn tất cả các mặt bằng vẽ cạnh nhau trong 1 file DWG (`36` bệ xí thay vì `10`), nhưng lại xóa oan đèn và thiết bị vệ sinh vẽ trên layer `'A-Light'`, `'WALL_LIGHT'`, `'A-TOILET'`.
4. **[Nghiêm trọng #4] Thiếu 100% bóc tách ống gió (`m²`), quy tắc nhân sợi dây đơn/phụ kiện từ CAD và lỗi nhân lặp đoạn đứng (`calculator.py:161-236`, `tasks.py:181-213`):**
   - Hạng mục đi kèm (dây đơn trong ống, đai treo, phụ kiện, vật tư phụ, lắp đặt) chiếm tới **`18.1%` – `20.1%` tổng giá trị dự án** ở `BG` và `BN` nhưng tỷ lệ sinh tự động từ CAD là `0%`; phần ống gió ĐHKK chưa có parser; còn quy tắc đoạn đứng hiện tại cộng lặp tổng số đèn/ổ cắm của cả bản vẽ vào hàng chục layer khác nhau.
5. **[Nghiêm trọng #5] Ô nhiễm dữ liệu kho KB khi nạp file nhiều sheet & Lỗi race condition nhân đôi dòng BOQ (`quote_kb_service.py:130`, `tasks.py:157-178`):**
   - Nạp lẫn cả sheet giá vốn nội bộ (`Giá nét`) và giá chào khách (`CHào giá`) vào chung kho đơn giá tham chiếu mà không phân loại; đồng thời lỗi khóa đồng thời trong Celery worker đang thực sự nhân đôi số dòng `boq_items` (`18` dòng cho `9` thực thể) trên DB thật.

---

### I.3. Top 5 việc nên làm tiếp theo (kèm ước lượng công sức và tác động định lượng tới độ chính xác)

| Ưu tiên | Việc cần làm cụ thể | Ước lượng công sức | Tác động dự kiến đến độ chính xác |
| :---: | :--- | :---: | :--- |
| **1** | **Xây dựng script `backend/scripts/benchmark_accuracy.py` + Khoanh vùng bóc tách (Crop Region/Viewport) + Nâng cấp bộ lọc Layer & Khử trùng lặp hình học:**<br>- Cho phép chọn khung chữ nhật vùng mặt bằng cần bóc trên Canvas (loại bỏ ngay khung tên, sơ đồ nguyên lý, mặt bằng phụ bên cạnh).<br>- Loại bỏ layer `'0'` (khi chỉ chứa nét nền) / nét đứt `LINETYPE` (`DASHED`, `HIDDEN`, `i_Dut`), khử đoạn thẳng/block trùng tọa độ bằng `shapely`, sửa whitelist M&E trước blacklist kiến trúc (`WALL_LIGHT`, `A-TOILET`), và lọc layer rác trước khi cắt `render_polylines[:10000]` + sửa lỗi tô sáng chéo trong `CadCanvasViewer.tsx`. | **3 – 4 ngày** *(24 – 32 giờ)* | Loại bỏ **`80% – 90%` dòng sinh thừa/rác** (xóa ngay vụ nổ giá `13.1 km` nét đứt `i_Dut` và lỗi đếm gấp 3–4 lần thiết bị do đa mặt bằng ở `BN`); khôi phục **100%** hiển thị ống đồng trên Canvas 2D bản vẽ `BG`. |
| **2** | **Tách tuyến ống/cáp theo nhãn Text trên nhánh (Graph/Segment Text Propagation) & Bung Nested Blocks + Tích hợp `ODAFileConverter`:**<br>- Dùng `virtual_entities()` có kiểm soát độ sâu để bung block căn hộ điển hình và cài `ODAFileConverter` Linux `.deb` (hoặc đọc bảng `ACAD_ENHANCEDBLOCK` / `ATTRIB`) để khôi phục tên gốc của các block `*Uxxx`.<br>- Chia đồ thị polyline theo các điểm rẽ nhánh và gán nhãn quy cách gần nhất (`G:Ф15.9,L:Ф9.52`, `D27`, `D32`, `4x16+E10`) cho từng nhánh thay vì gộp cả layer; tự động tách đôi tuyến ống đồng VRF thành 1 dòng ống hơi + 1 dòng ống lỏng. | **5 – 7 ngày** *(40 – 56 giờ)* | Giải quyết nguyên nhân gốc lớn nhất ở Bộ `BG` và `BN`: nâng độ chính xác khối lượng tuyến ống đồng, ống nước ngưng, ống PPR từ mức **gộp sai `+293%` / `0%` khớp cỡ** lên mức **tách đúng `60% – 75%` từng đường kính ống và thiết bị**. |
| **3** | **Nối tự động tầng AI RAG sang Kho báo giá `PRIVATE` (`HistoricalQuoteItem`) + Mở rộng `MappingMemory` cho `PRIVATE` + Làm sạch KB:**<br>- Khi `project_mode == PRIVATE`, cho `AiMapperService` tìm ứng viên trực tiếp trên `HistoricalQuoteItem` (và khớp ngữ nghĩa CAD <-> `WorkList` bằng vector + đơn vị thay vì khớp chuỗi tuyệt đối) để điền sẵn tên thương mại + đơn giá gợi ý kèm độ tự tin.<br>- Bổ sung cột `kb_item_id` / `canonical_item_name` vào `mapping_memories` và lọc bỏ các sheet `"Giá nét"`/`"Giá vốn"` khi nạp KB. | **3 – 4 ngày** *(24 – 32 giờ)* | Nâng tỷ lệ tự động khớp & định giá ở chế độ `PRIVATE` từ **`0.00%`** hiện tại lên **`35% – 55%` theo số dòng và giá trị** ngay từ lần chạy tự động đầu tiên (và đạt `>80%` trên các dự án lặp lại cùng chuẩn layer nhờ `MappingMemory`). |
| **4** | **Bổ sung Engine quy tắc sinh hạng mục đi kèm từ CAD & Sửa toàn diện công thức đoạn đứng (`calculator.py`, `tasks.py`):**<br>- Sửa lỗi nhân lặp `total_lighting_blocks` cho mọi layer: chỉ cộng đoạn đứng cho tuyến thực sự kết nối tới chân block thiết bị (hoặc phân bổ đúng 1 lần theo nhóm mạch), kích hoạt `panel_height_m` và trục đứng `riser`.<br>- Xây bảng cấu hình quy tắc hệ thống M&E: đọc nhãn `2x1.5`, `3x2.5+E2.5` để nhân chiều dài dây đơn từ ống luồn; tự sinh dòng đế âm, đai treo (mỗi `1.2m–1.5m` ống/máng), phụ kiện nối và vật tư phụ `%`. | **4 – 5 ngày** *(32 – 40 giờ)* | Thu hồi **`18% – 20%` tổng giá trị dự án** đang bị bỏ sót hoàn toàn (dây đơn, đế âm, giá đỡ, phụ kiện ở `BG` & `BN`) và chấm dứt lỗi cộng khống hàng chục mét đoạn đứng vào các layer không liên quan. |
| **5** | **Nạp bộ định mức Lắp đặt Nhà nước chuẩn + Sửa lỗi Race Condition & Quản lý Revision bản vẽ:**<br>- Dùng `scripts/import_norms.py` nạp bộ định mức Lắp đặt công trình & đơn giá các tỉnh trọng điểm (Hà Nội `01`, Bắc Giang `24`, Bắc Ninh `27`, TP.HCM `79`) kèm bảng tra nội suy chi phí gián tiếp theo loại công trình.<br>- Khóa `Drawing` (`SELECT ... FOR UPDATE`) trong `map_and_calculate_boq_task`, thêm `DELETE /drawings/{id}` và bảo toàn `user_modified_quantity` / đơn giá đã chốt theo khóa `(layer_name, block_name, spec_key)` khi nạp Revision mới. | **3 – 4 ngày** *(24 – 32 giờ)* | Chấm dứt **100%** lỗi nhân đôi dòng BOQ trong DB (`PRJ-VIN-2026`, `PRJ-BN-2026`), giúp chế độ `STATE` hoạt động thực chất tại Hà Nội / Bắc Ninh / Bắc Giang và bảo vệ công sức kiểm duyệt của kỹ sư QS qua các lần đổi bản vẽ. |

---

### I.4. Danh sách câu hỏi chưa thể tự kết luận từ code/dữ liệu và cần Chủ dự án xác nhận thêm

1. **Về Bộ đối chứng số 3 (`docs/Vin/`):** Cả file báo giá `2026.12.07 BG Van phong Vin Ocean Park.xls` lẫn 3 file CAD `KT-1101_MB.dwg`, `KT-2001_MD.dwg`, `KT-3001_MC.dwg` đều là **100% hạng mục Phá dỡ - Kết cấu - Xây trát - Nội thất kiến trúc (không có M&E)**. Bạn muốn hệ thống mở rộng sang bóc tách cả Xây dựng dân dụng (`m²` tường/sàn/trần, `m³` bê tông, `kg` cốt thép), hay đây là bộ hồ sơ đặt nhầm và bạn sẽ cung cấp lại bộ báo giá + bản vẽ **M&E** của Vin Ocean Park?
2. **Về phạm vi bản vẽ của Bộ 1 (`docs/BG/`) và Bộ 2 (`docs/BN/`):**
   - Ở **Bộ `BG`**, báo giá có 2 sheet `Nhà máy số 3` và `Nhà máy số 5`, trong khi chỉ có 1 file DWG `CN1-2F New layout - A1 - Rev 12026.11.21.dwg` (số lượng thiết bị trên bản vẽ này xấp xỉ tổng của cả 2 nhà máy cộng lại). Mặt bằng `CN1-2F.dwg` chính xác là vẽ gộp cả Nhà máy 3 + Nhà máy 5 trên cùng bản vẽ hay còn thiếu file CAD tầng/xưởng khác?
   - Ở **Bộ `BN`**, báo giá có bảng `B3-DHKK` (`513.89 triệu đ`), nhưng trong `docs/BN/` chỉ có `3.Điện` và `4.nước`. Bạn có file CAD Điều hòa thông gió của dự án Toàn Cầu Plaza Bắc Ninh không? Đồng thời sheet `B2-CAP THOAT` ghi tiêu đề *"DỰ ÁN: VILLA VƯỜN ĐÀO"* có đúng là khớp với file `4.nước/NUOC 16.07.26.dwg` không?
3. **Về chính sách bảo mật dữ liệu gửi ra LLM đám mây:** Hiện hệ thống đang gửi tên layer/block/ghi chú CAD và **25 dòng đầu của mỗi sheet Excel báo giá cũ** (chứa tên khách hàng và đơn giá thực) ra API ngoài (`deepseek/deepseek-flash`). Chính sách nội bộ có cho phép gửi dữ liệu báo giá ra API DeepSeek không, hay bắt buộc phải chuyển hoàn toàn sang LLM chạy cục bộ qua Ollama?
4. **Về căn cứ pháp lý chế độ `STATE` (`"Thông tư 38/2026/TT-BXD"`):** Chuỗi `"TT 38/2026/TT-BXD"` và bộ tỷ lệ cứng (`C=6.5%`, `LT=1.1%`, `TT=2.0%`, `TL=5.5%`) trong code hiện là dữ liệu mẫu giả lập. Khi vận hành thật cho dự án vốn Nhà nước, bạn muốn áp dụng đúng hệ thống định mức hiện hành nào của Bộ Xây dựng (ví dụ `TT 12/2021/TT-BXD` + `TT 09/2024/TT-BXD`) và cần nạp sẵn đơn giá địa phương của những tỉnh/thành nào?
5. **Về giấy phép cài đặt `ODAFileConverter` và xử lý sheet `"Giá nét"`:** Máy chủ chạy Docker nội bộ có được phép tải và đóng gói binary miễn phí `ODAFileConverter` (`.deb` của Open Design Alliance) vào image worker để giải quyết triệt để lỗi Dynamic Block `*Uxxx` của LibreDWG không? Và với các file báo giá cũ có cả sheet `Giá nét` (giá vốn) lẫn `CHào giá` (giá bán) như file `Vin`, bạn muốn hệ thống chỉ nạp giá bán hay lưu tách riêng 2 cột *Giá vốn tham khảo* và *Giá chào tham khảo*?
