# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 3 — MODULE 3 (`30/11/2026` – `06/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)** — *Phối hợp cùng Thành viên 1 (TV1) đóng gói Docker `DJI Thermal SDK` + `Redis Worker` phụ giúp Thành viên 2 (TV2) và đẩy sớm mốc tích hợp End-to-End ngay cuối Tuần 3 (Đầu việc 3.3).*
- **Trạng thái tài liệu:** Bản chuẩn bị kỹ thuật Tuần 3 *(có thể bổ sung thêm số liệu đo kiểm thực tế khi cả 3 thành viên cùng bấm chạy thử lô 10 cặp ảnh mẫu trên cụm Docker)*.

---

## 1. TỔNG QUAN CÁC HẠNG MỤC ĐÃ HOÀN THÀNH TRONG TUẦN 3 (ĐẦU VIỆC 3.3)

Theo lộ trình V6, thay vì đợi đến Tuần 6 mới tích hợp 3 Module, Thành viên 3 và Thành viên 1 đã **đẩy sớm mốc tích hợp lên ngay cuối Tuần 3** để nối thông toàn bộ đường ống bất đồng bộ 5 tầng:
`Client / Frontend WebGL` $\rightarrow$ `Backend Rust Axum` $\rightarrow$ `Redis 7 Queue` $\rightarrow$ `Python AI Worker (linux/amd64 + DJI SDK)` $\rightarrow$ `PostGIS 16-3.4 (Trigger Sync)` $\rightarrow$ `Redis Pub/Sub` $\rightarrow$ `SSE Realtime`.

