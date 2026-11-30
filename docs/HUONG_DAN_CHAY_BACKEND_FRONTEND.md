# HƯỚNG DẪN KHỞI CHẠY & KIỂM THỬ HỆ THỐNG 100% FULL-STACK RUST (POSTGIS, AXUM BACKEND & LEPTOS WASM MAPLIBRE FRONTEND)

**Dự án:** Hệ thống Bản sao số (Digital Twin) & AI Đa luồng Giám sát Nhà máy Điện mặt trời (`SolarGIS_DATN`)  
**Module phụ trách:** Module 3 — Thành viên 3 (`PostGIS 16-3.4` + `Rust Axum` + `Rust Leptos WASM / Trunk + MapLibre GL JS 60 FPS`)

---

## 1. YÊU CẦU MÔI TRƯỜNG TRÊN MÁY PHÁT TRIỂN
- **Docker Desktop:** `Docker version 29.x` (dùng để chạy container `PostGIS 16-3.4` và `Redis 7`).
- **Rust Toolchain & WebAssembly Target (`100% Full-Stack Rust`):**
  - `cargo` & `rustc` (chạy `solar_backend` trên cổng `8080` và biên dịch `solar_frontend` dùng chung `solar_shared`).
  - Target WebAssembly & trình đóng gói `Trunk` cho `Leptos CSR`:
    ```powershell
    rustup target add wasm32-unknown-unknown
    cargo install trunk
    ```

---

## 2. QUY TRÌNH 4 BƯỚC CHẠY THỬ NGAY TRÊN MÁY CỤC BỘ (WINDOWS POWERSHELL)

Để quá trình phát triển và gỡ lỗi (debug) thuận tiện nhất, bạn bật **PostGIS + Redis bằng Docker**, còn **Rust Axum Backend** và **Rust Leptos WASM Frontend (`Trunk`)** chạy trực tiếp trên PowerShell để có Hot-Reload nhanh.

### Bước 1: Kiểm tra file `.env` & Khởi chạy Cơ sở dữ liệu PostGIS 16-3.4 + Redis 7
Toàn bộ mật khẩu CSDL (`POSTGRES_PASSWORD`) và chuỗi kết nối (`DATABASE_URL`) đã được tách riêng ra file `.env` ở thư mục gốc (file này đã nằm trong `.gitignore` nên không bao giờ bị lộ lên Git; khi thành viên khác clone repo về chỉ cần copy từ [`.env.example`](../.env.example) sang `.env`).

Mở **PowerShell #1** tại thư mục gốc của dự án (`SolarGIS_DATN`) và chạy:

```powershell
# 1. Khởi chạy riêng 2 container nền tảng là PostGIS và Redis (nạp biến từ file .env)
docker compose --env-file .env -f infra/docker-compose.yml up -d postgis redis

# 2. Kiểm tra trạng thái container (đợi chữ "healthy")
docker ps
```

Khi container `solargis_postgis` khởi chạy lần đầu, nó sẽ **tự động thực thi theo thứ tự** 4 file SQL trong thư mục [infra/postgres/init/](../infra/postgres/init/):
1. [01_schema.sql](../infra/postgres/init/01_schema.sql): Tạo 7 bảng không gian (`EPSG:32649`), khóa nguyên `mvt_id BIGSERIAL` và chỉ mục R-Tree `GIST`.
2. [02_triggers.sql](../infra/postgres/init/02_triggers.sql): Tạo Trigger `trg_sync_module_health_after_inspection` (kiểm tra `MAX(flight_date)` và bắt đủ `INSERT / UPDATE / DELETE`).
3. [03_mvt_funcs.sql](../infra/postgres/init/03_mvt_funcs.sql): Tạo hàm `get_solar_modules_mvt(z, x, y, plant_id)` xuất Vector Tiles nhị phân (`ST_AsMVT`).
4. [04_seed_and_benchmark.sql](../infra/postgres/init/04_seed_and_benchmark.sql): Tạo sẵn danh mục 4 trang trại (`TN19`, `BIM2`, `TNDL`, `TT12`) và hàm sinh lưới mẫu `seed_synthetic_tn19_modules()`.

---

### Bước 2: Sinh 36.544 Tấm pin Mẫu của Thuận Nam 19 (hoặc Nạp file `.gpkg` thật) & Đo `EXPLAIN ANALYZE`

#### Trường hợp A: Chưa có file `.gpkg` từ TV1 (Chạy lưới mẫu 36.544 tấm pin Thuận Nam 19 ngay lập tức)
Chạy lệnh sau trên **PowerShell #1** để sinh 36.544 tấm pin của nhà máy Thuận Nam 19 (đúng tọa độ `EPSG:32649`, kích thước chuẩn $\Delta u = 1,13\text{ m}, \Delta v = 2,27\text{ m}$) và gán thử một số tấm pin bị lỗi `CoA 2` (vàng) và `CoA 3` (đỏ) để thấy rõ màu sắc trên bản đồ:

```powershell
# 1. Gọi hàm sinh 36.544 tấm pin chuẩn cho Thuận Nam 19
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "SELECT seed_synthetic_tn19_modules(36544); ANALYZE solar_modules;"

# 2. (Tùy chọn) Giả lập 1 đợt bay mới nhất và chèn thử lỗi nhiệt CoA 2 / CoA 3 để kiểm chứng Trigger tự động đổi màu tấm pin
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "
UPDATE solar_modules SET current_coa_class = 3, current_health_status = 'Bypass' WHERE mvt_id % 47 = 0;
UPDATE solar_modules SET current_coa_class = 2, current_health_status = 'SingleHotSpot' WHERE mvt_id % 23 = 0;
"
```

