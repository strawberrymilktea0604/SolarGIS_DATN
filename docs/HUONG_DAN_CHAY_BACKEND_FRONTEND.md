# HƯỚNG DẪN KHỞI CHẠY & KIỂM THỬ HỆ THỐNG 100% FULL-STACK RUST
## (`PostGIS 16-3.4` + `Redis 7` + `Rust Axum Backend` + `Rust Leptos WASM / Trunk` + `Python AI Worker`)

**Dự án:** Hệ thống Bản sao số (Digital Twin) & AI Đa luồng Giám sát Nhà máy Điện mặt trời (`SolarGIS_DATN`)  
**Module phụ trách:** Module 3 — Thành viên 3 (`100% Full-Stack Rust` theo Đặc tả V6.3)

---

## 1. YÊU CẦU MÔI TRƯỜNG TRÊN MÁY PHÁT TRIỂN
- **Docker Desktop:** `Docker version 29.x` (chạy container `PostGIS 16-3.4` và `Redis 7`).
- **Rust Toolchain & WebAssembly Target (`100% Full-Stack Rust`):**
  - `cargo` & `rustc` (chạy `solar_backend` trên cổng `8080` và biên dịch `solar_frontend` dùng chung `solar_shared`).
  - Target WebAssembly & trình đóng gói `Trunk` cho `Leptos CSR`:
    ```powershell
    rustup target add wasm32-unknown-unknown
    cargo install trunk
    ```
- **Python 3.11+ (cho script nạp `.gpkg` và chạy Python Redis Worker Tuần 3):**
  - Cài thêm 2 gói nhẹ cho Worker khi chạy cục bộ trên Windows:
    ```powershell
    pip install redis "psycopg[binary]"
    ```
- **Bộ dữ liệu nền đã chép vào máy:**
  - 4 tệp lưới `.gpkg` đặt trong `data/gpkg/` (`thuannam19_completed.gpkg`, `BIM2_completed.gpkg`, `thuannamduclong_completed.gpkg`, `thientan_completed.gpkg`).
  - 4 tệp bản đồ trực giao `.pmtiles` đặt trong `data/artifacts/` (`tn19_ortho.pmtiles`, `bim2_ortho.pmtiles`, `tndl_ortho.pmtiles`, `tt12_ortho.pmtiles`) để `solar_backend` phục vụ trực tiếp tại route `/tiles/`.

---

## 2. QUY TRÌNH 4 BƯỚC CHẠY HỆ THỐNG CƠ BẢN (MỐC M1 — TUẦN 1 & TUẦN 2)

Để phát triển và gỡ lỗi thuận tiện nhất, bật **PostGIS + Redis bằng Docker**, còn **Rust Axum Backend (`8080`)** và **Rust Leptos WASM Frontend (`Trunk`, cổng `3000`)** chạy trực tiếp trên PowerShell.

### Bước 1: Kiểm tra file `.env` & Khởi chạy PostGIS 16-3.4 + Redis 7
Toàn bộ mật khẩu CSDL (`POSTGRES_PASSWORD`) và chuỗi kết nối (`DATABASE_URL`) nằm trong file `.env` ở thư mục gốc (đã được [`.gitignore`](../.gitignore) chặn đẩy lên Git; thành viên khác chỉ cần copy từ [`.env.example`](../.env.example) sang `.env`).

Mở **PowerShell #1** tại thư mục gốc của dự án (`SolarGIS_DATN`) và chạy:

```powershell
# 1. Khởi chạy 2 container nền tảng PostGIS 16-3.4 và Redis 7 (nạp biến từ file .env)
docker compose --env-file .env -f infra/docker-compose.yml up -d postgis redis

# 2. Kiểm tra trạng thái container (đợi cả hai hiện chữ "healthy")
docker ps
```

