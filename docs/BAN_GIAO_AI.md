# Bàn giao MandE cho AI tiếp nhận

Cập nhật ngày 17/12/2026 theo giờ Việt Nam. Tài liệu này ghi lại trạng thái sau Phase 9 và cách kiểm chứng lại khi người dùng giao việc tiếp theo.

## 1. Trạng thái khi bàn giao

- Workspace Windows PowerShell tại `C:\Users\admin\Documents\MandE`. Nhánh `accuracy/phase-9`, commit hiện tại `d120c77`.
- Phase 9 đã hoàn tất. Các commit được tạo cục bộ, chưa push. Commit `2386df0` chứa thay đổi ứng dụng cuối cùng. Sau đó `ca562d1` bổ sung chẩn đoán chỉ đọc và `d120c77` cập nhật changelog.
- Lúc kiểm tra, `.gitignore` đang có thay đổi sẵn và `docs/E2E_PHASE4B_REPORT.md` chưa được Git theo dõi. Giữ nguyên cả hai khi tiếp nhận. Chạy `git status --short --branch` và `git log --oneline -5` để kiểm tra lại trạng thái làm việc.
- MandE bóc tách bản vẽ DWG/DXF và lập BOQ, báo giá cơ điện. FastAPI nhận bản vẽ và lưu vào MinIO. Celery CAD đọc hình học, phân tờ và tạo số đo. Celery AI thực hiện ánh xạ, tính BOQ. PostgreSQL/pgvector lưu dữ liệu và Next.js hiển thị kết quả, cảnh báo và trạng thái duyệt. [README dự án](../README.md)

## 2. Ràng buộc từ các phase trước

- Giữ nguyên dữ liệu gốc và thay đổi sẵn của người dùng. Không push, sửa remote hoặc viết lại lịch sử. Không đưa `.env`, khóa API, dữ liệu CAD/báo giá trong `docs/BG`, `docs/BN`, `docs/Vin`, `docs/dxf`, `*.dump` hoặc file export vào commit.
- Chạy thử live trên `mande_e2e` sau khi xác minh project Docker và DB đích. Không truy cập hoặc chạy migration vào DB chính. Không dùng `docker compose down -v`, xóa volume hoặc reset DB. Các báo cáo chi tiết trong `benchmarks/reports/` được Git bỏ qua.
- Với công việc sửa logic trong các phase accuracy, viết và chạy test tái hiện trước khi sửa. Hoàn thành từng hạng mục rồi chạy pytest, TypeScript và benchmark theo yêu cầu của phase đó. Báo số đo thật, kể cả khi xấu đi. Tách `auto` và `assisted`. Các manifest assisted mô tả lựa chọn của kỹ sư trên dữ liệu dev.
- Giữ logic ứng dụng tổng quát. Tên block, lớp và tờ của case dev chỉ thuộc manifest hoặc bằng chứng chẩn đoán. Không chỉnh ngưỡng để khớp báo giá. Mọi khối lượng phụ thuộc quy tắc cần giữ dấu vết theo tờ, nguồn CAD, quy tắc và trạng thái duyệt.

## 3. Docker đã dùng trong Phase 9

Compose project `mande_phase4b_e2e_20261216` có sáu service đã chạy để kiểm chứng.

| Service | Vai trò |
| --- | --- |
| `backend` | FastAPI tại `127.0.0.1:18000`, API dưới `/api/v1` |
| `celery_cad_worker` | Đọc CAD, phân tờ, bóc tách khối lượng |
| `celery_ai_worker` | Ánh xạ và tính BOQ |
| `postgres` | PostgreSQL/pgvector, DB `mande_e2e` |
| `redis` | Hàng đợi và kết quả Celery |
| `minio` | Tệp bản vẽ và dữ liệu render |

