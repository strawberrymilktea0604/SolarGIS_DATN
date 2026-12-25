# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 7 — MODULE 3 (`28/12/2026` – `03/01/2027`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)**
- **Phạm vi báo cáo Tuần 7 (Hoàn thành phần Hạ tầng chung `7.0` & Điểm nối `7.0B-Web`):** Triển khai đầy đủ **Đầu việc 7.0 (`7.0.1` – `7.0.3` và `7.0.5` cho Module 3 & Hạ tầng Lai)** gồm: Đóng gói `Field GCS Docker Compose 5 dịch vụ 1 lệnh`, `NGINX Single-Origin` + khóa `CORS_ALLOWED_ORIGINS`, đường ống `CI/CD Test Gate -> ghcr.io`, cấu hình Production `VPS .id.vn` (`SSL Full Strict` + `Cloudflare Origin CA`), và hoàn thiện **Đầu việc `7.0B-Web`** (endpoint chỉ đọc `GET /api/campaigns/:id/al_dataset_export` cho nhánh *Active Learning* + đồng bộ cảnh báo QC dải bay tới HUD WebGL), đồng thời soạn thảo khung LaTeX chuẩn ĐHXDHN cùng **Chương 1–5** cho **Đầu việc `7.3`**.

---

## 1. TỔNG QUAN TIẾN ĐỘ HẠNG MỤC ĐẦU VIỆC 7.0

