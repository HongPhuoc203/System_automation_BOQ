# Hệ thống Bóc tách Khối lượng (BOQ) & Lập Dự toán Cơ điện M&E từ Bản vẽ CAD (DWG/DXF)

Dự án monorepo theo kiến trúc tách biệt **Hình học/Toán học thuần Python** (`ezdxf`, `shapely`, `rtree`) và **AI Ngữ nghĩa** (`litellm` + `pgvector` Hybrid RAG + Pydantic Structured Output), tuân thủ định mức nhà nước Việt Nam (**Thông tư 38/2026/TT-BXD - Phụ lục III, IV, VII**).

## 1. Cấu trúc Monorepo

```text
├── .env.example
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   ├── tests/
│   │   └── test_cad_parser.py
│   └── app/
│       ├── main.py
│       ├── core/config.py
│       ├── db/{base.py,session.py,models.py}
│       ├── schemas/boq.py
│       ├── services/
│       │   ├── cad_parser.py
│       │   ├── dwg_converter.py
│       │   ├── storage.py
│       │   ├── ai_mapper.py
│       │   ├── calculator.py
│       │   └── excel_exporter.py
│       ├── workers/{celery_app.py,tasks.py}
│       └── api/v1/endpoints/{drawings.py,boq.py,norms.py}
└── frontend/
    └── src/app/page.tsx
```

## 2. Chạy hệ thống bằng Docker Compose

1. Tạo file `.env` từ mẫu:
   ```bash
   cp .env.example .env
   ```
   Cập nhật API key cho LLM trong `.env` (ví dụ `GEMINI_API_KEY` hoặc `OPENAI_API_KEY` hoặc trỏ `LITELLM_CHAT_MODEL` sang Ollama local).

2. Khởi chạy toàn bộ stack (PostgreSQL 16 + pgvector, Redis, MinIO, Backend API, Celery CAD Worker, Celery AI Worker, Frontend):
   ```bash
   docker compose up --build
   ```

3. Truy cập các giao diện:
   - **Swagger UI (API Docs):** http://localhost:8000/docs
   - **Frontend Next.js:** http://localhost:3000
   - **MinIO Console:** http://localhost:9001

## 3. Nạp dữ liệu định mức mẫu (TT 38/2026/TT-BXD) & Kiểm thử nhanh

1. Mở Swagger UI tại http://localhost:8000/docs.
2. Gọi `POST /api/v1/norms/seed-sample` để nạp nhanh các mã định mức mẫu cho hệ **Chiếu sáng & Ổ cắm** (`BA.11101`, `BA.11205`, `BA.12101`, `BA.13101`, `BB.21101`) và bảng đơn giá địa phương mẫu (`province_code = "79"` - TP.HCM, hiệu lực `2026-01-01`).
3. Test nhanh bóc tách DXF không cần đợi queue bằng `POST /api/v1/drawings/parse-preview`.
4. Luồng xử lý bất đồng bộ đầy đủ:
   - `POST /api/v1/projects` -> tạo dự án
   - `POST /api/v1/drawings/upload` -> upload `.dwg`/`.dxf` lên MinIO và đẩy vào `cad_queue` -> `ai_queue`
   - `GET /api/v1/drawings/{drawing_id}/status` -> theo dõi trạng thái job
   - `PATCH /api/v1/drawings/{drawing_id}/elevations` -> cấu hình cao độ trần/đèn/công tắc/ổ cắm để tính chiều dài đứng
   - `GET /api/v1/drawings/{drawing_id}/boq` -> xem bảng BOQ
   - `POST /api/v1/boq/{boq_item_id}/approve` -> duyệt & lưu vào `MappingMemory`
   - `GET /api/v1/drawings/{drawing_id}/export-excel` -> tải file Excel 2 sheet (`Du toan dinh muc VL-NC-M` và `Bang bao gia BOQ`).

## 4. Lưu ý tích hợp ODA File Converter (cho file `.dwg`)

Để xử lý trực tiếp file `.dwg` trên Linux container (`celery_cad_worker`), tải gói `.deb` của **ODA File Converter** từ Open Design Alliance, đặt vào `backend/installers/` và bỏ comment 2 dòng `COPY` / `RUN dpkg -i` trong `backend/Dockerfile`. Nếu chưa cài ODA, hệ thống vẫn hỗ trợ upload trực tiếp file `.dxf`.

## 5. Khởi tạo báo giá có hoặc chưa có list công việc

Sau khi cập nhật backend, chạy migration để lưu danh mục và các quyết định đối chiếu theo dự án.