Lần kiểm chứng Phase 9 kết thúc với sáu service này đã dừng và volume còn nguyên. Container DB chính `me_postgres` lúc đó ở trạng thái `exited`. Frontend không được khởi chạy trong Phase 9. Đây là trạng thái ghi nhận lúc kết thúc, cần kiểm tra lại trước lần chạy mới.

Ba file `runtime.env`, `copy.yml`, `stack.yml` còn có trong thư mục cấu hình cục bộ dưới `$env:TEMP` lúc bàn giao. Đoạn sau chỉ kiểm tra các container của stack cô lập. Nếu thiếu cấu hình trên máy tiếp nhận, dừng việc chạy live và xác minh lại cấu hình cô lập.

```powershell
$isolated = Join-Path $env:TEMP 'mande_phase4b_e2e_20261216'
$composeArgs = @('-p', 'mande_phase4b_e2e_20261216', '--env-file', (Join-Path $isolated 'runtime.env'), '-f', (Join-Path $isolated 'copy.yml'), '-f', (Join-Path $isolated 'stack.yml'))
docker compose @composeArgs ps -a
```

Khi có yêu cầu chạy lại và đã xác minh stack, dùng `docker compose @composeArgs start postgres redis minio backend celery_cad_worker celery_ai_worker`. Sau khi sửa mã đã mount, restart `backend`, `celery_cad_worker`, `celery_ai_worker` trong đúng project này. Benchmark kiểm tra project, cổng loopback, DB và mã backend đang được mount trước khi upload. Khi xong, dùng `docker compose @composeArgs stop` để giữ dữ liệu kiểm chứng. [Hướng dẫn benchmark](../benchmarks/README.md)

## 4. Kết quả Phase 9 và điểm nối tiếp

| Hạng mục | Kết quả đã quan sát | Giới hạn |
| --- | --- | --- |
| Đo tim tuyến từ đường viền trong block | Quy tắc bật tường minh theo dự án hoặc toàn hệ thống, theo block hoặc lớp. Duyệt tối đa ba cấp, áp dụng transform, cắt theo tờ và lưu số viền gốc, viền giữ lại, bề rộng, handle và chiều dài ước tính. BN DIEN assisted đo **351,6724 m** cho nhóm 50 mm trên các tờ máng dùng để đối chiếu, so với **1.190,14 m** trong báo giá. | Còn **838,4676 m** chưa giải thích. Tổng 50 mm trên mọi tờ là **1.406,6896 m**, có bản sao trên các tờ bộ môn khác. Phụ kiện và đoạn uốn chỉ được ước tính. Live đã thử project/block qua API. Chọn layer có test fixture. Phạm vi global và giao diện mới chưa được thử trên trình duyệt. |
| Thiết bị chưa phân loại | BN DIEN automatic tăng từ **0 lên 34 công tắc** so với **36** báo giá. Assisted giữ **28** trên các tờ đã phân loại. Ổ cắm giữ **11/41** ở cả hai chế độ. BOQ có nhãn `chưa phân loại` và số vị trí theo tờ. | Sáu vị trí chênh giữa auto và assisted thuộc phạm vi tờ rộng hơn. Chưa xác minh đó là công tắc đúng chủng loại. Trong nhóm `O8`, tám vị trí ở tầng hầm và ba vị trí ở tầng một. Chưa xác định được 30 ổ cắm còn thiếu. |
| Chẩn đoán khoảng trống ánh xạ | Có nhóm BOQ ứng viên nhưng chưa xác minh liên kết cho **39 dòng BG**, **19 dòng BN DIEN** và **2 dòng BN NUOC**, tương ứng khoảng **1,411 tỷ**, **702,9 triệu** và **3,39 triệu VND** theo báo giá. | Đây là giá trị tham chiếu của các dòng ứng viên, chưa phải sai số hay số tiền có thể thu hồi. Báo cáo tách liên kết đã xác minh, thiếu bóc tách và thiếu bằng chứng. Tên công trình giữa báo giá và bản vẽ BN NUOC chưa khớp. |