| Mã việc nhỏ | Hạng mục công việc | Tệp cấu hình / Mã nguồn trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`7.0.1`** | **Tài sản Học thuật Chung:** Khóa `Hình 1.1` ranh giới cá nhân 3 thành viên (`fig1_1_scope_tv3.png`), bảng ký hiệu toán học & bộ số liệu chuẩn V3 (`145.979` tấm pin, `77,82 MB` `.pmtiles`). | - [QUY_CHUAN_KY_HIEU_VA_SO_LIEU_V3.md](../../thesis_shared/QUY_CHUAN_KY_HIEU_VA_SO_LIEU_V3.md)<br>- [fig1_1_system_architecture.puml](../../thesis_shared/fig1_1_system_architecture.puml) | **Đã hoàn thành** |
| **`7.0.2`** | **Đóng gói Frontend `NGINX Single-Origin` & Khóa CORS Backend:** Tạo `.dockerignore`, multi-stage `infra/Dockerfile.frontend` (`rust:1-bookworm` + `trunk v0.22.2` build `--release` $\rightarrow$ `nginxinc/nginx-unprivileged:1.27-alpine`, UID `101`, cổng nội bộ `8080/8443`), cấu hình `infra/nginx/default.conf` (`gzip` cho `.wasm`/`.mvt`, `client_max_body_size 100M`, tắt buffering cho SSE `/api/events/stream`, proxy `/api/`, `/tiles/`, `/data/crops/`), và khôi phục `build_cors_layer()` trong `solar_backend/src/main.rs` đọc danh sách từ `CORS_ALLOWED_ORIGINS`. | - [.dockerignore](../../../.dockerignore)<br>- [Dockerfile.frontend](../../../infra/Dockerfile.frontend)<br>- [default.conf](../../../infra/nginx/default.conf)<br>- [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs) | **Hoàn thành `100%`** |
| **`7.0.3`** | **Hoàn thiện `infra/docker-compose.yml` Chạy 5 Dịch vụ Bằng 1 Lệnh (`Field GCS Mode`):** Tích hợp service thứ 5 `frontend` (map `${FRONTEND_PORT:-80}:8080`), khóa toàn bộ cổng nội bộ về loopback `127.0.0.1`, bật xác thực `--requirepass` cho Redis, thiết lập `healthcheck` cho cả `backend` & `frontend`, giới hạn `mem_limit` và xoay vòng log `json-file (10m × 3)` cho cả 5 container; đồng bộ `.env.example` và `Makefile`. | - [docker-compose.yml](../../../infra/docker-compose.yml)<br>- [.env.example](../../../.env.example)<br>- [Makefile](../../../Makefile) | **Hoàn thành `100%`** |
| **`7.0.5`** | **CI/CD `Test Gate -> ghcr.io` & Cấu hình VPS `.id.vn` (`SSL Full Strict`):** Mở rộng `.github/workflows/ci.yml` với 3 job (`check-and-test-rust` chạy `cargo test --workspace` + `wasm32`, `test-python-packages` chạy `pytest` cả 3 phân hệ, `publish-ghcr-images` chỉ push 3 image lên `ghcr.io` khi merge vào `main` kèm tag `sha-<7>` & `latest`; CD bán tự động qua `docker compose pull && up -d` theo SHA); tạo `infra/docker-compose.prod.yml` và `infra/nginx/prod_ssl.conf` dùng chứng chỉ `Cloudflare Origin CA` (`/etc/solargis/certs/origin.{pem,key}`); cập nhật tài liệu vận hành. | - [ci.yml](../../../.github/workflows/ci.yml)<br>- [docker-compose.prod.yml](../../../infra/docker-compose.prod.yml)<br>- [prod_ssl.conf](../../../infra/nginx/prod_ssl.conf)<br>- [HUONG_DAN_CHAY_BACKEND_FRONTEND.md](../../HUONG_DAN_CHAY_BACKEND_FRONTEND.md)<br>- [CauTrucThuMuc.md](../../CauTrucThuMuc.md) | **Đã nghiệm thu PASS** *(xem [nghiem_thu_vps_live_4_nha_may.md](nghiem_thu_vps_live_4_nha_may.md))* |
| **`7.0B-Web`** | **Điểm nối API *Active Learning* (`al_dataset_export`) & Cảnh báo QC dải bay (không sửa ERD 7 bảng):** Bổ sung `ThermalFaultClass::yolo_class_id()` trong `solar_shared`; triển khai tuyến chỉ đọc `GET /api/campaigns/:id/al_dataset_export` (`?format=json` & `?format=yolo`) xuất các mẫu đã được kỹ sư thẩm định (`HUMAN_CONFIRMED`, `HUMAN_CORRECTED`) từ `module_inspection_logs` + `raw_image_pairs`; đồng bộ các trường `unmatched_observations_count`, `mean_aisle_intrusion_rate`, `aisle_intrusion_warning`, `strip_qc_warning` từ Redis Pub/Sub qua `/fault_states` lên HUD WebGL. | - [solar_shared/src/lib.rs](../../../modules/module3_digital_twin_app/crates/solar_shared/src/lib.rs)<br>- [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [map_hud_overlays.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/map_hud_overlays.rs) | **Hoàn thành `100%`** |
| **`7.3`** | **Chuẩn hóa khung LaTeX ĐHXDHN (`Mẫu ĐATN-14` & `ĐATN-01`) + Bản thảo Chương 1–5:** Dựng lại `docs/latex/main.tex` (LuaLaTeX `13pt`, lề chuẩn, giãn dòng `1,3`, Việt hóa, Biber), hoàn thiện bìa phụ, trang tóm tắt 1 trang, `Mẫu ĐATN-01`, 05 chương đầu kèm đầy đủ sơ đồ PTTKHT & bảng biểu benchmark thực tế. | - [main.tex](../../latex/main.tex)<br>- [chuong1.tex](../../latex/chapters/chuong1.tex) $\rightarrow$ [chuong5.tex](../../latex/chapters/chuong5.tex) | **Hoàn thành `100%`** |

---

## 2. CHI TIẾT KỸ THUẬT VIỆC `7.0.2` & `7.0.3`: KIẾN TRÚC FIELD GCS 5 DỊCH VỤ

### 2.1. Mô hình `NGINX Single-Origin` (`Dockerfile.frontend` + `infra/nginx/default.conf`)
Để xóa bỏ tình trạng phải chạy thủ công `trunk serve` khi vận hành thực tế ngoài công trường hoặc trên VPS, giao diện WebAssembly được đóng gói theo quy trình **Multi-stage Docker**:
1. **Stage 1 (`builder` — `rust:1-bookworm`):** Cài target `wasm32-unknown-unknown` và `trunk v0.22.2`, chạy `trunk build --release` biên dịch `solar_frontend` thành bộ tệp tĩnh trong `dist/`.
2. **Stage 2 (`nginxinc/nginx-unprivileged:1.27-alpine`, UID `101`):** Chỉ mang `dist/` sang image NGINX non-root siêu nhẹ và phục vụ qua mô hình **Single-Origin** trên cổng nội bộ `8080` (Production SSL: `8443`):
   - `location = /api/events/stream`: Bắt buộc cấu hình `proxy_http_version 1.1`, `proxy_set_header Connection ""`, `proxy_buffering off`, `proxy_cache off`, `gzip off`, `proxy_read_timeout 3600s` để giữ nguyên độ trễ đẩy màu lỗi `SSE` thời gian thực (`< 100 ms`).
   - `location /api/`: Chuyển tiếp tới `http://backend:8080`, nâng `client_max_body_size 100M` khớp với cơ chế chia lô upload `< 48 MB/request` đã gia cố ở Tuần 6 và trần `100 MB` của Cloudflare Proxy.
   - `location /tiles/` & `location /data/crops/`: Proxy tới `http://backend:8080`, giữ nguyên header `Range` / `If-Range` và tắt buffering để `PMTiles HTTP 206 Partial Content` đọc từng byte trực tiếp.
   - `location /`: Fallback SPA về `/index.html`, bật nén `gzip` cấp độ `6` cho `application/wasm`, `application/vnd.mapbox-vector-tile`, JS/CSS/JSON.

### 2.2. Topology 5 Container & Gia cố An toàn Mạng/Tài nguyên (`infra/docker-compose.yml`)

Toàn bộ cụm **Field GCS Mode** khởi động bằng 1 lệnh (`make up-build` hoặc `docker compose --env-file .env -f infra/docker-compose.yml up -d --build`) với cấu hình phân bổ tài nguyên và khóa mạng như sau:

| Dịch vụ | Tên Container | Cổng mở ra Host | Giới hạn RAM (`mem_limit`) | Cơ chế Bảo mật & Kiểm tra Sức khỏe |
| :--- | :--- | :---: | :---: | :--- |
| **`postgis`** (`postgis/postgis:16-3.4`) | `solargis_postgis` | `127.0.0.1:${POSTGRES_PORT:-5433}:5432` | `1536m` (`shm_size: 256m`) | Khóa loopback; `pg_isready` mỗi `5s`; xoay vòng log `10m × 3`. |
| **`redis`** (`redis:7-alpine`) | `solargis_redis` | `127.0.0.1:6379:6379` | `256m` | Khóa loopback; bắt buộc `--requirepass "${REDIS_PASSWORD}"` + `--appendonly yes`; healthcheck bằng `redis-cli -a "$REDIS_PASSWORD" ping`. |
| **`backend`** (`Dockerfile.backend`) | `solargis_backend` | `127.0.0.1:8080:8080` | `512m` | Khóa loopback; kết nối Redis có mật khẩu (`redis://:${REDIS_PASSWORD}@redis:6379`); chờ `postgis` & `redis` healthy; healthcheck `curl -fsS /api/health`. |
| **`frontend`** (`Dockerfile.frontend`) | `solargis_frontend` | `${FRONTEND_PORT:-80}:8080` | `128m` | Cổng vào duy nhất cho trình duyệt (`Single-Origin`, `nginx-unprivileged` UID `101`); chờ `backend` `service_healthy`; healthcheck `wget -qO- http://127.0.0.1:8080/`. |
| **`worker`** (`Dockerfile.worker`) | `solargis_ai_worker` | Không mở cổng | `3072m` | Kết nối nội bộ `postgis` & `redis` có mật khẩu (`LD_LIBRARY_PATH=/opt/dji_tsdk`), bảo vệ bộ nhớ máy trạm không bị phình OOM. |

Tổng ngưỡng trần `mem_limit` của nhóm **4 dịch vụ Web/DB cốt lõi** (`postgis + redis + backend + frontend`) là **`2.432 MiB`** (`~2,38 GiB` nhị phân / `2,43 GB` thập phân), và khi bật kèm `worker` AI (`3.072 MiB`) là **`5.504 MiB`** (`~5,38 GiB` nhị phân / `5,50 GB` thập phân), phù hợp triển khai cả trên laptop trạm mặt đất lẫn Cloud VPS `>= 4 GB RAM + 4 GB Swap`.

---

## 3. KIỂM TRA CẤU HÌNH & HƯỚNG DẪN NGHIỆM THU VIỆC `7.0.3`

### 3.1. Điều kiện Tiên quyết trên `.env` Cục bộ
Trước khi chạy lệnh dựng 5 container, bổ sung 3 biến mới từ [.env.example](../../../.env.example) vào tệp `.env` riêng trên máy (tuyệt đối không đưa `.env` lên Git):

```ini
REDIS_PASSWORD=mat_khau_redis_manh_cua_ban
REDIS_URL=redis://:mat_khau_redis_manh_cua_ban@localhost:6379
FRONTEND_PORT=80
CORS_ALLOWED_ORIGINS=
```
*(Khi chỉ chạy dev riêng với `trunk serve` ở cổng `3000`, đặt `CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`; khi chạy qua NGINX cổng `80`, để trống).*

### 3.2. Bộ Lệnh Khởi chạy & Nghiệm thu Trực tiếp (PowerShell)
```powershell
# 1. Dựng và khởi chạy trọn bộ 5 dịch vụ bằng 1 lệnh duy nhất
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
# Hoặc chỉ bật 4 dịch vụ Web/DB nếu không chạy AI Worker trên máy này:
docker compose --env-file .env -f infra/docker-compose.yml up -d --build postgis redis backend frontend

# 2. Xác nhận trạng thái healthy của các container và cổng bind 127.0.0.1
docker ps

# 3. Kiểm tra luồng Single-Origin đi qua NGINX cổng 80 -> backend -> PostGIS/Redis
curl.exe -s http://localhost/api/health
```
Mở trình duyệt tại **`http://localhost`** để xác nhận giao diện `Leptos WASM` + `MapLibre WebGL 60 FPS` tải được đầy đủ `4` nhà máy (`145.979` tấm pin), không phát sinh lỗi CORS và luồng SSE `/api/events/stream` kết nối `CONNECTED`.

---

## 4. CHI TIẾT KỸ THUẬT VIỆC `7.0.5`: CI/CD `GHCR.IO` & TRIỂN KHAI VPS `.ID.VN` (`SSL FULL STRICT`)

1. **Đường ống CI/CD 3 Tầng (*Build Once, Deploy Anywhere* — [.github/workflows/ci.yml](../../../.github/workflows/ci.yml)):**
   - **Cổng kiểm thử Rust (`check-and-test-rust`):** Bắt buộc vượt qua `cargo test --workspace --locked` (`16` unit test offline: `14` `solar_backend` + `2` `solar_shared`) và `cargo check -p solar_frontend --target wasm32-unknown-unknown --locked`.
   - **Cổng kiểm thử Python (`test-python-packages`):** Chạy `pytest` trên cả `packages/spatial_grid_index`, `modules/module1_ortho_pipeline` và `modules/module2_uav_thermal_ai`.
   - **Đóng gói & Xuất bản (`publish-ghcr-images`):** Chỉ chạy khi push/merge vào `main` và cả 2 cổng test đều xanh; build & đẩy 3 image `solargis-frontend`, `solargis-backend`, `solargis-worker` lên `ghcr.io/strawberrymilktea0604/` với 2 nhãn `:latest` và `:sha-<7_ky_tu>` (cho phép rollback tức thì).
2. **Production Compose & HTTPS `Full (Strict)` ([docker-compose.prod.yml](../../../infra/docker-compose.prod.yml) & [prod_ssl.conf](../../../infra/nginx/prod_ssl.conf)):**
   - VPS chạy hoàn toàn bằng image dựng sẵn (`IMAGE_TAG`), tiêu tốn **`0 MB` RAM** biên dịch Rust/WASM.
   - NGINX Production chuyển hướng `80 -> 443`, bật `TLSv1.2 / TLSv1.3` với cặp chứng chỉ **Cloudflare Origin CA (15 năm)** mount từ `/etc/solargis/certs/origin.{pem,key}`, giữ nguyên `proxy_buffering off` cho SSE và `client_max_body_size 100M` cho upload.

---

## 5. CHI TIẾT KỸ THUẬT VIỆC `7.0B-WEB`: ĐIỂM NỐI ACTIVE LEARNING (`al_dataset_export`) & CẢNH BÁO QC DẢI BAY

Để phục vụ nhánh mở rộng `PFL (FedPer/FedBN) + QC-Driven Active Learning` theo định hướng GVHD mà vẫn giữ nguyên **100% lược đồ PostGIS 7 bảng chuẩn 3NF** và bộ trọng số Production baseline $\theta^{(0)}$, Module 3 bổ sung hai cơ chế tích hợp gọn nhẹ:

1. **Tuyến API chỉ đọc `GET /api/campaigns/:campaign_id/al_dataset_export`:**
   - Hỗ trợ 2 chế độ đầu ra qua tham số truy vấn:
     - `?format=json` *(mặc định)*: Trả gói JSON chuẩn `solargis.al_export.v1` gồm siêu dữ liệu chiến dịch (`plant_code`, `uav_camera_model`, `irradiance_wm2`, `mean_aisle_intrusion_rate`), bảng `class_map` chuẩn `DATA_CONTRACT.md §1.3` (`0=SingleHotSpot`, `1=MultiHotSpot`, `2=Bypass`, `3=ModuleOpenCircuit`), số lượng `human_confirmed_count` / `human_corrected_count`, và danh sách các mẫu đã được kỹ sư O&M thẩm định (`qc_status IN ('HUMAN_CONFIRMED', 'HUMAN_CORRECTED')`). Mỗi mẫu trả kèm `crop_rgb_url`, `crop_thermal_url`, `raw_rgb_path`, `raw_thermal_path`, `thermal_filename`, `aisle_intrusion_rate`, `bbox_thermal_px` và dòng nhãn chuẩn hóa `yolo_label_line`.
     - `?format=yolo` *(hoặc `yolo_txt`)*: Xuất trực tiếp tệp văn bản `.txt` chứa chú thích `# module_id=... qc_status=...`; **ưu tiên xuất YOLO-OBB 8 tọa độ** từ `bbox_thermal_px["corners"]` (4 đỉnh xoay) và chỉ fallback HBB 4 số `<class_id> <cx> <cy> <w> <h>` cho bản ghi cũ không có `corners` (hỗ trợ cả pixel `640 × 512` lẫn `normalized_pct`).
2. **Đồng bộ & lưu bền vững cảnh báo QC dải bay xuyên suốt `Worker -> Redis -> Backend -> WASM HUD`:**
   - Các trường `unmatched_observations_count`, `mean_aisle_intrusion_rate`, `aisle_intrusion_warning` (`> 8%`) và `strip_qc_warning` được lưu trong bộ nhớ `campaign_qc_diagnostics` của `solar_backend` **đồng thời persist sang Redis** (`solargis:qc_diag:{campaign_id}`, TTL 30 ngày, không sửa ERD 7 bảng) để không mất cảnh báo khi restart container; trả về trong cả luồng SSE (`CampaignProgressEvent`) lẫn API `GET /api/campaigns/:id/fault_states` (`CampaignFaultStatesResponse`), hiển thị ngay lên thanh HUD cảnh báo trong [map_hud_overlays.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/map_hud_overlays.rs).
3. **Kiểm chứng biên dịch & Unit Test offline sau khi tích hợp `7.0B-Web`:**
   - `cargo test --workspace --offline`: **`16 passed; 0 failed`** (`14` test trong `solar_backend` gồm `al_export_formats_yolo_bbox_from_pixels_and_normalized_pct` kiểm tra cả YOLO-OBB 8 tọa độ & `extract_filename_from_path`, và `al_export_yolo_txt_contains_header_and_confirmed_samples`; `2` test trong `solar_shared` gồm `thermal_fault_class_yolo_ids_match_data_contract`).
   - `cargo check -p solar_frontend --target wasm32-unknown-unknown --offline`: **Exit code `0`** (`0` lỗi).

---

## 6. KẾT QUẢ BENCHMARK HẠ TẦNG LAI & CLOUDFLARE R2 (`week7_hybrid_r2_benchmark.json`)

Số liệu thực đo ngày `2026-12-17T17:03:37Z` bằng [benchmark_week7_hybrid_and_r2.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week7_hybrid_and_r2.py) qua cổng `NGINX Single-Origin` (`http://127.0.0.1:80`) và `Cloudflare R2` (`https://cdn.solargis.id.vn`):

| Mã kiểm tra | Hạng mục đo kiểm | Kết quả | Số liệu chính |
| :---: | :--- | :---: | :--- |
| **`7.0-01`** | `NGINX Single-Origin` · `/api/health` · `pmtiles_url` động · Gzip WASM · SSE headers | **PASS** | `/api/health`: `32,61 ms`; `/api/plants`: `1.393,75 ms` (cold, đủ `4` nhà máy trỏ `https://cdn.solargis.id.vn/*.pmtiles`); WASM gzip giảm **`65,21%`** (`1.014.018 B -> 352.731 B`); SSE `200 text/event-stream` (`21,58 ms`). |
| **`7.0-02`** | `PMTiles HTTP 206 Range Requests` (Local NGINX/Backend) | **PASS** | Đủ `4/4` gói `HTTP 206` (`77.810.578 B = 77,81 MB`); `16 KB` header `p50 = 5,16 ms` (`p95 = 17,27 ms`); `32 KB` chunk `p50 = 6,00 ms` (`p95 = 30,28 ms`). |
| **`7.0-03`** | `PMTiles HTTP 206 Probe` (Cloudflare R2 Public) | **PASS** | Đủ `4/4` gói `HTTP 206` khớp kích thước byte với Local; `16 KB` header `p50 = 317,20 ms` (`p95 = 513,11 ms`); `32 KB` chunk `p50 = 318,57 ms` (`p95 = 589,93 ms`). |
| **`7.0B-01`** | `GET /api/campaigns/:id/al_dataset_export` (`JSON` & `YOLO`) | **PASS** | `JSON = 39,17 ms`; `YOLO = 3,81 ms`; xuất đúng `2` mẫu (`1 HUMAN_CONFIRMED`, `1 HUMAN_CORRECTED`), loại `PENDING_QC`. |

---

### 6.2. Nghiệm thu Live VPS Production (`https://solargis.id.vn`, ngày `2026-12-25`)

Kiểm tra trực tiếp bằng các yêu cầu HTTP GET chỉ đọc qua Cloudflare HTTPS `Full (Strict)` và Cloudflare R2:

| Hạng mục kiểm tra | Endpoint / Tài nguyên | Kết quả thực đo | Trạng thái |
| :--- | :--- | :--- | :---: |
| **Frontend HTTPS & Cloudflare** | `GET https://solargis.id.vn/` | `HTTP 200` (`2.070 B`, `526,5 ms`), `Server: cloudflare` (`CF-RAY: ...-HKG`) | **PASS** |
| **Security Headers** | `https://solargis.id.vn/` | `HSTS max-age=31536000; includeSubDomains`, `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` | **PASS** |
| **Healthcheck PostGIS + Redis** | `GET /api/health` | `HTTP 200` (`280,2 ms`), `db_ping_ms = 0.28`, `postgis_connected = true`, `redis_connected = true` | **PASS** |
| **Danh sách 4 nhà máy (cold/warm)** | `GET /api/plants` | `HTTP 200` (`541,1 ms` / `459,5 ms`), khớp đúng **`145.979` tấm** (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`) | **PASS** |
| **R2 `TN19` PMTiles + CORS** | `https://cdn.solargis.id.vn/tn19_ortho.pmtiles` | `HTTP 206` (`340,8 ms`), `magic='PMTiles'`, `bytes 0-126/12716707`, `ACAO: https://solargis.id.vn` | **PASS** |
| **R2 `BIM2` PMTiles + CORS** | `https://cdn.solargis.id.vn/bim2_ortho.pmtiles` | `HTTP 206` (`189,3 ms`), `magic='PMTiles'`, `bytes 0-126/24847586`, `ACAO: https://solargis.id.vn` | **PASS** |
| **R2 `TNDL` PMTiles + CORS** | `https://cdn.solargis.id.vn/tndl_ortho.pmtiles` | `HTTP 206` (`197,3 ms`), `magic='PMTiles'`, `bytes 0-126/19036758`, `ACAO: https://solargis.id.vn` | **PASS** |
| **R2 `TT12` PMTiles + CORS** | `https://cdn.solargis.id.vn/tt12_ortho.pmtiles` | `HTTP 206` (`240,1 ms`), `magic='PMTiles'`, `bytes 0-126/21209527`, `ACAO: https://solargis.id.vn` | **PASS** |
| **API Campaigns (4 trạm)** | `GET /api/plants/{code}/campaigns` | `HTTP 200` (`~232–237 ms`) trên cả 4 trạm | **PASS** |
| **SSE Realtime Stream** | `GET /api/events/stream` | `HTTP 200` (`603,6 ms`), `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `Content-Encoding: None` (NGINX tắt gzip đúng chuẩn SSE) | **PASS** |

- **Cập nhật nghiệm thu live 4 nhà máy (`2026-12-25`):** Sau đợt kiểm tra nền `0 campaigns` ban đầu, nhóm đã hoàn tất nghiệm thu thực tế `REAL_AI` cả 4 nhà máy (`DEMO_TN19_35M`, `DEMO_BIM2_20M`, `DEMO_TNDL_34M`, `DEMO_TT12_39M` — `10` bản ghi lỗi ghép chuẩn CAD, `24` quan sát ngoài lưới CAD bật cảnh báo QC, xuất thật PDF `Typst` & nhãn `YOLO-OBB` 8 tọa độ) tại [nghiem_thu_vps_live_4_nha_may.md](nghiem_thu_vps_live_4_nha_may.md).

---

## 7. VIỆC CẦN LÀM TIẾP (TUẦN 8)
1. **Hoàn thiện báo cáo & kiểm thử chéo Tuần 8:** Hoàn thiện Chương 6, Chương 7, Phụ lục C & D của quyển thuyết minh LaTeX (`docs/latex/` — hiện bị `.gitignore` ở nhánh `main`), rà soát đồng bộ số liệu với `QUY_CHUAN_KY_HIEU_VA_SO_LIEU_V3.md` và thực hiện kiểm thử chéo liên module (`Mẫu ĐATN-02`).
2. **Duy trì môi trường Demo 3 lớp cho buổi bảo vệ:** Giữ `DEMO_TN19_35M` và `DEMO_TNDL_34M` trên VPS `https://solargis.id.vn` kèm bản Local Docker trên laptop dự phòng và video quay sẵn 60 FPS.
