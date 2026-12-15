# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 6 — MODULE 3 (`21/12/2026` – `27/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)**
- **Phạm vi báo cáo:** Hoàn thành **Đầu việc 6.3** (*Giao diện Kiểm duyệt QC CLO2 & Kết xuất Biên bản Bảo trì PDF Thật Chuẩn IEC TS 62446-3 bằng Typst `v0.12.0` + `tokio::task::spawn_blocking` + WASM Blob Download*) và **Đầu việc 6.0** (*Gia cố Tính Đúng đắn Dữ liệu, Hiệu năng & An toàn Runtime trước khi Chạy Thực nghiệm — Contract-Preserving Hardening*). Bảo toàn `100%` 7 bảng chuẩn 3NF ERD, `DATA_CONTRACT.md`, `solar_shared` DTOs và 4 hàm FFI lõi của `maplibre_bridge.js`.

---

## 1. TỔNG QUAN CÁC HẠNG MỤC ĐÃ HOÀN THÀNH

| Mã hạng mục | Hạng mục công việc | Tệp mã nguồn đã hoàn thiện trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`6.3`** | **Kiểm duyệt QC (CLO2) & Kết xuất Biên bản PDF Thật Chuẩn IEC TS 62446-3 bằng Typst:** Dựng template Typst `v0.12.0` (`iec_62446_3_report.typ`) đọc `report_data.json` + ảnh cắt RGB/Thermal, biên dịch bất đồng bộ qua `tokio::task::spawn_blocking` với cơ chế `TempDirGuard` dọn file tạm bằng RAII, xuất `POST /api/campaigns/:id/report.pdf` + `GET .../report.csv` (UTF-8 BOM), tích hợp hàng đợi QC `GET .../qc_queue` (`Pending`, `Human Review Ratio`, `Online Precision`) và nút tải Blob PDF/CSV trên WASM (`URL.createObjectURL`). | - [report.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/report.rs)<br>- [iec_62446_3_report.typ](../../../modules/module3_digital_twin_app/templates/iec_62446_3_report.typ)<br>- [report_modal.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/report_modal.rs)<br>- [left_sidebar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/left_sidebar.rs)<br>- [benchmark_week6_typst_pdf.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week6_typst_pdf.py) | **Hoàn thành `100%`** |
| **`6.0A`** | **Gia cố PostGIS Schema, Trigger & MVT (`EPSG:3857` + `pg_trgm`):** Kích hoạt extension `pg_trgm` và tạo 3 GIN trigram index (`module_id`, `block_code`, `string_code`); bổ sung cột `geom_3857 GEOMETRY(Polygon, 3857)` kèm trigger `BEFORE INSERT OR UPDATE OF geom` và GIST index để `get_solar_modules_mvt` lọc không cần `ST_Transform` lặp lại ở zoom thấp; sửa trigger `02_triggers.sql` bỏ qua đợt `'PENDING'`/`'FAILED'` rỗng khi xét `MAX(flight_date)` và thêm trigger `AFTER DELETE ON flight_campaigns` triệt tiêu triệt để Ghost State khi xóa chiến dịch qua `ON DELETE CASCADE`; tạo migration idempotent áp dụng an toàn lên volume đang chạy. | - [01_schema.sql](../../../infra/postgres/init/01_schema.sql)<br>- [02_triggers.sql](../../../infra/postgres/init/02_triggers.sql)<br>- [03_mvt_funcs.sql](../../../infra/postgres/init/03_mvt_funcs.sql)<br>- [20261214_task6_0_hardening.sql](../../../infra/postgres/migrations/20261214_task6_0_hardening.sql) | **Hoàn thành `100%`** |
| **`6.0B`** | **Gia cố Rust `Axum` Backend (`AppError`, CTE, Streaming Multipart, Selective Cache & `ETag`):** Tách `get_blocks_summary` thành 2 CTE độc lập (`string_stats` và `module_stats`) diệt lỗi tích Đề-các SQL; chuyển `parse_upload_multipart` sang stream trực tiếp chunk xuống đĩa (`tokio::fs::File` + `AsyncWriteExt`), chỉ giữ `<= 256 KB` đầu trong RAM để kiểm tra magic byte JPEG `[0xFF, 0xD8, 0xFF]` và parse DJI XMP; thêm `AppError` che giấu chuỗi lỗi SQL nội bộ trên HTTP `500`; thay `tile_cache.clear()` toàn cục bằng xóa có chọn lọc theo tiền tố `plant_id:` kèm hỗ trợ `ETag` / `If-None-Match` (`304 Not Modified`). | - [errors.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/errors.rs)<br>- [main.rs (Backend)](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs) | **Hoàn thành `100%`** |
| **`6.0C`** | **Gia cố `Leptos WASM` Frontend & `MapLibre` Bridge:** Đồng bộ động `capacity_mwp` từ `GET /api/plants`; chia lô upload thông minh theo cặp `_W`/`_T` (`<= 6` cặp/lô và `< 48 MB/lô`, chỉ bật `is_final_strip=true` ở lô cuối); hoàn thiện hàng đợi `!isMapStyleReady()` cho toàn bộ lệnh `setFeatureState`/`setFilter`/opacity/visibility/highlight và throttle `mousemove` bằng `requestAnimationFrame`; bổ sung bộ đếm `request_epoch` chống Race Condition khi đổi nhanh nhà máy/đợt bay/tấm pin; thêm `debounce 250 ms` cho ô tìm kiếm `#global-module-search`. | - [maplibre_bridge.js](../../../modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js)<br>- [map_bridge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/map_bridge.rs)<br>- [state.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/state.rs)<br>- [api.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/api.rs)<br>- [main.rs (Frontend)](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/main.rs)<br>- [left_sidebar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/left_sidebar.rs)<br>- [inspector_drawer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/inspector_drawer.rs)<br>- [top_command_bar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/top_command_bar.rs) | **Hoàn thành `100%`** |

