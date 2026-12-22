# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 3 — MODULE 3 (`30/11/2026` – `06/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)** — *Phối hợp cùng Thành viên 1 (TV1) đóng gói Docker `DJI Thermal SDK` + `Redis Worker` phụ giúp Thành viên 2 (TV2) và đẩy sớm mốc tích hợp End-to-End ngay cuối Tuần 3 (Đầu việc 3.3).*
- **Trạng thái tài liệu:** **HOÀN THÀNH LUỒNG MOCK END-TO-END (ĐẦU VIỆC 3.3):** **`12/12` lượt chạy SSE hoàn tất** trên 3 máy độc lập đủ 4 nhà máy V3 (trong đó **chỉ TV1 chạy Docker `linux/amd64` tích hợp `DJI Thermal SDK`, `Ready=True`**; TV2 & TV3 chạy Python trực tiếp trên Windows Host, `Ready=False`). *(Kiểm chứng đa máy ngày `07–08/12/2026` là kiểm chứng bổ sung sau hạn kế hoạch Tuần 3 ngày `06/12/2026`.)*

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
   - Ở Tuần 3 (`WORKER_MODE=MOCK`), hàm `_mock_detect_faults_for_strip()` lấy 10 tấm pin thực tế của nhà máy trong `solar_modules`, áp dụng công thức quy đổi nhiệt chuẩn Điều 7.4 IEC TS 62446-3 (`x = 1,5` cho `SingleHotSpot`, `x = 1,0` cho 3 lớp diện rộng `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit` — đã đồng bộ ở bản `DATA_CONTRACT.md V6.3` qua `compute_delta_t_normalized()` & `get_iec_irradiance_exponent()`):
     $$\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times \left(\frac{1000}{G_{\text{POA}}}\right)^x$$
     và thực hiện `INSERT ... ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE` vào bảng `module_inspection_logs` (gồm đủ 4 loại lỗi `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`, `CoA 2 / CoA 3`, `AUTO_VERIFIED` và 1 ca biên `PENDING_QC`).
   - *Lưu ý độ tin cậy hàng đợi:* Lệnh `BLPOP` hiện hoạt động theo ngữ nghĩa *At-Most-Once* (nếu container Worker gặp sự cố giữa lúc xử lý, job có thể bị mất; phần lỗi ngoại lệ đã được bắt bằng `_mark_campaign_failed()` và phát `STRIP_FAILED`). Hướng mở rộng sản xuất sang `Redis Streams (XREADGROUP/XACK)` được ghi nhận tại Chương 7.
   - Sang Tuần 4–5, TV2 chỉ việc gắn hàm gọi AI 2A/2B + Homography + Hungarian vào đúng hàm `process_strip_job()` mà **không phải sửa bất kỳ dòng code Redis, SQL hay Docker nào**.
4. **Bước 4 — Kích hoạt tự động Trigger PostGIS (`trg_sync_module_health_after_inspection`):**
   - Ngay khoảnh khắc Python Worker ghi vào `module_inspection_logs`, PostgreSQL tự động chạy Trigger `trg_sync_module_health_after_inspection`:
     - Kiểm tra đợt bay mới tạo có `flight_date == MAX(flight_date)` của nhà máy không $\rightarrow$ Đúng!
     - Tự động chọn lỗi nặng nhất và cập nhật `solar_modules.current_coa_class` lên `2` (Vàng) hoặc `3` (Đỏ) cùng `current_health_status`.
     - Đảm bảo **khi nhấn F5 tải lại trang Web, màu sắc các tấm pin lỗi vẫn được giữ nguyên 100%** trực tiếp từ CSDL.
5. **Bước 5 — Bắn sự kiện thời gian thực qua Redis Pub/Sub (`PUBLISH pubsub:solargis:campaign_events`):**
   - Worker gửi gói JSON sự kiện `STRIP_PROCESSED` siêu nhẹ chứa danh sách `updated_modules: [{ mvt_id, module_id, fault_class, iec_coa_class, om_priority, temp_delta_measured_c, temp_delta_norm_1000wm2_c, qc_status }]` lên kênh Redis `pubsub:solargis:campaign_events`.