#### Trường hợp B: Khi đã có bộ file `.gpkg` hoàn chỉnh trong `data/gpkg/`
```powershell
# Nạp riêng nhà máy Thuận Nam 19 (thuannam19_completed.gpkg)
python infra/postgres/ingest_gpkg_to_postgis.py --plant TN19

# Hoặc nạp tự động trọn bộ cả 4 nhà máy (~147.065 tấm pin)
python infra/postgres/ingest_gpkg_to_postgis.py --all
```

#### Chạy lệnh khảo sát `EXPLAIN ANALYZE` (lấy số liệu cho Đầu việc 1.6):
```powershell
# Đo thời gian xuất 1 ô Vector Tile động ST_AsMVT (< 8 ms, < 30 KB)
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "EXPLAIN (ANALYZE, BUFFERS) SELECT OCTET_LENGTH(get_solar_modules_mvt(17, 104674, 61072, 1));"
```

---

### Bước 3: Khởi chạy Backend 100% Rust (`Axum` + `Tokio` + `SQLx`)
Backend Rust (`solar_backend`) đã được tích hợp sẵn bộ đọc tự động file `.env` ở thư mục gốc (`load_dotenv_file()`), nên bạn **không cần gõ tay mật khẩu trên PowerShell nữa**. Mở **PowerShell #2** tại thư mục gốc dự án, di chuyển vào thư mục Module 3 và chạy:

```powershell
cd modules\module3_digital_twin_app

# Biên dịch và khởi chạy server Rust Axum tại cổng 8080 (tự động đọc DATABASE_URL từ file .env)
cargo run --bin solar_backend
```

Khi thấy dòng log:
```text
INFO solar_backend: SolarGIS Rust Axum Backend listening on http://0.0.0.0:8080
```
Bạn có thể mở trình duyệt hoặc chạy `curl` để kiểm tra ngay các API:
- Kiểm tra kết nối PostGIS: `http://localhost:8080/api/health`
- Danh sách 4 trang trại: `http://localhost:8080/api/plants`
- Luồng Vector Tiles `.mvt`: `http://localhost:8080/api/tiles/1/17/104674/61072.mvt`

---

### Bước 4: Khởi chạy Giao diện WebAssembly 100% Rust (`Leptos CSR/WASM` + `Trunk` + `MapLibre GL JS` 60 FPS)
Mở **PowerShell #3** tại thư mục gốc dự án, di chuyển vào crate `solar_frontend` của Module 3:

```powershell
cd modules\module3_digital_twin_app\crates\solar_frontend

# Biên dịch sang wasm32-unknown-unknown và khởi chạy máy chủ Trunk Hot-Reload ở cổng 3000
trunk serve --port 3000
```

Sau khi `trunk` báo `serving static assets at -> http://127.0.0.1:3000`, hãy mở trình duyệt truy cập:
- **`http://localhost:3000`**

---

## 3. CÁC TÍNH NĂNG BẠN CÓ THỂ TƯƠNG TÁC NGAY TRÊN GIAO DIỆN WEB (`http://localhost:3000`)
1. **Kiểm tra trạng thái kết nối:** Ở góc trên thanh bên trái (Sidebar), Signal của `Leptos` sẽ báo màu xanh lá: **`Đã kết nối PostGIS & Rust Axum`**.
2. **Hiển thị 36.544 tấm pin ở 60 FPS qua Vector Tiles (`ST_AsMVT`):**
   - Cầu nối `wasm-bindgen` (`js/maplibre_bridge.js`) khởi tạo bản đồ `MapLibre GL JS` tự động phóng tới khu vực lưới pin của **Nhà máy Thuận Nam 19** (`center: [108.893, 11.439], zoom: 17.2`).
   - Các tấm pin khỏe mạnh hiển thị màu **Xanh lá (`CoA 1`)**, các tấm pin bất thường nhiệt hiển thị màu **Vàng cam (`CoA 2`)** và **Đỏ (`CoA 3`)** theo đúng chuẩn **IEC TS 62446-3:2017**.
3. **Bấm chọn từng tấm pin (Inspector Drawer):**
   - Click chuột vào bất kỳ ô đa giác tấm pin nào trên bản đồ, callback `Closure` gửi thẳng khóa nguyên `mvt_id` và thuộc tính `module_id` (ví dụ `tn19_block1_string4_00015`), `Row_ID`, `ID_Pin`, trạng thái lỗi và phân hạng `CoA 1 / 2 / 3` về Reactive Signal của `Leptos` mà không tốn chi phí Virtual DOM.
4. **Bộ lọc nhanh theo cấp độ bất thường (`Tất cả` / `CoA 2` / `CoA 3`):**
   - Bấm vào các nút lọc ở Sidebar để lọc mảng `Vec<f64>` ngay trên bộ nhớ tuyến tính WASM và chỉ hiển thị các tấm pin đang gặp sự cố nhiệt trên bản đồ.

---

## 4. CÁC LỆNH XỬ LÝ SỰ CỐ THƯỜNG GẶP (TROUBLESHOOTING)
- **Làm mới hoàn toàn CSDL PostGIS (khi bạn sửa file trong `infra/postgres/init/`):**
  ```powershell
  docker compose --env-file .env -f infra/docker-compose.yml down -v
  docker compose --env-file .env -f infra/docker-compose.yml up -d postgis redis
  ```
  *(Cờ `-v` sẽ xóa volume cũ để container PostGIS chạy lại các file `01_schema.sql` $\rightarrow$ `04_seed_and_benchmark.sql` từ đầu).*
- **Đổi cổng Proxy Backend nếu cổng `8080` bị chiếm:** Cập nhật mục `[[proxy]] backend = "http://localhost:8081/api/"` trong `Trunk.toml` trước khi chạy `trunk serve`.