---

## 2. ĐỐI CHIẾU CÁC LỖI RUNTIME & TOÀN VẸN DỮ LIỆU ĐÃ XỬ LÝ (TRƯỚC $\rightarrow$ SAU)

### 2.1. Tầng Cơ sở dữ liệu PostGIS & Truy vấn SQL (`6.0A`)

| Vấn đề trước khi gia cố | Giải pháp Contract-Preserving đã cài đặt | Ý nghĩa vận hành thực nghiệm |
| :--- | :--- | :--- |
| **1. Lỗi tích Đề-các SQL trong `get_blocks_summary`:** Tham gia cùng lúc `LEFT JOIN solar_strings` và `LEFT JOIN solar_modules` trên `b.id` khiến `COUNT(m.module_id)` và `coa2_count`/`coa3_count` bị nhân bội theo số string mỗi block. | Tách thành 2 CTE độc lập `string_stats` và `module_stats` trong [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs) rồi `LEFT JOIN` về `solar_blocks b`. | Bảo toàn `SUM(module_count) = 145.979` khớp chính xác từng tấm của 4 nhà máy (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`). |
| **2. Ghost State cấp CSDL khi tạo đợt rỗng hoặc xóa đợt mới nhất (`ON DELETE CASCADE`):** `MAX(flight_date)` từng tính cả đợt `'PENDING'` rỗng; khi xóa `flight_campaigns`, dòng cha bị xóa trước nên `AFTER DELETE` trên `module_inspection_logs` đọc `v_camp_date = NULL` và bỏ qua cập nhật `solar_modules`. | (i) Lọc đợt hợp lệ có `status NOT IN ('PENDING', 'FAILED')` và `EXISTS (SELECT 1 FROM module_inspection_logs ...)`; (ii) Thêm fallback lấy `plant_id` từ `solar_modules` và trigger `trg_reconcile_plant_after_campaign_delete` (`AFTER DELETE ON flight_campaigns`) tự đồng bộ lại toàn nhà máy về đợt hợp lệ kế tiếp hoặc `NORMAL / CoA 1`. | Xóa hoàn toàn lỗi "Bóng ma Trạng thái" được ghi nhận từ Tuần 4 ngay cả khi xóa thẳng bản ghi trong `flight_campaigns` hay tạo nhiều đợt bay nháp `'PENDING'`. |
| **3. Chi phí `ST_Transform` lặp lại trong `get_solar_modules_mvt` & `ILIKE` quét tuần tự:** Mỗi lần cắt tile ở zoom 14–16 đều gọi `ST_Transform(m.geom, 3857)` trên hàng chục nghìn polygon; `ILIKE '%...%'` không có trigram index. | Bổ sung cột `geom_3857 GEOMETRY(Polygon, 3857)` tự đồng bộ qua `trg_sync_solar_module_geom_3857` + GIST `idx_solar_modules_geom_3857`; kích hoạt `pg_trgm` + 3 GIN index cho `module_id`, `block_code`, `string_code`. | Giảm mạnh chi phí CPU PostGIS khi sinh MVT ở zoom thấp và giữ thời gian tìm kiếm trên `145.979` tấm pin ở mức vài mili-giây. |

### 2.2. Tầng Rust `Axum` Backend & Giao thức HTTP (`6.0B`)

1. **Streaming Multipart Upload (`stream_multipart_field_to_disk`) & Kiểm tra Magic Byte JPEG:**
   - Thay thế `field.bytes().await` (từng nạp toàn bộ từng ảnh hàng chục MB vào RAM trước khi ghi) bằng vòng đọc từng `chunk` (`field.chunk().await`) ghi thẳng xuống `tokio::fs::File` qua `AsyncWriteExt`.
   - Chỉ giữ tối đa `256 KB` đầu tệp (`MAX_XMP_HEAD_BYTES`) trong `head_buf` để kiểm tra **JPEG Magic Signature** `[0xFF, 0xD8, 0xFF]` (`is_valid_jpeg_magic`) và bóc tách `<x:xmpmeta>` + JPEG SOF `DewarpData`. Tệp vượt `64 MB` hoặc sai chữ ký JPEG bị từ chối tức thì (`400 Bad Request`) và xóa sạch tệp tạm trong request.
2. **Xóa Cache MVT Có chọn lọc & Hỗ trợ `ETag` (`304 Not Modified`):**
   - `tile_cache` lưu `CachedMvtTile { bytes, etag }` với hàm băm nhanh `FNV-1a 64-bit` (`compute_mvt_etag`). Khi trình duyệt gửi `If-None-Match` khớp, `get_mvt_tile` trả ngay `304 Not Modified` không tốn băng thông truyền tải tile nhị phân.
   - `invalidate_plant_tile_cache` xóa có chọn lọc theo tiền tố `"{plant_id}:"` trong cả `spawn_redis_pubsub_bridge` (lắng nghe `pubsub:solargis:campaign_events` và `pubsub:solargis:ortho_events`) lẫn `patch_inspection_qc`, giữ nguyên bộ đệm của 3 nhà máy còn lại.
3. **Chuẩn hóa `AppError` (Chống rò rỉ thông tin SQL nội bộ):**
   - Mọi lỗi nội bộ (`sqlx::Error`, `spawn_blocking`, I/O) được ghi chi tiết qua `tracing::error!` ở phía Server và trả JSON thông báo an toàn cho Client trên HTTP `500`, không bao giờ để lộ tên bảng, cột hay chuỗi lỗi SQLx thô.

### 2.3. Tầng `Leptos WASM` Frontend & `MapLibre` WebGL (`6.0C`)

1. **Upload theo Lô Thông minh (`group_files_into_upload_chunks`):** Tự động gom cặp theo tên gốc (`_W`/`_V` đi cùng `_T`/`_IR`) thành từng lô tối đa `6` cặp (`<= 12` tệp) và `< 48 MB`, giữ nguyên `is_final_strip=true` chỉ ở lô cuối cùng, hiển thị tiến độ `Đang tải lô i/N...` để trình duyệt không cạn RAM khi nạp cả trăm ảnh UAV.
2. **Hàng đợi `isMapStyleReady()` & Throttle `mousemove`:** Trong `maplibre_bridge.js`, mọi thao tác từ Rust WASM trước khi MapLibre hoàn tất nạp style (`apply_campaign_fault_states`, `upsert_single_module_state`, `apply_coa_or_fault_filter`, `set_ortho_layer_opacity`, `set_module_layers_visibility`, `highlight_module_mvt`) đều được xếp hàng và replay đúng thứ tự trong `map.once('load')`. Sự kiện `mousemove` được gom nhịp qua `requestAnimationFrame` để không làm bão hòa cầu FFI WASM–JS.
3. **Chống Race Condition (`request_epoch`) & Debounce `250 ms`:** Bổ sung 3 bộ đếm đơn điệu (`plant_request_epoch`, `campaign_request_epoch`, `module_detail_epoch`) trong `AppSignals`; mọi phản hồi `await` cũ hơn epoch hiện tại bị hủy bỏ trước khi chạm `Signal`. Ô tìm kiếm `#global-module-search` chờ `250 ms` (`sleep_ms`) trước khi gọi `/api/modules/search`. Đồng thời `ExplorerTab::Overview` đọc động `capacity_mwp` từ `GET /api/plants`.

---

## 3. KẾT QUẢ KIỂM THỬ OFFLINE & ĐO THỰC NGHIỆM LIVE TRÊN DOCKER (`14/12/2026` – `15/12/2026`)

### 3.1. Kiểm thử Biên dịch & Unit Tests Offline (`cargo test --offline`)
Toàn bộ kiểm thử đơn vị (Unit Test) và biên dịch chéo WASM đã được xác minh trực tiếp offline bằng `cargo --offline` với bộ biên dịch MSVC `14.29.30133`:

| Lệnh kiểm thử đã thực thi | Phạm vi xác minh | Kết quả quan sát thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| `cargo test -p solar_backend --offline` | - 4 unit test Đầu việc `6.3` (`test_compute_qc_ratios_clo2_target`, `test_sanitize_crop_subpath_blocks_traversal`, `test_build_campaign_csv_has_bom_and_escaping`, `test_temp_dir_guard_cleans_up`)<br>- 4 unit test Đầu việc `6.0` (`jpeg_magic_validation_rejects_non_jpeg_headers`, `mvt_etag_is_deterministic_and_matches_if_none_match`, `selective_tile_cache_invalidation_preserves_other_plants`, `app_error_internal_never_leaks_sql_details`) | `running 8 tests`<br>`8 passed; 0 failed; 0 ignored`<br>Exit code: **`0`** (`0.00s` thực thi test) | **PASS `8/8`** |
| `cargo check -p solar_frontend --target wasm32-unknown-unknown --offline` | Kiểm tra kiểu, an toàn bất biến FFI `wasm-bindgen`, Leptos `0.6` signals & toàn bộ chỉnh sửa `state.rs`, `api.rs`, `main.rs`, `left_sidebar.rs`, `inspector_drawer.rs`, `top_command_bar.rs`, `map_bridge.rs` | `Finished dev profile [unoptimized + debuginfo] target(s) in 5.63s`<br>Exit code: **`0`** (Không có lỗi biên dịch) | **PASS `0` lỗi** |

### 3.2. Kết quả Benchmark Đầu việc `6.0` (`week6_0_hardening_benchmark.json` — `6/6` Checks PASS)
Thực thi qua [benchmark_week6_0_hardening.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week6_0_hardening.py) trên cụm container `solargis_postgis`, `solargis_redis`, `solargis_backend` (lưu tại [week6_0_hardening_benchmark.json](metrics/week6_0_hardening_benchmark.json) và [week6_0_hardening_benchmark.csv](metrics/week6_0_hardening_benchmark.csv)):

| Check ID | Hạng mục Kiểm chứng | Kết quả Đo thực tế | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`6.0-01`** | Diệt tích Đề-các SQL `/blocks_summary` & `capacity_mwp` động | Tổng 4 nhà máy khớp **`145.979`** tấm (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`); `GET /api/plants` trả đủ `capacity_mwp` động (`49 / 250 / 50 / 100 MWp`). | **PASS** |
| **`6.0-02`** | Cột chiếu sẵn `geom_3857` & GIST Index (`ST_AsMVT`) | `145.979/145.979` tấm có `geom_3857`; `EXPLAIN ANALYZE` MVT `z=16`: `165,89 ms`; HTTP `nocache=true` P50: **`125,65 ms`** (`1.036.578 B`). | **PASS** |
| **`6.0-03`** | Tìm kiếm `ILIKE` với `pg_trgm` + 3 GIN Indexes (`q=block1_string4`) | `pg_trgm` bật (`4/4` index), **`search_hits = 25`**; `EXPLAIN ANALYZE` DB: **`0,207 ms`**; HTTP search P50: `71,91 ms`. | **PASS** |
| **`6.0-04`** | `ETag` (`304 Not Modified`) & Xóa Cache Có chọn lọc | `If-None-Match` trả HTTP **`304`** trong **`2,99 ms`** (`cached_hit = 7,77 ms`); sau `PATCH /qc` trên `TN19`, cache `TN19` = **`MISS`**, cache `BIM2` vẫn giữ **`HIT`**. | **PASS** |
| **`6.0-05`** | Trigger bỏ qua `PENDING` rỗng & `AFTER DELETE ON flight_campaigns` | Tạo đợt `PENDING` năm `2099` không làm mất `is_latest=true` của đợt thật; chạy `DELETE` (`ON DELETE CASCADE`) tự khôi phục **`3/3` tấm** về `CoA 1` (`NORMAL`) trong `392,72 ms` (`0%` Ghost State). | **PASS** |
| **`6.0-06`** | Streaming Multipart Upload & Chặn JPEG Magic giả | Gửi tệp sai `0xFF 0xD8 0xFF` bị chặn ngay **HTTP `400`** (`14,32 ms`); stream `3` lô × `6` cặp (`36` tệp) đạt **`59,1 cặp/s`**, `Dewarp=18/18`, `RTK=18/18`; RAM container `solargis_backend` ổn định (`9,19 MiB → 13,56 MiB`). | **PASS** |

### 3.3. Kết quả Benchmark Xuất PDF Thật `Typst v0.12.0` (`6.3` — [week6_typst_pdf_benchmark.json](metrics/week6_typst_pdf_benchmark.json))
Thực thi qua [benchmark_week6_typst_pdf.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week6_typst_pdf.py) đo song song biên dịch PDF với `40` yêu cầu Vector Tile `.mvt` chạy đồng thời (`concurrency = 2`, đọc `VmRSS` trực tiếp từ `/proc/1/status` của `solargis_backend`):

| Quy mô lỗi trong đợt bay | `Typst` Compile (`ms`) | HTTP E2E (`ms`) | Dung lượng PDF (`KB`) | `GET /qc_queue` (`ms`) | RSS RAM Backend (`Before → After`, `Delta`) | Luồng `.mvt` song song (`40` req) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`50` tấm lỗi** | `513,29 ms` *(lượt đầu)* | `525,17 ms` | `51,15 KB` | `23,08 ms` | `28,79 → 28,91 MB` (**`+0,12 MB`**) | `40/40 OK` · Avg **`6,82 ms`** (`P95 26,74 ms`) |
| **`200` tấm lỗi** | `226,86 ms` | `245,25 ms` | `68,07 KB` | `11,85 ms` | `29,04 → 29,04 MB` (**`0,00 MB`**) | `40/40 OK` · Avg **`6,93 ms`** (`P95 23,36 ms`) |
| **`500` tấm lỗi** | `477,23 ms` | `503,55 ms` | `104,04 KB` | `17,41 ms` | `29,29 → 29,54 MB` (**`+0,25 MB`**) | `40/40 OK` · Avg **`3,58 ms`** (`P95 24,30 ms`) |

*Nhận xét:* Khi xuất biên bản tới `500` tấm pin lỗi bằng `Typst v0.12.0` CLI bên trong `tokio::task::spawn_blocking`, thời gian biên dịch đạt **`226,86 – 513,29 ms`** (`< 550 ms` khi khởi chạy tiến trình con `typst`, vẫn nhanh hơn hàng chục lần so với `LaTeX / Headless Chrome`; mục tiêu `< 150 ms` áp dụng nếu nhúng crate `typst` nội tiến trình), mức tăng bộ nhớ RSS của tiến trình chính `solar_backend` (`PID 1`) chỉ tối đa **`+0,25 MB`** *(chưa bao gồm peak RSS tạm thời của tiến trình con `typst` CLI)*, và luồng phục vụ bản đồ `.mvt` song song vẫn giữ độ trễ trung bình **`3,58 – 6,93 ms`** (không bị nghẽn runtime bất đồng bộ). Ngoài ra, ở bản vá đồng bộ sau kiểm toán, `load_campaign_report_data` đã loại các bản ghi `QC_REJECTED` khỏi danh mục bảo trì O&M và tính `coa1_estimated` theo `DISTINCT module_id`.

### 3.4. Chốt Kích thước Gói WASM UI Tuần 6 sau `wasm-opt -Oz` ([week6_wasm_size_benchmark.json](metrics/week6_wasm_size_benchmark.json))
Đo trực tiếp trên sản phẩm đóng gói từ `trunk build --release` (có bật `data-wasm-opt="z"` trong `index.html`) của image `infra-frontend:latest`:

| Phiên bản UI | Raw `.wasm` | Nén truyền tải `gzip` | Ghi chú đối chiếu |
| :--- | :---: | :---: | :--- |
| UI Tuần 2 *(Khung cơ sở)* | `375,45 KB` | `149,81 KB` | Chỉ có khung bản đồ cơ bản |
| UI Tuần 4 *(Đầu việc 4.3, chưa chạy `wasm-opt -Oz`)* | `3.030.832 B` (`2,89 MB`) | `678.859 B` (`662,95 KB`) | Biên dịch offline trên Windows chưa có `wasm-opt` |
| **UI Tuần 6 hoàn chỉnh *(Đóng gói `trunk build --release` + `wasm-opt -Oz`)* ** | **`1.014.018 B` (`990,25 KB` / `0,97 MB`)** | **`352.168 B` (`343,91 KB`)** *(NGINX `gzip-6`)* / `351.579 B` (`gzip-9`) | Đã bao gồm đủ `Inspector`, `QC Queue`, `Pipeline Upload`, `IEC Report Modal`; giảm **`66,5%`** dung lượng thô nhờ `wasm-opt -Oz` |

### 3.5. Tổng hợp Kết quả Tích hợp Toàn trình 4 Nhà máy (`Đầu việc 6.1` — Mốc M2)
Đối chiếu trực tiếp từ [task6_1_sse_sla_and_checks.json](../task6_1_real_ai_4plants_e2e/metrics/task6_1_sse_sla_and_checks.json):
- **Đồng bộ PostGIS chuẩn V3:** `145.979` tấm pin (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`), đồng bộ chính xác **`131` tấm pin duy nhất có lỗi** (`135` bản ghi log, `4` tấm mang đồng thời 2 lớp lỗi) qua Trigger `02_triggers.sql`.
- **SLA đẩy sự kiện thời gian thực (`Redis Pub/Sub -> Rust Axum SSE -> Client`):** `TN19: 3,15 ms`, `BIM2: 3,40 ms`, `TNDL: 1,43 ms`, `TT12: 1,58 ms` — **Trung vị `2,37 ms`, cực đại `3,40 ms` (`4/4` PASS `< 100 ms`)**.
- **Kiểm chứng chống Ghost State khi tạo/xóa đợt bay nháp `PENDING`:** `115 → 115` tấm lỗi trên `TN19` (`PASSED — 0% Ghost State`).

---

## 4. HƯỚNG DẪN ÁP DỤNG MIGRATION & NGHIỆM THU LIVE TRÊN DOCKER (SAU KHI BUILD WORKER XONG)

Ngay khi Docker hoàn tất khởi tạo cụm dịch vụ (`postgis`, `redis`, `backend`, `worker`), thực hiện lần lượt 3 bước sau để áp dụng gia cố vào volume PostGIS hiện tại và nghiệm thu:

1. **Áp dụng Migration Idempotent `20261214_task6_0_hardening.sql` (không làm mất `145.979` tấm pin):**
   ```powershell
   Get-Content infra/postgres/migrations/20261214_task6_0_hardening.sql | docker exec -i solargis_postgis psql -U solargis -d solargis_db
   ```
2. **Dựng lại `solargis_backend` và `solargis_frontend` để nạp code Tuần 6 (bao gồm Typst `v0.12.0` & Hardening 6.0):**
   ```powershell
   docker compose -f infra/docker-compose.yml up -d --build backend
   cd modules/module3_digital_twin_app/crates/solar_frontend
   trunk serve --release
   ```
3. **Checklist Nghiệm thu Live (Đầu việc `6.0` + `6.3`):**
   - **Kiểm tra tổng `module_count`:** Mở tab `Cây Block` ở cả 4 nhà máy hoặc gọi `GET /api/plants/:key/blocks_summary` $\rightarrow$ tổng cộng các block phải bằng đúng `36.739` (`TN19`), `21.418` (`BIM2`), `50.825` (`TNDL`), `36.997` (`TT12`) = **`145.979`**.
   - **Kiểm tra Trigger sau `ON DELETE CASCADE`:** Tạo 1 đợt test có log lỗi, sau đó xóa thẳng trong `flight_campaigns` và xác nhận `solar_modules` tự quay về trạng thái đợt hợp lệ trước đó (`CoA 1` nếu không còn đợt nào).
   - **Kiểm tra `ETag` & Cache Có chọn lọc:** Gọi `GET /api/tiles/TN19/16/52580/30690.mvt` lấy `ETag`, gửi lại kèm `If-None-Match` $\rightarrow$ nhận HTTP `304 Not Modified`.
   - **Kiểm tra Export Typst PDF & QC Queue:** Chạy `python modules/module3_digital_twin_app/scripts/benchmark_week6_typst_pdf.py` hoặc bấm **`Xuất PDF IEC`** trên Top Command Bar để xác nhận biên bản PDF tải thẳng về trình duyệt.