Khi `solargis_postgis` khởi chạy lần đầu, nó tự động chạy theo thứ tự 4 file SQL trong [`infra/postgres/init/`](../infra/postgres/init/):
1. [`01_schema.sql`](../infra/postgres/init/01_schema.sql): Tạo 7 bảng không gian (`EPSG:32649`), khóa nguyên `mvt_id BIGSERIAL`, cột `lrf_target_distance_m` (V6.1) và chỉ mục R-Tree `GIST`.
2. [`02_triggers.sql`](../infra/postgres/init/02_triggers.sql): Tạo Trigger `trg_sync_module_health_after_inspection` (kiểm tra `MAX(flight_date)` và bắt đủ `INSERT / UPDATE / DELETE`).
3. [`03_mvt_funcs.sql`](../infra/postgres/init/03_mvt_funcs.sql): Tạo hàm `get_solar_modules_mvt(z, x, y, plant_id)` xuất Vector Tiles nhị phân (`ST_AsMVT`).
4. [`04_seed_and_benchmark.sql`](../infra/postgres/init/04_seed_and_benchmark.sql): Tạo sẵn danh mục 4 trang trại (`TN19`, `BIM2`, `TNDL`, `TT12`) và hàm sinh lưới mẫu `seed_synthetic_tn19_modules()`.

---

### Bước 2: Nạp 4 File `.gpkg` (145.979 Tấm pin chuẩn V3) vào PostGIS & Đo `EXPLAIN ANALYZE`

```powershell
# Nạp tự động trọn bộ cả 4 nhà máy (TN19, BIM2, TNDL, TT12) từ data/gpkg/ vào PostGIS
python infra/postgres/ingest_gpkg_to_postgis.py --all
```

Đối chiếu nhanh số lượng tấm pin từng nhà máy trong PostGIS với file [`data/artifacts/audit_pca_summary.csv`](../data/artifacts/audit_pca_summary.csv):
```powershell
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "
SELECT p.plant_code,
       COUNT(m.module_id) FILTER (WHERE NOT m.is_distorted_recovered) AS original_qgis,
       COUNT(m.module_id) FILTER (WHERE m.is_distorted_recovered) AS recovered_pca,
       COUNT(m.module_id) AS total_completed
FROM solar_plants p
LEFT JOIN solar_modules m ON m.plant_id = p.id
GROUP BY p.id, p.plant_code
ORDER BY p.id;
"
```

Chạy khảo sát `EXPLAIN ANALYZE` (đo tốc độ xuất Vector Tiles động `ST_AsMVT` `< 8 ms`, `< 30 KB/tile`):
```powershell
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "EXPLAIN (ANALYZE, BUFFERS) SELECT OCTET_LENGTH(get_solar_modules_mvt(16, 52584, 30674, 1));"
```

---

### Bước 3: Khởi chạy Backend 100% Rust (`Axum` + `Tokio` + `SQLx` + `Redis Pub/Sub`)
Backend Rust (`solar_backend`) tự động đọc `.env` ở thư mục gốc (`load_dotenv_file()`). Mở **PowerShell #2** tại thư mục gốc dự án:

```powershell
cd modules\module3_digital_twin_app

# Biên dịch và khởi chạy server Rust Axum tại cổng 8080
cargo run --bin solar_backend
```

Khi thấy log:
```text
INFO solar_backend: Serving static PMTiles/Raster tiles from '../../data/artifacts' at /tiles
INFO solar_backend: Redis Pub/Sub bridge đang lắng nghe kênh 'pubsub:solargis:campaign_events'
INFO solar_backend: SolarGIS Rust Axum Backend listening on http://0.0.0.0:8080
```
Kiểm tra nhanh các API trên trình duyệt:
- Kiểm tra sức khỏe (phải báo cả `postgis_connected: true` và `redis_connected: true`): `http://localhost:8080/api/health`
- Bộ đếm hiệu năng cache Vector Tiles: `http://localhost:8080/api/metrics`
- Danh sách 4 nhà máy kèm tâm WGS84: `http://localhost:8080/api/plants`
- Vector Tile `.mvt` mẫu của Thuận Nam 19: `http://localhost:8080/api/tiles/TN19/16/52584/30674.mvt`

---

### Bước 4: Khởi chạy Frontend 100% Rust WebAssembly (`Leptos CSR/WASM` + `Trunk`)
Mở **PowerShell #3** tại thư mục gốc dự án, di chuyển vào crate `solar_frontend`:

```powershell
cd modules\module3_digital_twin_app\crates\solar_frontend

# Biên dịch sang wasm32-unknown-unknown & chạy máy chủ Trunk (tự proxy /api và /tiles sang cổng 8080)
trunk serve --port 3000
```