```bash
docker compose exec backend alembic upgrade head
```

- **Đã có list** — Chọn **Nhập list công việc**, tải Excel, chọn sheet, phạm vi dòng và số cột. Xem trước dòng mới, dòng trùng và xung đột trước khi lưu. Trong từng công tác, có thể ghép nhiều dòng CAD cùng đơn vị rồi chốt khối lượng từ list, CAD hoặc số điều chỉnh. Dòng ngoài phạm vi có thể đánh dấu **Ngoài báo giá**.
- **Chưa có list** — Chọn **Tạo danh mục từ bản vẽ**, tải bản vẽ và rà soát BOQ nháp do hệ thống bóc. Có thể nhập list sau đó và đối chiếu với các dòng CAD hiện có.
- **Xuất toàn dự án** — Nếu có list, Excel sử dụng các công tác đã chốt trong list. Các dòng CAD chưa ghép vẫn có thể xem trong bảng BOQ của bản vẽ. Nếu chưa có list, Excel sử dụng BOQ CAD hiện có.

### Đơn vị đo CAD và đơn vị định mức

Khối lượng tuyến CAD dùng mét. Đơn vị định mức và khối lượng áp định mức được hiển thị riêng trong chế độ Nhà nước và Excel. Ví dụ, 250 m được tính theo 2,5 đơn vị định mức 100 m. Định mức sai loại đơn vị phải được ghép lại. Khi triển khai bản cập nhật này, chạy `alembic upgrade head` và khởi động lại worker AI để các lượt bóc mới dùng quy tắc đã cập nhật.

### Đối chiếu và chào giá theo hệ

- Sau khi nhập list và tải CAD, chọn phạm vi trong **Danh mục công việc** rồi bấm **Xem tổng dự kiến** hoặc **Tải Excel nháp**. Bản nháp ưu tiên khối lượng QS đã chốt và khối lượng sẵn có trong list. Với dòng trắng khối lượng, hệ thống đề xuất số bóc khi tìm được một kết quả CAD duy nhất cùng tên, quy cách và đơn vị. Các quy tắc tai kẹp và đế âm/nổi chỉ đề xuất khi xác định được đầy đủ dòng làm căn cứ.
- Tổng nháp là phần đã tính được trước thuế và chi phí gián tiếp. Excel ghi rõ nguồn khối lượng, nguồn giá, dòng còn thiếu dữ liệu và CAD chưa ghép. Việc xem hoặc xuất nháp không lưu quyết định thay QS.

- Với các bảng giữ cấu trúc như Bắc Ninh, chọn thêm cột **Số thứ tự / nhóm**, **Thành tiền chính** và **Hệ của sheet**. Dòng tủ có thành tiền chính và các linh kiện tiếp theo có số thứ tự, thành tiền chính để trống sẽ được nhận diện thành cụm. Mở dòng tủ để chọn **Tính trọn bộ tủ** hoặc **Tính từng linh kiện**. Dòng chỉ diễn giải vẫn có trên sheet chi tiết.
- Với sheet `B1-DIEN, DIEN NHE`, chọn phạm vi dòng 15–146, cột công việc 2, nhãn hiệu 3, đơn vị 5, khối lượng 6, số thứ tự 1, đơn giá vật tư 11, nhân công 12, thành tiền 14 và ghi chú 15. Có thể nhập lại đúng file để bổ sung các trường cấu trúc cho các dòng đã nhập mà không phải chốt lại khối lượng.
- **Chuẩn bị bản gửi khách** cho phép chọn các sheet, ghi điều kiện thương mại và nhập chi phí cố định hoặc phần trăm trên tổng trực tiếp. Xuất gửi khách yêu cầu chốt khối lượng và giá cho các công tác được chọn. Khi giá hợp lệ là 0, nhập 0 vào ô đơn giá để xác nhận.
- Giá từ cột Excel đã chọn được giữ theo từng dòng. **Tra giá cùng nhóm và quy cách** chỉ đề xuất dòng cùng tên, nhóm và đơn vị từ Kho báo giá, có xét quy cách và nhãn hiệu khi được khai báo. Chọn giá và chốt dòng để áp dụng.
- Với công tác dạng lô/gói có khối lượng 1, chọn **Tính theo tỷ lệ chi phí nhóm**, nhóm làm căn cứ và loại chi phí. Đơn giá động trong Excel sẽ tính lại theo các công tác tính tiền của nhóm. Sau khi sửa tổng tiền trong Excel, xuất lại để cập nhật phần bằng chữ.
# System_automation_BOQ