Kết quả benchmark cuối có **16 anchor automatic** và **13 anchor assisted**. Chỉ hai khối lượng đổi so với Phase 8. Sáu lượt benchmark cuối của ba hạng mục đều hoàn tất. Bộ test backend lần lượt qua **66, 67 và 67 test**. Lần cuối có **10 test benchmark** qua và `tsc --noEmit` trả mã `0`. Đây là kết quả của các lần chạy trước, không phải kết quả test mới lúc viết bàn giao. Cả ba dự án thực tế là dữ liệu dev. Chưa có dự án held-out được chạy.

Migration `20261216_0010` tạo bảng `cad_outline_rules` và đã được áp dụng trên `mande_e2e`. Downgrade về `20261216_0009` đã được thử trong transaction rollback. Sau rollback, DB cô lập ở `20261216_0010` và còn bảng quy tắc. Nếu cần downgrade thật theo yêu cầu của người dùng, cần tắt các quy tắc đã áp dụng rồi recount để loại các số đo đã lưu trước khi bỏ bảng. [Changelog Phase 9](CHANGELOG_ACCURACY.md#phase-9--outline-takeoff-fixture-fallback-and-mapping-gaps)

## 5. Mã nguồn, báo cáo và cách chạy lại

| Cần tìm | Tệp |
| --- | --- |
| Đo đường viền và hợp nhất kết quả CAD | [cad_outlines.py](../backend/app/services/cad_outlines.py), [cad_parser.py](../backend/app/services/cad_parser.py) |
| Lưu quy tắc, review và chạy lại BOQ | [drawings.py](../backend/app/api/v1/endpoints/drawings.py), [cad_sheet_store.py](../backend/app/services/cad_sheet_store.py), [tasks.py](../backend/app/workers/tasks.py) |
| Giao diện quy tắc và breakdown | [CadSheetsPanel.tsx](../frontend/src/components/CadSheetsPanel.tsx), [BoqTable.tsx](../frontend/src/components/BoqTable.tsx) |
| Benchmark và chẩn đoán theo dòng báo giá | [run.py](../benchmarks/run.py), [report.py](../benchmarks/report.py), [mapping_gap.py](../benchmarks/analysis/mapping_gap.py) |
| Bằng chứng cuối | [Automatic](../benchmarks/reports/summary_20261216T161746962568Z.md), [assisted](../benchmarks/reports/summary_20261216T162147991712Z.md), [mapping gap và socket census](../benchmarks/reports/phase9_mapping_gaps.md) |
| So sánh từng anchor | [Item 1](../benchmarks/reports/phase9-item1-comparison.md), [Item 2](../benchmarks/reports/phase9-item2-comparison.md), [Item 3](../benchmarks/reports/phase9-item3-comparison.md) |

Chạy từ thư mục gốc của workspace. Hai lệnh benchmark live tạo các dự án thử mới trên stack đã xác minh. Lệnh chẩn đoán cuối chỉ đọc JSON và workbook rồi ghi báo cáo cục bộ.

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location

Push-Location frontend
node .\node_modules\typescript\bin\tsc --noEmit --incremental false
Pop-Location

.\.venv\Scripts\python.exe -m unittest benchmarks.test_benchmark benchmarks.test_mapping_gap -v
.\.venv\Scripts\python.exe -m benchmarks.run --all --mode auto
.\.venv\Scripts\python.exe -m benchmarks.run --all --mode assisted
.\.venv\Scripts\python.exe -m benchmarks.analysis.mapping_gap --auto benchmarks/reports/summary_20261216T161746962568Z.json --assisted benchmarks/reports/summary_20261216T162147991712Z.json
```

Các báo cáo và cấu hình tạm ngoài Git nằm trên máy hiện tại. Khi chuyển workspace, cần kiểm tra lại file riêng tư, báo cáo và cấu hình cô lập mà công việc được giao cần dùng. Phase 9 đã dừng ở đây. Chưa có phạm vi triển khai phase tiếp theo được giao.