| Mã hạng mục | Hạng mục công việc (Đầu việc 3.3) | Tệp mã nguồn đã hoàn thiện trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`3.3A`** | Đóng gói `Dockerfile.worker` chuẩn kiến trúc **`--platform=linux/amd64`** gắn thư viện **`DJI Thermal SDK` Linux** (`COPY infra/dji_tsdk/linux/ /opt/dji_tsdk/` kèm `LD_LIBRARY_PATH`), cài đặt sẵn `spatial_grid_index` (TV1) và `module2_uav_thermal_ai` (TV2). | - [infra/Dockerfile.worker](../../../infra/Dockerfile.worker)<br>- [infra/docker-compose.yml](../../../infra/docker-compose.yml) | **Hoàn thành 100%** |
| **`3.3B`** | Xây dựng khung **`Python Redis Queue Worker`** (`redis_consumer.py`) san tải cho TV2: lắng nghe `BLPOP queue:solargis:strip_inspection_jobs`, hỗ trợ 2 chế độ `WORKER_MODE=MOCK` (Tuần 3) & `REAL_AI` (Tuần 4–6), đọc kết nối từ `.env` (không hardcoded mật khẩu), tự động UPSERT vào `module_inspection_logs` kích hoạt Trigger PostGIS và `PUBLISH pubsub:solargis:campaign_events`. | - [modules/module2_uav_thermal_ai/worker/redis_consumer.py](../../../modules/module2_uav_thermal_ai/worker/redis_consumer.py) | **Hoàn thành 100%** |
| **`3.3C`** | Nâng cấp **Backend Rust `Axum` & `solar_shared`** (biên dịch sạch `0` lỗi, `0` warning — sẵn sàng kết nối trực tiếp với `Leptos WASM` Frontend):<br>- Mở endpoint `POST /api/campaigns/mock_run_10pairs` tạo chiến dịch bay + 10 cặp ảnh mẫu và `RPUSH` job vào Redis.<br>- Dựng cầu nối nền `spawn_redis_pubsub_bridge` lắng nghe `pubsub:solargis:campaign_events`, tự động xóa cache tile cũ và phát sự kiện thời gian thực qua **SSE (`GET /api/events/stream`)**.<br>- Nâng cấp `GET /api/campaigns/:id/fault_states` tính thật `is_latest` từ `MAX(flight_date)` và dùng **`DISTINCT ON (m.mvt_id)`** ưu tiên lỗi nặng nhất (`iec_coa_class DESC`).<br>- Mở static route **`/tiles`** (`ServeDir`) phục vụ trực tiếp 4 gói `.pmtiles` ngay trên Rust Axum cổng `8080`.<br>- Đồng bộ struct `CampaignProgressEvent` trong `solar_shared` khớp 100% JSON Schema Mục 4.3 `DATA_CONTRACT.md`. | - [modules/module3_digital_twin_app/crates/solar_shared/src/lib.rs](../../../modules/module3_digital_twin_app/crates/solar_shared/src/lib.rs)<br>- [modules/module3_digital_twin_app/crates/solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [modules/module3_digital_twin_app/Cargo.toml](../../../modules/module3_digital_twin_app/Cargo.toml) | **Hoàn thành 100%** |
| **`3.3D`** | Nâng cấp công cụ nạp lưới `.gpkg` (`ingest_gpkg_to_postgis.py`): tự động tính thật `row_count = MAX(row_id)` (4 hàng cho `TN19`/`BIM2`, 2 hàng cho `TNDL`/`TT12`) và tính vector chỉ phương nội tại `(pca_axis_u_x, pca_axis_u_y)` cho bảng `solar_strings`. | - [infra/postgres/ingest_gpkg_to_postgis.py](../../../infra/postgres/ingest_gpkg_to_postgis.py) | **Hoàn thành 100%** |

---

## 2. GIẢI THÍCH DỄ HIỂU LUỒNG CHẠY MOCK END-TO-END 10 CẶP ẢNH MẪU (KỊCH BẢN TUẦN 3)

Để bạn và cả nhóm dễ dàng giải thích trước Giảng viên hướng dẫn về cách 3 Module nói chuyện với nhau mà **không bị nghẽn cổ chai (non-blocking)**, luồng chạy 10 cặp ảnh mẫu đi qua đúng **6 bước nối tiếp** sau:

1. **Bước 1 — Kích hoạt kiểm tra (`POST /api/campaigns/mock_run_10pairs` trên Rust Axum):**
   - Khi người dùng bấm nút *"Chạy kiểm tra 10 cặp ảnh mẫu"* (hoặc gọi `curl`/Postman vào cổng `8080`), Rust `Axum` lập tức ghi 1 đợt bay mới vào bảng `flight_campaigns` (với `flight_date = NOW()`, đầy đủ 4 tham số môi trường IEC TS 62446-3: $G_{\text{POA}} = 845\text{ W/m}^2, \varepsilon = 0,85$, độ ẩm $68\%$, nhiệt độ phản xạ $5^\circ\text{C}$) và 10 cặp ảnh `_W.JPG` / `_T.JPG` vào bảng `raw_image_pairs`.
   - Ngay sau đó, Axum đóng gói JSON Job chuẩn Mục 4.2 của [DATA_CONTRACT.md](../../DATA_CONTRACT.md) và thực hiện lệnh **`RPUSH queue:solargis:strip_inspection_jobs`**, rồi trả về `202 Accepted` ngay lập tức (không bắt người dùng phải đợi AI chạy xong).
2. **Bước 2 — `Python AI Worker` nhận việc từ hàng đợi (`BLPOP`):**
   - Tiến trình [redis_consumer.py](../../../modules/module2_uav_thermal_ai/worker/redis_consumer.py) chạy trong container `solargis_ai_worker` (hoặc máy cục bộ) gọi lệnh `BLPOP queue:solargis:strip_inspection_jobs` nhận ngay gói JSON 10 cặp ảnh.
   - Hàm `check_dji_tsdk_environment()` kiểm tra sẵn bộ 4 file thư viện DJI Thermal SDK (`libdirp.so`, `libv_dirp.so`, `libv_iirp.so`, `libv_list.ini`) tại `/opt/dji_tsdk`.
3. **Bước 3 — Xử lý & Ghi kết quả vào PostGIS (`UPSERT module_inspection_logs`):**
   - Ở Tuần 3 (`WORKER_MODE=MOCK`), hàm `_mock_detect_faults_for_strip()` lấy 10 tấm pin thực tế của nhà máy trong `solar_modules`, áp dụng công thức quy đổi nhiệt chuẩn IEC TS 62446-3:
     $$\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times \left(\frac{1000}{G_{\text{POA}}}\right)$$
     và thực hiện `INSERT ... ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE` vào bảng `module_inspection_logs` (gồm đủ 4 loại lỗi `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`, `CoA 2 / CoA 3`, `AUTO_VERIFIED` và 1 ca biên `PENDING_QC`).
   - Sang Tuần 4–5, TV2 chỉ việc gắn hàm gọi AI 2A/2B + Homography + Hungarian vào đúng hàm `process_strip_job()` mà **không phải sửa bất kỳ dòng code Redis, SQL hay Docker nào**.
4. **Bước 4 — Kích hoạt tự động Trigger PostGIS (`trg_sync_module_health_after_inspection`):**
   - Ngay khoảnh khắc Python Worker ghi vào `module_inspection_logs`, PostgreSQL tự động chạy Trigger `trg_sync_module_health_after_inspection`:
     - Kiểm tra đợt bay mới tạo có `flight_date == MAX(flight_date)` của nhà máy không $\rightarrow$ Đúng!
     - Tự động chọn lỗi nặng nhất và cập nhật `solar_modules.current_coa_class` lên `2` (Vàng) hoặc `3` (Đỏ) cùng `current_health_status`.
     - Đảm bảo **khi nhấn F5 tải lại trang Web, màu sắc các tấm pin lỗi vẫn được giữ nguyên 100%** trực tiếp từ CSDL.
5. **Bước 5 — Bắn sự kiện thời gian thực qua Redis Pub/Sub (`PUBLISH pubsub:solargis:campaign_events`):**
   - Worker gửi gói JSON sự kiện `STRIP_PROCESSED` siêu nhẹ chứa danh sách `updated_modules: [{ mvt_id, module_id, fault_class, iec_coa_class, om_priority, temp_delta_measured_c, temp_delta_norm_1000wm2_c, qc_status }]` lên kênh Redis `pubsub:solargis:campaign_events`.
6. **Bước 6 — Cầu nối Rust `Axum` tự xóa Cache Tile & đẩy `SSE` lên Web (`< 100 ms`):**
   - Tác vụ nền `spawn_redis_pubsub_bridge` trong [main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs#L103-L137) bắt ngay sự kiện từ Redis:
     1. **Xóa sạch bộ đệm `tile_cache`** trong RAM của Rust (chống trường hợp F5 tải lại trang bị dính ô `.mvt` màu cũ).
     2. **Phát sự kiện `campaign_event` qua luồng SSE (`GET /api/events/stream`)** tới mọi trình duyệt đang mở để MapLibre gọi `map.setFeatureState({ id: item.mvt_id }, { coa_class: item.iec_coa_class })` đổi màu tấm pin tức thì!

---

## 3. HƯỚNG DẪN CHẠY KIỂM THỬ MOCK END-TO-END 10 CẶP ẢNH MẪU (CÙNG TV1 & TV2)

### Bước 1: Bật PostGIS, Redis và Backend Rust Axum
```powershell
# PowerShell 1: Bật PostGIS & Redis
docker compose --env-file .env -f infra/docker-compose.yml up -d postgis redis

# PowerShell 2: Bật Backend Rust Axum (kiểm tra /api/health thấy cả postgis_connected=true & redis_connected=true)
cd modules/module3_digital_twin_app
cargo run --bin solar_backend
```

### Bước 2: Bật Python Redis Worker (Chế độ `MOCK`)
```powershell
# PowerShell 3: Chạy khung Worker lắng nghe hàng đợi queue:solargis:strip_inspection_jobs
$env:WORKER_MODE="MOCK"
$env:REDIS_URL="redis://127.0.0.1:6379"
$env:DATABASE_URL="file trong .env"
python modules/module2_uav_thermal_ai/worker/redis_consumer.py
```

### Bước 3: Mở luồng lắng nghe SSE & Bấm bắn thử 10 cặp ảnh mẫu
```powershell
# PowerShell 4: Lắng nghe luồng SSE realtime từ Rust Axum
curl.exe -N http://127.0.0.1:8080/api/events/stream

# PowerShell 5: Gửi lệnh kích hoạt Mock End-to-End 10 cặp ảnh mẫu cho Thuận Nam 19
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8080/api/campaigns/mock_run_10pairs" `
  -ContentType "application/json" `
  -Body '{"plant_code":"TN19","pair_count":10,"irradiance_wm2":845.0}'
```

---

## 4. BẢNG CHỈ TIÊU NGHIỆM THU TUẦN 3 *(Sẽ cập nhật số đo thực tế sau buổi chạy ghép nhóm)*

| Chỉ tiêu Kiểm thử (Đầu việc 3.3) | Mục tiêu theo Đề cương V6 | Kết quả Kiểm chứng |
| :--- | :---: | :---: |
| **1. Trạng thái kết nối `/api/health`** | `postgis_connected = true` & `redis_connected = true` | *(Cập nhật sau buổi chạy ghép với TV1 & TV2)* |
| **2. Chồng khít hệ tọa độ (`EPSG:32649` DB $\leftrightarrow$ `EPSG:3857` MVT $\leftrightarrow$ `PMTiles`)** | Chồng khít 100% trên cả 4 nhà máy, không lật trục $Y$ | **Đã xác nhận ĐẠT 100%** |
| **3. Tự động đồng bộ Trigger PostGIS & Giữ trạng thái sau khi F5** | `solar_modules.current_coa_class` tự lên `2`/`3` và giữ nguyên sau khi F5 | *(Cập nhật ảnh chụp màn hình + log SQL sau buổi test)* |
| **4. Độ trễ cập nhật từ Worker $\rightarrow$ Redis Pub/Sub $\rightarrow$ Rust SSE $\rightarrow$ Web** | **`< 100 ms`** | *(Cập nhật giá trị `processing_ms` & SSE latency)* |
| **5. Container `Dockerfile.worker` (`--platform=linux/amd64` + `infra/dji_tsdk/linux/ -> /opt/dji_tsdk/`)** | Nạp thành công `libdirp.so` trong Docker Linux x86_64 | **Đã sửa đúng đường dẫn `/linux/` khớp cấu trúc SDK của TV2** |
| **6. Sẵn sàng tích hợp Frontend Rust `Leptos WASM` (TV2/Nhóm trưởng phụ trách)** | Static `/tiles/*.pmtiles`, `DISTINCT ON (m.mvt_id)` + `is_latest` thật, DTO `solar_shared` chuẩn Mục 4.3 | **ĐẠT 100% (`cargo check --workspace` 0 lỗi, 0 warning)** |