Khi thấy dòng `serving static assets at -> http://127.0.0.1:3000`, mở trình duyệt truy cập:
- **`http://localhost:3000`**

---

## 3. CÁC TÍNH NĂNG KIỂM CHỨNG NGAY TRÊN GIAO DIỆN LEPTOS WASM (`http://localhost:3000`)

1. **Trạng thái kết nối Full-Stack:** Góc trên thanh bên trái (Sidebar) hiện màu xanh lá: **`Đã kết nối PostGIS + Redis & Rust Axum`**.
2. **Chuyển đổi 04 Nhà máy & 04 Gói `.pmtiles` (145.979 tấm pin chuẩn V3 ở 60 FPS):**
   - Chọn lần lượt `TN19 (36.739)`, `BIM2 (21.418)`, `TNDL (50.825)`, `TT12 (36.997)` trên dropdown.
   - Cầu nối `#[wasm_bindgen]` ([`map_bridge.rs`](../modules/module3_digital_twin_app/crates/solar_frontend/src/map_bridge.rs) $\leftrightarrow$ [`maplibre_bridge.js`](../modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js)) tự động tải đúng file `/tiles/{code}_ortho.pmtiles` từ Rust Axum, đưa camera tới đúng tâm WGS84 của nhà máy và phủ khít lớp Vector Tiles `.mvt` từ PostGIS.