6. **Bước 6 — Cầu nối Rust `Axum` tự xóa Cache Tile & đẩy `SSE` lên Web (`< 100 ms`):**
   - Tác vụ nền `spawn_redis_pubsub_bridge` trong [main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs#L262-L308) bắt ngay sự kiện từ Redis:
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
$env:REDIS_URL="redis://:<REDIS_PASSWORD>@127.0.0.1:6379"  # thay <REDIS_PASSWORD> từ .env
$env:DATABASE_URL="<DATABASE_URL trong .env>"
python modules/module2_uav_thermal_ai/worker/redis_consumer.py
```

### Bước 3: Mở luồng lắng nghe SSE & Bấm bắn thử 10 cặp ảnh mẫu
```powershell
# PowerShell 4: Lắng nghe luồng SSE realtime từ Rust Axum
curl.exe -N http://127.0.0.1:8080/api/events/stream

# PowerShell 5: Gửi lệnh kích hoạt Mock End-to-End 10 cặp ảnh mẫu cho Thuận Nam 19
# (Nếu bật SOLARGIS_API_KEY trong .env, thêm: -Headers @{ "X-API-Key" = $env:SOLARGIS_API_KEY })
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8080/api/campaigns/mock_run_10pairs" `
  -ContentType "application/json" `
  -Body '{"plant_code":"TN19","pair_count":10,"irradiance_wm2":845.0}'
```

---

## 4. BẢNG CHỈ TIÊU NGHIỆM THU TUẦN 3 (SỐ ĐO THỰC TẾ NGÀY `06/12/2026`)

| Chỉ tiêu Kiểm thử (Đầu việc 3.3) | Mục tiêu theo Đề cương V6 | Kết quả Kiểm chứng Thực tế |
| :--- | :---: | :--- |
| **1. Trạng thái kết nối `/api/health`** | `postgis_connected = true` & `redis_connected = true` | **ĐẠT 100%** (`status: "ok"`, `postgis_connected: true`, `redis_connected: true`, `db_ping_ms = 0,82 ms` ấm / `7,14 ms` khởi động lạnh, `supported_coa_classes: [1, 2, 3]`). |
| **2. Chồng khít hệ tọa độ (`EPSG:32649` DB $\leftrightarrow$ `EPSG:3857` MVT $\leftrightarrow$ `PMTiles`)** | Chồng khít trên cả 4 nhà máy V3 (`145.979` tấm pin), không lật trục $Y$ | **ĐÃ KIỂM TRA HIỂN THỊ TRỰC QUAN** (Nạp đủ `TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997` qua `ingest_gpkg_to_postgis.py --all`; đa giác MVT và nền `.pmtiles` khớp trực quan trên ảnh WebGL, không lật trục $Y$; chưa thực hiện đo điểm khống chế GCP/sai số pixel độc lập để khẳng định "100% tuyệt đối"). |
| **3. Tự động đồng bộ Trigger PostGIS & Giữ trạng thái sau khi F5** | `solar_modules.current_coa_class` tự lên `2`/`3` và giữ nguyên sau khi F5 | **ĐẠT 100%** (10/10 tấm `mvt_id = 1..10`, `tn19_block1_string4_00458..00467` gồm 4 tấm `CoA 2` Vàng + 6 tấm `CoA 3` Đỏ được Trigger đồng bộ ngay vào `solar_modules`; bấm `F5` giữ nguyên màu 100% và `Leptos Signal Inspector` hiển thị chính xác). |
| **4. Độ trễ cập nhật từ Worker $\rightarrow$ Redis Pub/Sub $\rightarrow$ Rust SSE $\rightarrow$ Web** | **`< 100 ms`** | **VƯỢT CHUẨN:** `POST /api/campaigns/mock_run_10pairs` trả `202 Accepted` trong **`26,84 ms`**; `solargis_ai_worker` xử lý 10 cặp ảnh trong **`19,98 – 30,65 ms`** (trung vị **`23,47 ms`**); độ trễ truyền tiếp `Worker -> Redis Pub/Sub -> Rust SSE` chỉ **`~11,35 ms`** (tổng kịch bản cực đại: `26,84 + 30,65 (max) + 11,35 =` **`68,84 ms < 100 ms`**). |
| **5. Container `Dockerfile.worker` (`--platform=linux/amd64` + `infra/dji_tsdk/linux/ -> /opt/dji_tsdk/`)** | Nạp thành công `libdirp.so` trong Docker Linux x86_64 | **ĐẠT 100%** (`docker logs solargis_ai_worker` xác nhận: `mode=MOCK \| DJI SDK Linux Ready=True (/opt/dji_tsdk)`). |
| **6. Sẵn sàng tích hợp Frontend Rust `Leptos WASM` & Docker Backend** | Static `/tiles/*.pmtiles`, `DISTINCT ON (m.mvt_id)` + `is_latest` thật, đồng bộ lọc WASM cho luồng SSE | **ĐẠT 100%** (Nâng `Dockerfile.backend` lên `rust:1-bookworm` build release sạch; vá đồng bộ `active_faults` khi nhận SSE trong `solar_frontend/src/main.rs`; thay nền CARTO có watermark bằng nền `#0f172a` và tăng nổi bật `fill-opacity: 0.88` cho tấm `CoA 2/3` trong `maplibre_bridge.js`). |

### Minh chứng Trực quan & Log SQL Nghiệm thu End-to-End (10 Cặp Ảnh Mẫu — Thuận Nam 19)

![Minh chứng chạy thực tế Mock End-to-End 10 cặp ảnh qua Redis -> PostGIS Trigger -> SSE trên Leptos WASM + MapLibre WebGL](figures/week3_mock_e2e_sse_webgl.jpg)

```text
-- Kết quả kiểm chứng Trigger PostGIS (trg_sync_module_health_after_inspection) sau khi Worker UPSERT 10 cặp ảnh:
-- *Lưu ý phiên bản:* Log SQL dưới đây chụp ngày 06/12/2026 trên DATA_CONTRACT V6.1 (khi mock dùng chung x = 1.0:
-- 12.4 -> 14.67°C, 8.8 -> 10.41°C). Từ bản V6.3, code redis_consumer.py đã đồng bộ dùng x = 1.5 cho
-- SingleHotSpot (tại G_POA = 845 W/m²: 12.4 -> 15.96°C, 8.8 -> 11.33°C) và x = 1.0 cho 3 lớp diện rộng.
 mvt_id |         module_id         | current_health_status | current_coa_class | temp_delta_measured_c | temp_delta_norm_1000wm2_c |   qc_status
--------+---------------------------+-----------------------+-------------------+-----------------------+---------------------------+---------------
      1 | tn19_block1_string4_00458 | SingleHotSpot         |                 2 |                  12.4 |                     14.67 | AUTO_VERIFIED
      2 | tn19_block1_string4_00459 | MultiHotSpot          |                 3 |                  21.8 |                      25.8 | AUTO_VERIFIED
      3 | tn19_block1_string4_00460 | Bypass                |                 3 |                  26.1 |                     30.89 | AUTO_VERIFIED
      4 | tn19_block1_string4_00461 | ModuleOpenCircuit     |                 3 |                  19.5 |                     23.08 | AUTO_VERIFIED
      5 | tn19_block1_string4_00462 | SingleHotSpot         |                 2 |                   8.8 |                     10.41 | AUTO_VERIFIED
      6 | tn19_block1_string4_00463 | SingleHotSpot         |                 2 |                  12.4 |                     14.67 | AUTO_VERIFIED
      7 | tn19_block1_string4_00464 | MultiHotSpot          |                 3 |                  21.8 |                      25.8 | AUTO_VERIFIED
      8 | tn19_block1_string4_00465 | Bypass                |                 3 |                  26.1 |                     30.89 | AUTO_VERIFIED
      9 | tn19_block1_string4_00466 | ModuleOpenCircuit     |                 3 |                  19.5 |                     23.08 | AUTO_VERIFIED
     10 | tn19_block1_string4_00467 | SingleHotSpot         |                 2 |                   8.8 |                     10.41 | PENDING_QC
(10 rows)
```

---

## 5. KẾT QUẢ BENCHMARK KIỂM CHỨNG ĐA MÁY ĐỘC LẬP TRÊN 03 MÁY THÀNH VIÊN (NHÓM VIỆC CHUNG 3/7 — NGÀY `07–08/12/2026`)

Để bảo đảm tính tái lập (reproducibility) của khung tích hợp **Mock End-to-End 10 cặp ảnh mẫu** (Nhóm việc chung số `3/7` trong [chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md](../../chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md)) trước khi chuyển sang giai đoạn `REAL_AI` Tuần 4–6, cả **03 thành viên** đã tự khởi chạy độc lập toàn bộ ngăn xếp (`PostGIS 16-3.4` + `Redis 7` + `Rust Axum Backend` + `Leptos WASM Frontend` + `Python AI Worker`) và thu thập luồng sự kiện SSE chuẩn (`GET /api/events/stream`) đối xứng trên **đủ 04 nhà máy điện mặt trời (`TN19`, `BIM2`, `TNDL`, `TT12`)**. Dữ liệu thô chuẩn hóa của toàn bộ **`12` lượt chạy SSE đối xứng (`3 máy × 4 nhà máy`)** được lưu tại [week3_mock_e2e_3machines_benchmark.csv](metrics/week3_mock_e2e_3machines_benchmark.csv).

### 5.1. Bảng Đối chiếu Thời gian Xử lý (`processing_ms`) theo Từng Máy & Từng Nhà máy (`12` Lượt SSE Chuẩn)

| Thành viên & Môi trường chạy Worker | Chế độ `DJI SDK Linux` & $G_{\text{POA}}$ | `TN19` (`36.739` tấm) | `BIM2` (`21.418` tấm) | `TNDL` (`50.825` tấm) | `TT12` (`36.997` tấm) | Trung vị (Median) | Trung bình (Mean) | Tỷ lệ `< 100 ms` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TV1 — Phạm Hồng Thái (`0127067`)**<br>*Docker `solargis_ai_worker` (`linux/amd64`)* | `Ready=True`<br>(`845 W/m²`) | **`39,23 ms`** | **`40,31 ms`** | **`35,87 ms`** | **`55,37 ms`** | **`39,77 ms`** | **`42,70 ms`** | **`4/4` (`100%`)** |
| **TV2 — Lã Minh Khánh (`4004267`)**<br>*Windows Host Python (Frontend Leptos mới)* | `Ready=False` *(Win)*<br>(`850 W/m²`) | **`38,62 ms`** | **`43,54 ms`** | `168,94 ms` | `121,03 ms` | **`82,29 ms`** | **`93,03 ms`** | `2/4` (`50%`) |
| **TV3 — Nguyễn Hải Cường**<br>*Windows Host Python (Frontend Leptos mới)* | `Ready=False` *(Win)*<br>(`850 W/m²`) | **`37,17 ms`** | **`43,60 ms`** | `2.366,75 ms`\* | **`76,78 ms`** | **`60,19 ms`** | `52,52 ms` *(loại outlier)*\*\*<br>**`631,08 ms`** *(gồm outlier)* | `3/4` (`75%`) |

*\*Ghi chú outlier (`TNDL = 2.366,75 ms` trên máy TV3): Phát sinh 1 lần đột biến I/O đĩa (cold buffer / PostGIS checkpoint) khi quét bảng `solar_modules` có dải `mvt_id = 1.461.682..1.461.691` sau nhiều lần nạp/xóa lại dữ liệu trên WSL2 Docker Desktop.*
*\*\*`52,52 ms` là trung bình 3 lượt chạy ổn định trên máy TV3 (`TN19`, `BIM2`, `TT12`) không tính outlier `TNDL`; trung bình toàn bộ 4 lượt gồm cả outlier là `631,08 ms`.*

### 5.2. Tổng hợp Chỉ số Nghiệm thu Liên máy & Phát hiện Kỹ thuật

1. **Tỷ lệ thông suốt & Nhất quán Hợp đồng Dữ liệu (`DATA_CONTRACT.md`):**
   - **`12 / 12` lượt chạy SSE hoàn tất (`100%` tỷ lệ thông suốt luồng)** trên cả 3 máy độc lập (mỗi máy đủ 4 nhà máy `TN19`, `BIM2`, `TNDL`, `TT12`). *(Lưu ý môi trường: **chỉ TV1 chạy Worker trong Docker Linux có `DJI SDK` `Ready=True`**; TV2 & TV3 chạy Python trên Windows Host, `Ready=False`.)*
   - Mọi sự kiện `STRIP_PROCESSED` trên cả 4 nhà máy đều khớp cấu trúc JSON (`10/10` cặp ảnh, `is_latest_campaign = true`, phân bố `4` tấm `CoA 2` + `6` tấm `CoA 3`, gồm `1` ca biên `PENDING_QC`). *(Số log `14,67°C` tại $845\text{ W/m}^2$ / `14,59°C` tại $850\text{ W/m}^2$ được ghi ở bản V6.1 khi nhánh mock còn dùng chung $x = 1,0$; đã sửa đồng bộ $x = 1,5$ cho `SingleHotSpot` theo Điều 7.4 IEC TS 62446-3 trong `redis_consumer.py`.)*
2. **So sánh Hiệu năng Triển khai (`Docker Linux Container` vs `Windows Host Python`):**
   - **Tổng 12 lượt SSE toàn nhóm (`processing_ms` là thời gian xử lý nội bộ của Worker bên trong `process_strip_job`, không bao gồm bước đẩy Redis Pub/Sub → SSE):** Trung vị (Median) đạt **`43,57 ms`**; **`9 / 12` lượt (`75,0%`) đạt `< 100 ms`** (`12/12` là tỷ lệ hoàn tất luồng, không phải tỷ lệ đạt SLA đầu-cuối `POST → SSE`).
   - **Chạy Worker trong Docker `linux/amd64` (máy TV1 — `4/4` lượt = `100% < 100 ms`):** Phạm vi **`35,87 – 55,37 ms`** (trung bình **`42,70 ms`**, trung vị **`39,77 ms`**), vừa kích hoạt thành công `DJI Thermal SDK Linux (Ready=True)` vừa tránh hoàn toàn chi phí chuyển tiếp mạng TCP qua cầu nối WSL2/Windows Host.
   - **Chạy Worker trực tiếp trên Windows Host (máy TV2 & TV3):** Nhanh ở `TN19` (`37,17 – 38,62 ms`) và `BIM2` (`43,54 – 43,60 ms`), nhưng xuất hiện đuôi trễ (tail latency) ở 2 nhà máy có số tấm pin lớn hoặc sau nhiều lần nạp lại (`TNDL` `50.825` tấm, `TT12` `36.997` tấm) do truy vấn `SELECT ... FROM solar_modules WHERE plant_id = $1 ORDER BY mvt_id ASC LIMIT 10` kết hợp I/O WSL2.
3. **Kiểm chứng tính độc lập với khóa `BIGSERIAL mvt_id`:**
   - Trên máy TV3, dù `mvt_id` của `TNDL` (`1.461.682..1.461.691`) và `TT12` (`1.512.572..1.512.581`) khác với máy TV1 & TV2 (`58.158..58.167` và `108.983..108.992`) do sequence `BIGSERIAL` tăng qua các lần nạp thử nghiệm, luồng SSE và WebGL `setFeatureState` vẫn đồng bộ **100% chính xác** nhờ truy vấn động theo `plant_id` và `module_id` (không hardcode `mvt_id`).
   - **Khuyến nghị triển khai giai đoạn `REAL_AI` (Tuần 4–6):** Chạy chính thức `solargis_ai_worker` trong container Docker `linux/amd64` (giống cấu hình máy TV1) để giữ độ trễ ổn định `< 70 ms` và nạp sẵn thư viện `DJI Thermal SDK`.