3. **Kiểm chứng Mốc M1 — Khóa nguyên `mvt_id` & Chống "Bóng ma trạng thái" (`Ghost State`):**
   - Bấm **`Nạp JSON Lỗi (setFeatureState)`**: Tải 120 khóa nguyên `mvt_id` từ `/api/plants/{code}/sample_fault_mvt_ids`, tô màu `CoA 2` (Vàng) / `CoA 3` (Đỏ) và in thời gian cập nhật `WASM -> WebGL` (`~0,5–1,5 ms`).
   - Bấm **`CoA 3 (Đỏ)`**, **`CoA 2 (Vàng)`**, **`Vùng méo PCA`**: Lọc mảng `Vec<f64>` ngay trên bộ nhớ tuyến tính WASM bằng `['in', ['id'], ['literal', matchedMvtIds]]` (lách hoàn hảo MapLibre Issue #6213).
   - Bấm **`Xóa Ghost (removeFeatureState)`**: Xóa sạch trạng thái lịch sử về `CoA 1` (Xanh lá) trong `< 0,5 ms`.
4. **Chi tiết Tấm pin (`Leptos Signal Inspector`):** Click trực tiếp vào bất kỳ tấm pin nào trên bản đồ để xem `module_id`, khóa nguyên `mvt_id`, `Row_ID / ID_Pin`, trạng thái nhiệt và cờ khôi phục vùng méo PCA.

---

## 4. HƯỚNG DẪN CHẠY NGHIỆM THU THỰC TẾ LUỒNG MOCK END-TO-END 10 CẶP ẢNH MẪU (TUẦN 3 — ĐẦU VIỆC 3.3)

Phần này hướng dẫn bạn **tự tay chạy kiểm chứng toàn trình 5 tầng** (`Leptos WASM` $\rightarrow$ `Rust Axum` $\rightarrow$ `Redis Queue` $\rightarrow$ `Python AI Worker` $\rightarrow$ `PostGIS Trigger` $\rightarrow$ `Redis Pub/Sub` $\rightarrow$ `SSE đổi màu bản đồ < 100 ms`) để ghi số liệu thực tế và ảnh chụp màn hình vào bảng nghiệm thu cuối file [`docs/report/module-3/tuan_3_tong_ket_module3.md`](report/module-3/tuan_3_tong_ket_module3.md).

### Bước 4.1: Đảm bảo 3 tiến trình nền đang chạy
Giữ nguyên 3 cửa sổ PowerShell từ Mục 2 đang chạy bình thường:
- **PowerShell #1:** Docker `solargis_postgis` & `solargis_redis` (`healthy`).
- **PowerShell #2:** `cargo run --bin solar_backend` (cổng `8080`, thấy log `Redis Pub/Sub bridge đang lắng nghe kênh 'pubsub:solargis:campaign_events'`).
- **PowerShell #3:** `trunk serve --port 3000` (mở trình duyệt tại `http://localhost:3000`, chọn nhà máy **Thuận Nam 19**).

### Bước 4.2: Bật Python Redis Worker ở chế độ `MOCK`
Mở **PowerShell #4** tại thư mục gốc dự án (`SolarGIS_DATN`). Đọc tự động mật khẩu từ file `.env` (không gõ tay mật khẩu) rồi chạy [`redis_consumer.py`](../modules/module2_uav_thermal_ai/worker/redis_consumer.py):

```powershell
# Tự động nạp biến môi trường từ file .env cục bộ vào phiên PowerShell hiện tại
Get-Content .env | ForEach-Object {
    if ($_ -match '^\s*([^#][^=]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim(), "Process")
    }
}

# Bật chế độ MOCK Tuần 3 và chạy Worker lắng nghe hàng đợi queue:solargis:strip_inspection_jobs
$env:WORKER_MODE="MOCK"
python modules/module2_uav_thermal_ai/worker/redis_consumer.py
```

Khi Worker khởi động thành công, màn hình **PowerShell #4** sẽ hiện:
```text
[INFO] [solargis-worker] Khởi động SolarGIS Python AI Worker | mode=MOCK | ...
[INFO] [solargis-worker] Đang lắng nghe hàng đợi Redis: queue:solargis:strip_inspection_jobs ...
```

### Bước 4.3: (Tùy chọn) Mở thêm cửa sổ theo dõi trực tiếp luồng SSE để đo độ trễ
Nếu muốn nhìn thấy nguyên gói JSON sự kiện `STRIP_PROCESSED` chạy qua đường ống SSE từ Rust Axum, mở **PowerShell #5** và chạy:
```powershell
curl.exe -N http://127.0.0.1:8080/api/events/stream
```

### Bước 4.4: Kích hoạt Mock End-to-End 10 Cặp Ảnh Mẫu & Kiểm tra 04 Tiêu chí Nghiệm thu
Quay lại trình duyệt **`http://localhost:3000`**, ở thanh bên trái (Sidebar), bấm nút màu xanh dương:
> **`Chạy Mock Pipeline 10 Cặp Ảnh (Redis -> PostGIS -> SSE)`**

Quan sát và ghi lại **4 minh chứng nghiệm thu** (chụp màn hình lưu vào `docs/report/module-3/figures/`):

1. **Minh chứng 1 — Đẩy Job & Xử lý bất đồng bộ (PowerShell #4 - Worker):**
   - Trong tích tắc, PowerShell #4 in log nhận job `strip_id=TN19_MOCK_31M_STRIP_01 | pairs=10`, ghi nhận thời gian **`processing_ms`** (thường `< 40 ms`), và báo `Đã PUBLISH sự kiện STRIP_PROCESSED lên kênh pubsub:solargis:campaign_events`.
2. **Minh chứng 2 — Đổi màu bản đồ tức thì qua SSE (`< 100 ms` trên Trình duyệt):**
   - Ngay lập tức, thanh trạng thái trên giao diện `Leptos WASM` chuyển thành dòng chữ xanh lá:
     **`SSE Realtime: Đã cập nhật 10 tấm pin lỗi (10/10 cặp ảnh)`**.
   - Các tấm pin đầu tiên của nhà máy Thuận Nam 19 trên bản đồ WebGL lập tức đổi sang màu **Vàng (`CoA 2`)** và **Đỏ (`CoA 3`)** mà không cần tải lại trang!
   - Bấm vào 1 trong 10 tấm pin vừa đổi màu để kiểm tra **Leptos Signal Inspector** hiển thị đúng loại lỗi (`Bypass`, `MultiHotSpot`, `ModuleOpenCircuit`, `SingleHotSpot`) và `CoA 2/3`.
3. **Minh chứng 3 — Kiểm chứng Trigger PostGIS (`trg_sync_module_health_after_inspection`) & Test F5:**
   - Bấm **`F5` (hoặc `Ctrl + Shift + R`)** tải lại toàn bộ trang web `http://localhost:3000`: **10 tấm pin vừa đổi màu Vàng/Đỏ vẫn GIỮ NGUYÊN MÀU 100%** (chứng minh Trigger PostGIS đã tự động đồng bộ ngược vào bảng `solar_modules` VÀ Rust Axum đã tự động xóa `tile_cache` cũ khi nhận sự kiện Pub/Sub!).
   - Chạy lệnh SQL đối chiếu trực tiếp trong PostGIS để chụp log đưa vào báo cáo:
     ```powershell
     docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "
     SELECT m.mvt_id, m.module_id, m.current_health_status, m.current_coa_class,
            l.temp_delta_measured_c, l.temp_delta_norm_1000wm2_c, l.qc_status
     FROM solar_modules m
     JOIN module_inspection_logs l ON l.module_id = m.module_id
     ORDER BY l.updated_at DESC
     LIMIT 10;
     "
     ```
4. **Minh chứng 4 — Kiểm tra đóng gói Docker Worker với `DJI Thermal SDK` (Phối hợp cùng TV1 & TV2):**
   - Đảm bảo đã chép bộ 4 file Linux SDK (`libdirp.so`, `libv_dirp.so`, `libv_iirp.so`, `libv_list.ini`) vào đúng thư mục `infra/dji_tsdk/linux/`.
   - Chạy build kiểm tra container `worker` kiến trúc `linux/amd64`:
     ```powershell
     docker compose --env-file .env -f infra/docker-compose.yml build worker
     ```

### Bước 4.5: Dọn dữ liệu Mock sau khi test xong (Nếu muốn đưa bản đồ về 100% xanh lá sạch sẽ)
Sau khi chụp đủ ảnh màn hình và ghi lại số liệu nghiệm thu, bạn có thể xóa chiến dịch Mock vừa chạy — **Trigger `AFTER DELETE` sẽ tự động trả cả 10 tấm pin về `'NORMAL'` và `CoA 1` (Xanh lá)** (đồng thời kiểm chứng luôn nhánh `DELETE` của Trigger!):
```powershell
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "
DELETE FROM module_inspection_logs WHERE campaign_id IN (SELECT id FROM flight_campaigns WHERE campaign_name LIKE 'Mock E2E%');
DELETE FROM flight_campaigns WHERE campaign_name LIKE 'Mock E2E%';
"
```
*(Sau đó khởi động lại `solar_backend` hoặc bấm `Ctrl + Shift + R` trên trình duyệt để thấy toàn bộ 10 tấm pin tự động xanh trở lại).*

---

## 5. CÁC LỆNH XỬ LÝ SỰ CỐ THƯỜNG GẶP (TROUBLESHOOTING)
- **Làm mới hoàn toàn CSDL PostGIS (khi sửa file SQL trong `infra/postgres/init/`):**
  ```powershell
  docker compose --env-file .env -f infra/docker-compose.yml down -v
  docker compose --env-file .env -f infra/docker-compose.yml up -d postgis redis
  ```
  *(Cờ `-v` xóa volume cũ để container PostGIS chạy lại các file `01_schema.sql` $\rightarrow$ `04_seed_and_benchmark.sql` từ đầu; sau đó chạy lại `python infra/postgres/ingest_gpkg_to_postgis.py --all`).*
- **Đổi cổng Proxy Backend nếu cổng `8080` bị chiếm:** Cập nhật mục `[[proxy]] backend = "http://127.0.0.1:8081/api/"` và `/tiles/` trong [`modules/module3_digital_twin_app/crates/solar_frontend/Trunk.toml`](../modules/module3_digital_twin_app/crates/solar_frontend/Trunk.toml) trước khi chạy `trunk serve`.
- **Chạy lại kịch bản đo tải 100–500 req/s thực tế vào cổng `8080` (Mốc M1):**
  ```powershell
  python modules/module3_digital_twin_app/scripts/benchmark_week2_m1.py --live
  ```

---

## 6. QUY TRÌNH GIA CỐ PRE-M2 (TUẦN 6 — ĐẦU VIỆC `6.0 & 6.3`) & TRIỂN KHAI THỰC TẾ GIAI ĐOẠN 3 (TUẦN 7 — ĐẦU VIỆC `7.0`: `FIELD GCS DOCKER` & `VPS .id.vn + CLOUDFLARE R2 + CI/CD`)

Sau khi hoàn tất đợt gia cố `Pre-M2 Hardening` và kết xuất PDF `Typst` thật ở Tuần 6 (`Đầu việc 6.0 – 6.3`), từ đầu Tuần 7 (`Đầu việc 7.0`) hệ thống vận hành song song trên 2 môi trường bổ trợ mà không thay đổi bất kỳ lược đồ 7 bảng hay API nào trong [`DATA_CONTRACT.md`](./DATA_CONTRACT.md):

1. **Môi trường 1 — Trạm mặt đất hiện trường (`Field GCS Local Docker Compose` — Phục vụ Demo chính 0ms tại Hội đồng):**
   - Bổ sung `.dockerignore` ở thư mục gốc và container `frontend` (`infra/Dockerfile.frontend`: multi-stage `trunk build --release` $\rightarrow$ `nginx:alpine`) đứng trước `backend:8080`.
   - Khởi chạy toàn bộ 5 dịch vụ bằng 1 lệnh duy nhất:
     ```powershell
     docker compose --env-file .env -f infra/docker-compose.yml up -d --build
     ```
2. **Môi trường 2 — Cổng WebGIS Trực tuyến (`https://solargis.<ten-mien>.id.vn` — Phục vụ Hội đồng quét Mã QR trải nghiệm trực tiếp):**
   - **Phân phối bản đồ nền `.pmtiles` qua Cloudflare R2 (`Free 10GB`, `0đ Egress`):** Tải 4 tệp `tn19_ortho.pmtiles`, `bim2_ortho.pmtiles`, `tndl_ortho.pmtiles`, `tt12_ortho.pmtiles` lên bucket R2 gắn tên miền phụ `https://cdn.<ten-mien>.id.vn`, bật CORS mở header `Range` / `Content-Range` và cập nhật cột `solar_plants.pmtiles_url` tương ứng.
   - **Cấu hình NGINX Single-Origin & SSL/TLS `Full (Strict)`:**
     - Chuyển Nameserver tên miền `.id.vn` sang **Cloudflare DNS**, tạo chứng chỉ **Cloudflare Origin CA (15 năm)** gắn vào NGINX trên VPS Ubuntu `x86_64` (`>= 4GB RAM + 4GB Swap`).
     - Đặt `client_max_body_size 100M;` (giao diện chia lô upload `5–8 cặp ảnh/request` `< 50 MB` dưới trần `100 MB` của Cloudflare Proxy) và tắt bộ đệm cho luồng SSE tại `location /api/events/stream` (`proxy_buffering off; proxy_cache off; proxy_read_timeout 3600s;`).
   - **Tự động hóa CI/CD (`GitHub Actions -> ghcr.io -> VPS`):** Pipeline [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) bắt buộc vượt qua `cargo test`, `cargo check -p solar_frontend --target wasm32-unknown-unknown` và `pytest` trước khi đẩy image gắn nhãn `git SHA` lên `ghcr.io`; trên VPS đặt sẵn tệp `.env` riêng ngoài Git và cập nhật bằng `docker compose pull && docker compose up -d` (không biên dịch Rust/WASM trực tiếp trên VPS).


### Bước 6.3: Lệnh Triển khai Thực tế trên VPS Ubuntu (`docker-compose.prod.yml` + `prod_ssl.conf`)
```bash
# 1. Đặt chứng chỉ Cloudflare Origin CA (15 năm) ngoài Git tại:
#    /etc/solargis/certs/origin.pem và /etc/solargis/certs/origin.key
#    Cấp quyền đọc an toàn cho user non-root của nginx-unprivileged (UID 101:101):
chown 101:101 /etc/solargis/certs/origin.pem /etc/solargis/certs/origin.key
chmod 644 /etc/solargis/certs/origin.pem
chmod 600 /etc/solargis/certs/origin.key
# 2. Cấp quyền ghi cho user non-root (UID 1000:1000 — appuser/worker trong container) đối với các thư mục bind-mount
mkdir -p data/uploads data/crops
chown -R 1000:1000 data/uploads data/crops
# 3. Đặt tệp .env thật trên VPS (POSTGRES_PASSWORD, REDIS_PASSWORD, SOLARGIS_API_KEY, GHCR_OWNER=strawberrymilktea0604)
docker compose --env-file .env -f infra/docker-compose.prod.yml pull
docker compose --env-file .env -f infra/docker-compose.prod.yml up -d

# Rollback tức thì về bản image SHA cũ khi cần:
IMAGE_TAG=sha-<7_ky_tu> docker compose --env-file .env -f infra/docker-compose.prod.yml up -d
```
