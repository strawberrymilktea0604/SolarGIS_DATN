# Hướng Dẫn Sử Dụng & Kịch Bản Demo Toàn Trình Bằng Docker (Từ Volume Trống)

**Dự án:** Hệ thống bản sao số và trí tuệ nhân tạo đa luồng trong giám sát, định vị khuyết tật nhà máy điện mặt trời từ dữ liệu UAV (`SolarGIS_DATN`)  
**Phạm vi tài liệu:** Hướng dẫn dựng mới hoàn toàn 5 container Docker trên máy chưa có volume (`postgis_data`, `redis_data`), nạp dữ liệu chuẩn V3 (`145.979` tấm pin), kiểm tra an toàn trước demo và **thao tác sử dụng chi tiết từng màn hình** tại `http://localhost`.

---

## 1. Kiến trúc 5 dịch vụ & Cổng truy cập

| Dịch vụ (`container_name`) | Vai trò | Cổng truy cập |
| :--- | :--- | :--- |
| **`frontend`** (`solargis_frontend`) | Cổng **NGINX Single-Origin** phục vụ giao diện `Leptos WASM` (`/`) và proxy `/api/*`, `/tiles/*.pmtiles`, `/data/crops/*` | **`http://localhost`** *(mặc định `FRONTEND_PORT=80`)* |
| **`backend`** (`solargis_backend`) | REST API & SSE `Rust Axum` + `SQLx` + biên dịch PDF `Typst` | `127.0.0.1:8080` *(chỉ nội bộ / loopback)* |
| **`postgis`** (`solargis_postgis`) | CSDL không gian `PostgreSQL 16 + PostGIS 3.4` (`EPSG:32649` & `3857`) | `127.0.0.1:5433` *(mặc định `POSTGRES_PORT=5433`)* |
| **`redis`** (`solargis_redis`) | Hàng đợi `Redis Queue` & kênh sự kiện `Pub/Sub` (`AOF` bật) | `127.0.0.1:6379` |
| **`worker`** (`solargis_ai_worker`) | Python AI Worker (`ONNX Runtime` + `DJI Thermal SDK libdirp.so`) | *(không mở cổng, lắng nghe Redis Queue)* |

> **Khác với chế độ phát triển cục bộ:** Khi chạy bằng Docker Compose đầy đủ, bạn **KHÔNG** cần mở `cargo run` hay `trunk serve` — mọi thao tác chỉ đi qua duy nhất địa chỉ **`http://localhost`**.

---

## 2. Bước 1 — Chuẩn bị & Kiểm tra điều kiện đầu vào

### 2.1. Yêu cầu trên máy
- **Docker Desktop** đang bật (cấp tối thiểu **6 GB RAM**; chế độ `REAL_AI` dùng `mem_limit` tối đa `3 GB` riêng cho `worker`).
- **Python 3.10+** (dùng để chạy script kiểm tra đồng bộ & script nạp 4 tệp `.gpkg` vào PostGIS).

### 2.2. Tạo tệp `.env` (nếu là máy mới clone)
```powershell
# Sao chép từ mẫu nếu chưa có .env
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```
Mở `.env` và kiểm tra tối thiểu các biến sau:
- `POSTGRES_USER=solargis`, `POSTGRES_DB=solargis_db`, `POSTGRES_PORT=5433`
- `POSTGRES_PASSWORD=<mật khẩu mạnh>` *(không nên để nguyên `CHANGE_ME_STRONG_PASSWORD`)*
- `REDIS_PASSWORD=<mật khẩu mạnh>` *(không để trống)*
- `FRONTEND_PORT=80` *(đổi thành `8088` nếu máy đang bận cổng 80)*
- `WORKER_MODE=REAL_AI` *(chạy mô hình ONNX + `libdirp.so` thật)* — hoặc đặt `WORKER_MODE=MOCK` nếu máy không có weights AI / cần demo siêu nhanh luồng SSE.
- `SOLARGIS_API_KEY=` *(để trống khi demo nội bộ không cần đăng nhập; điền chuỗi bí mật nếu muốn bật khóa API cho các thao tác tạo đợt bay / upload / duyệt QC).*

### 2.3. Kiểm tra đầy đủ dữ liệu nền (`.gpkg`, `.pmtiles`, weights, DJI SDK)
```powershell
python infra/check_sync_artifacts.py
```
Cần đảm bảo các thư mục sau có đủ tệp:
- **`data/gpkg/`**: `thuannam19_completed.gpkg` (`36.739`), `BIM2_completed.gpkg` (`21.418`), `thuannamduclong_completed.gpkg` (`50.825`), `thientan_completed.gpkg` (`36.997`).
- **`data/artifacts/`**: `tn19_ortho.pmtiles`, `bim2_ortho.pmtiles`, `tndl_ortho.pmtiles`, `tt12_ortho.pmtiles`.
- **`data/artifacts/weights/`**: trọng số `.onnx` cho AI 2A/2B *(bắt buộc nếu `WORKER_MODE=REAL_AI`)*.
- **`infra/dji_tsdk/linux/`**: `libdirp.so`, `libv_dirp.so`, `libv_girp.so`, `libv_iirp.so`, `libv_list.ini`.

---

## 3. Bước 2 — Khởi chạy Docker từ TRẮNG VOLUME

Mở PowerShell tại **thư mục gốc dự án (`SolarGIS_DATN`)**:

```powershell
# [CHỈ CHẠY NẾU MUỐN XÓA SẠCH VOLUME CŨ ĐỂ GIẢ LẬP MÁY MỚI TINH]
# CẢNH BÁO: cờ -v sẽ xóa toàn bộ dữ liệu PostGIS và Redis cũ!
docker compose --env-file .env -f infra/docker-compose.yml down -v

# Build ảnh và khởi chạy trọn bộ 5 dịch vụ
docker compose --env-file .env -f infra/docker-compose.yml up -d --build
```

> **Thời gian build lần đầu:** Khoảng **5–10 phút** (do biên dịch Rust Backend + Leptos WASM + cài thư viện Python cho Worker). Các lần sau khi không sửa Dockerfile/code sẽ lên trong vài giây.

Theo dõi cho tới khi `postgis`, `redis`, `backend`, `frontend` đều hiện **`(healthy)`** và `worker` hiện **`Up`**:
```powershell
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

### Chuyện gì xảy ra tự động khi `postgis` khởi tạo volume trống?
Thư mục `infra/postgres/init/` được gắn vào `/docker-entrypoint-initdb.d:ro`, nên PostgreSQL tự động chạy đúng thứ tự:
1. `01_schema.sql` — Tạo 7 bảng không gian (`EPSG:32649`), khóa `mvt_id BIGSERIAL`, chỉ mục `GIST` & `GIN pg_trgm`.
2. `02_triggers.sql` — Tạo 4 Trigger đồng bộ ngược trạng thái tấm pin (`MAX(flight_date)`, xóa `CASCADE`, hoàn tất đợt bay `0 lỗi`, đồng bộ `geom_3857`).
3. `03_mvt_funcs.sql` — Tạo hàm `get_solar_modules_mvt(z, x, y, plant_id)` xuất Vector Tiles `ST_AsMVT`.
4. `04_seed_and_benchmark.sql` — Tạo sẵn danh mục 4 nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`). *(Lúc này bảng `solar_modules` vẫn còn **0 tấm pin** — chuyển sang Bước 3 để nạp lưới thật!)*

---

## 4. Bước 3 — Nạp 4 tệp `.gpkg` thật (`145.979` tấm pin) vào PostGIS

```powershell
# Nạp toàn bộ 4 nhà máy từ data/gpkg/ (mặc định dùng UPSERT an toàn, không xóa lịch sử lỗi/QC)
python infra/postgres/ingest_gpkg_to_postgis.py --all
```

> **Mẹo an toàn:** Phiên bản mới của `ingest_gpkg_to_postgis.py` mặc định chạy `ON CONFLICT (module_id) DO UPDATE`, nên kể cả lỡ chạy lại trên DB đã có kết quả kiểm tra nhiệt cũng **không mất `module_inspection_logs`**. Chỉ truyền `--replace-existing` khi bạn cố tình muốn xóa trắng toàn bộ tấm pin & lịch sử của nhà máy đó.

### Đối chiếu số lượng sau khi nạp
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
Kết quả chuẩn cần khớp:
- `TN19`: **`36.739`** tấm
- `BIM2`: **`21.418`** tấm
- `TNDL`: **`50.825`** tấm
- `TT12`: **`36.997`** tấm
- **Tổng cộng:** **`145.979`** tấm pin.

---

## 5. Bước 4 — Kiểm tra nhanh (Sanity Check) trước khi mở giao diện Demo

Chạy 4 lệnh ngắn sau (mất ~5 giây) để chắc chắn hệ thống thông suốt và các chốt bảo mật đều hoạt động:

```powershell
# 1. Health check (phải thấy postgis_connected: true và redis_connected: true)
curl.exe -s http://localhost/api/health

# 2. Vector Tile thật tại TN19 mức zoom 18 (phải trả HTTP 200)
curl.exe -s -o NUL -w "MVT z=18 (TN19): %{http_code}`n" http://localhost/api/tiles/TN19/18/210335/122697.mvt

# 3. Kiểm chứng chặn tọa độ zoom ngoài biên 12..=22 (phải trả HTTP 400)
curl.exe -s -o NUL -w "MVT z=5 (ngoai bien): %{http_code}`n" http://localhost/api/tiles/TN19/5/0/0.mvt

# 4. Kiểm chứng NGINX chặn tải file ngoài .pmtiles/.webp trên /tiles/ (phải trả HTTP 404)
curl.exe -s -o NUL -w "Block .onnx tren /tiles/: %{http_code}`n" http://localhost/tiles/weights/module2/ai2b.onnx
```

*(Tùy chọn)* Kiểm tra log Worker đã sẵn sàng nghe hàng đợi:
```powershell
docker logs --tail 20 solargis_ai_worker
```
Phải thấy dòng `Đang lắng nghe hàng đợi Redis: queue:solargis:strip_inspection_jobs`.

---

## 6. Hướng dẫn sử dụng & Kịch bản Demo từng màn hình (`http://localhost`)

Mở trình duyệt Chrome / Edge (khuyến nghị phóng toàn màn hình `F11`) và truy cập **`http://localhost`**.

### 6.1. Làm quen Thanh lệnh trên cùng (`Top Command Bar`)
Từ trái sang phải:
1. **Logo `SolarGIS SCADA`**
2. **Dropdown chọn Nhà máy:** Chuyển nhanh giữa `TN19`, `BIM2`, `TNDL`, `TT12`.
3. **Dropdown chọn Đợt bay:** Mặc định là **`Hiện trạng mới nhất (MVT)`** (đọc trực tiếp trạng thái đồng bộ bởi Trigger PostGIS). Khi đã có chiến dịch bay, danh sách sẽ liệt kê từng đợt để đối sánh lịch sử.
4. **Ô tìm kiếm (`Ctrl+K`):** Gõ `module_id`, mã `block` hoặc `string` (VD: `tn19_block1` hoặc `00458`) → chọn kết quả để camera bay thẳng tới tấm pin và mở ngăn thông tin bên phải.
5. **Biểu tượng trạng thái PostGIS & Redis:** Phải hiện màu xanh (báo Online; nếu hiện **`Offline`** hãy kiểm tra container `backend`/`postgis`/`redis`).
6. **Nút biểu tượng chìa khóa (`SOLARGIS_API_KEY`):**
   - Nếu `.env` **để trống** `SOLARGIS_API_KEY`: bỏ qua, không cần nhập gì.
   - Nếu `.env` **có đặt** `SOLARGIS_API_KEY`: bấm vào → nhập đúng key → bấm **`Lưu`** (lưu tạm trong `sessionStorage` của tab trình duyệt để mở khóa các thao tác tạo đợt bay, upload ảnh và duyệt QC).
7. **Nút `Xuất PDF IEC`:** Mở hộp thoại xuất biên bản bảo trì chuẩn `IEC TS 62446-3` (PDF Typst & CSV O&M).
8. **Nút `Tạo đợt bay`:** Mở hộp thoại khởi tạo chiến dịch bay kiểm tra nhiệt UAV mới.

---

### 6.2. Màn hình 1 — Tab `Explorer` (Khám phá Bản sao số & Bộ lọc WebGL)
*Mục tiêu demo: Chứng minh tải bản đồ nền `.pmtiles` + phủ lớp Vector Tiles `ST_AsMVT` 60 FPS và bộ lọc WASM tuyến tính.*

1. Chuyển qua lại **4 nhà máy** (`TN19` → `BIM2` → `TNDL` → `TT12`): chỉ cho người xem phần **`Chỉ số nhà máy (V3)`** khớp đúng tổng số tấm pin, kèm số tấm vùng méo đã khôi phục bằng PCA.
2. Kéo/phóng bản đồ tới vùng biên đường ghép ảnh → điều chỉnh thanh trượt **`Độ mờ ảnh trực giao`** (mục `Ortho Recovery (Raster PMTiles)`) để thấy đa giác Vector Tiles phủ khít từng tấm pin trên ảnh nền trực giao.
3. Trong mục **`Phân hạng IEC TS 62446-3` (`WASM Linear`)**, bấm thử:
   - **`Tất cả module (CoA 1-3)`**
   - **`Chỉ hiển thị tấm lỗi (CoA 2+3)`**
   - Các mức lỗi chi tiết & **`4 Lớp lỗi hình thái nhiệt`**: `Hở mạch Module (OpenCircuit)`, `Lỗi Diode Bypass`, `Đa điểm quá nhiệt (Multi)`, `Điểm quá nhiệt đơn (Single)`.
4. Bấm vào 1 mục trong **`Phân vùng Block Inverter`** để camera tự zoom tới đúng Block đó.
5. *(Gợi ý khi DB chưa có đợt bay thật nào)*: Trong mục **`Nạp nhanh mẫu kiểm thử`**, bấm để tải mẫu lỗi thử nghiệm lên WebGL kiểm chứng tô màu `CoA 2/3` và lọc mảng `Vec<f64>` trong WASM.

---

### 6.3. Màn hình 2 — Tạo đợt bay mới (`Khởi tạo Đợt bay Kiểm tra Nhiệt UAV`)
1. Bấm nút **`Tạo đợt bay`** trên thanh lệnh trên cùng.
2. Điền thông tin (có thể giữ các giá trị mặc định hợp lý của máy bay khảo sát):
   - **Nhà máy điện mặt trời:** VD `TN19`
   - **Tên đợt bay:** hệ thống tự sinh hậu tố thời gian tránh trùng tên (có thể thêm chữ `DEMO`)
   - **Thiết bị Camera UAV:** chọn đúng cảm biến ảnh sắp tải lên (`DJI Zenmuse H20T (640x512 IR)` cho `TN19/TNDL/TT12` hoặc `DJI Mavic 2 Enterprise Adv.` cho `BIM2`)
   - **Độ cao bay thiết kế AGL (m):** VD `31` (hệ thống tự tính `GSD` nhiệt)
   - **4 tham số vật lý `DJI Thermal SDK`:**
     - `Độ phát xạ bề mặt kính`: `0.85`
     - `Nhiệt độ phản xạ bầu trời (°C)`: theo thực địa / mặc định
     - `Độ ẩm tương đối (%)`: `20–100`
     - `Bức xạ mặt trời G (W/m2)`: VD `845` ($\ge 600\text{ W/m}^2$ theo chuẩn `IEC TS 62446-3`)
     - `Nhiệt độ môi trường (°C)` & `Tốc độ gió bề mặt (m/s)`
3. Bấm **`Lưu đợt bay vào PostGIS`**. Đợt bay mới sẽ tự được chọn và tạo bản ghi thật trong bảng `flight_campaigns`.

---

### 6.4. Màn hình 3 — Tab `Pipeline` (Upload ảnh / Giả lập → AI Worker → SSE Realtime)
*Mục tiêu demo: Chứng minh đường ống bất đồng bộ 5 tầng (`Leptos WASM` → `Axum` → `Redis Queue` → `Python AI Worker` → `PostGIS Trigger` → `SSE đổi màu < 100 ms`).*

Trước khi bấm, bạn có thể mở thêm 1 cửa sổ PowerShell phụ để chiếu log Worker song song:
```powershell
docker logs -f solargis_ai_worker
```

Chọn **1 trong 2 cách chạy**:

- **Cách A — Demo thật (`WORKER_MODE=REAL_AI`):**
  1. Ở mục **`Upload Đa luồng (_W.JPG & _T.JPG)`**, để trống **`Mã dải bay`** để hệ thống tự sinh.
  2. Chọn các cặp ảnh thật cùng dải bay (gồm cả ảnh RGB `_W.JPG` và ảnh nhiệt bức xạ R-JPEG `_T.JPG`). *Lưu ý: giao diện tự chia lô 5–8 cặp ảnh/request để an toàn dưới trần 100 MB của Cloudflare.*
  3. Đảm bảo tích chọn **`Đẩy ngay vào Redis Queue Worker`**.
  4. Tích **`Dải bay cuối đợt (Dọn bóng ma CSDL)`** nếu đây là lô cuối cùng của đợt bay (để Trigger đối soát toàn nhà máy, đặc biệt với đợt 0 lỗi).
  5. Bấm tải lên → quan sát mục **`Tiến độ nhận SSE (/api/events/stream)`** và **`Nhật ký cập nhật thời gian thực`**.

- **Cách B — Demo nhanh (`WORKER_MODE=MOCK`):**
  1. Ở mục **`Kích hoạt luồng xử lý giả lập`**, chọn **`Số cặp ảnh (pairs)`** (VD: `10`) và **`Bức xạ G (W/m2)`** (VD: `845`).
  2. Bấm nút kích hoạt → chỉ sau tích tắc, các tấm pin lỗi sẽ tự đổi màu **Vàng (`CoA 2`) / Đỏ (`CoA 3`)** ngay trên bản đồ mà không cần tải lại trang.

**Điểm nhấn kiểm chứng bền vững dữ liệu (bắt buộc demo cho Hội đồng xem):**
- Sau khi thấy bản đồ đổi màu qua SSE, bấm **`F5`** tải lại toàn bộ trang trình duyệt.
- **Kết quả mong đợi:** Các tấm pin lỗi vẫn **giữ nguyên đúng màu** — chứng minh Trigger PostGIS đã đồng bộ ngược vào `solar_modules` và `tile_cache` trong RAM Rust Axum đã tự xóa đúng `plant_id`.

---

### 6.5. Màn hình 4 — Click tấm pin & Tab `Hàng đợi Hậu kiểm QC` (`CLO2`)
*Mục tiêu demo: Chứng minh cơ chế Human-in-the-Loop, minh chứng ảnh cắt song song và cập nhật đồng thời cả tấm cũ lẫn tấm mới khi kỹ sư sửa nhãn.*

1. Chuyển sang **Tab 3 (QC Queue)**.
2. Xem chỉ số ở mục **`Đánh giá AI & Chỉ tiêu CLO2`**: số ca đã xác nhận, chờ duyệt, tỉ lệ `PENDING_QC` và độ chính xác trực tuyến.
3. Tích **`Chỉ hiện ca chờ duyệt (PENDING_QC)`** và **`Tự nhảy sang ca PENDING_QC kế tiếp`**.
4. Bấm chọn 1 ca bất kỳ trong danh sách → camera bay tới đúng tấm pin và mở **ngăn bên phải (`Hồ sơ Module`)**:
   - Xem cặp **`Ảnh cắt song song (Dual-Crop)`** (RGB + Nhiệt Nadir).
   - Xem thông số **`Đo lường Radiometric & IEC`** ($\Delta T$ đo, $\Delta T_{\text{norm}}$ quy đổi về $1000\text{ W/m}^2$, cấp `CoA`).
   - Xem **`Độ tin cậy & Neo Dải bay`**.
5. Trong mục **`Phê duyệt Hậu kiểm QC`**, nhập **`Ghi chú kỹ sư O&M`** rồi demo 1 trong 3 thao tác:
   - **`Xác nhận`** (`HUMAN_CONFIRMED`)
   - **`Lưu gán lại`** (`HUMAN_CORRECTED` — nhập **`Module ID đúng cần gán lại`**, hệ thống tự trả tấm cũ về `NORMAL` và tô màu tấm mới!)
   - **`Bác bỏ`** (`QC_REJECTED` — tấm pin tự trả về `CoA 1` xanh lá ngay trên bản đồ).

---

### 6.6. Màn hình 5 — Đối sánh lịch sử (Chống *Ghost State*)
1. Click 1 tấm pin có lịch sử lỗi → ở mục **`Lịch sử kiểm tra nhiệt`**, bấm vào 1 đợt bay cũ hơn.
2. Quan sát bản đồ xóa sạch `feature-state` cũ (`removeFeatureState`) và chỉ tô đúng lỗi của đợt bay đang chọn.
3. Chuyển dropdown trên cùng về **`Hiện trạng mới nhất (MVT)`** → bản đồ khôi phục chính xác hiện trạng mới nhất, không bị sót màu "bóng ma".

---

### 6.7. Màn hình 6 — Xuất Biên bản bảo trì PDF & CSV chuẩn `IEC TS 62446-3`
1. Đảm bảo đang chọn đúng đợt bay cần xuất trên thanh trên cùng.
2. Bấm **`Xuất PDF IEC`** → mở hộp thoại **`Xuất Báo cáo Kiểm định Nhiệt IEC TS 62446-3`**.
3. Bấm tải báo cáo **PDF** (biên dịch trực tiếp bằng `Typst` trong `tokio::task::spawn_blocking`, không làm đứng luồng bản đồ `.mvt`).
4. Có thể bấm thêm **`Tải CSV O&M`** để tải bảng danh mục bảo trì chuẩn `UTF-8 BOM` mở thẳng bằng Excel tiếng Việt không lỗi font.
5. *(Tùy chọn cho nhánh Active Learning / `CLO3`)*: Mở tab trình duyệt truy cập:
   ```text
   http://localhost/api/campaigns/<campaign_id>/al_dataset_export?format=yolo
   ```
   để trình diễn vòng lặp xuất các ca `HUMAN_CONFIRMED`/`HUMAN_CORRECTED` sang nhãn huấn luyện YOLO-OBB.

---

### 6.8. Màn hình 7 — Tab 4 (`SLA Sandbox` & Kiểm thử UI)
- Thử bấm 4 nút **`4 Trạng thái Async UI (Test)`** (`Loaded`, `Loading Skeleton`, `Empty State`, `Error / Degraded`) để cho thấy khả năng xử lý trải nghiệm người dùng đầy đủ.
- Kéo thanh trượt **`Bức xạ thử nghiệm (G)`** để minh họa quy đổi chuẩn hóa nhiệt độ $\Delta T_{\text{norm}}$ theo `IEC TS 62446-3`.
- Theo dõi mục **`SLA Hiệu năng WebGL / WASM`** (độ trễ đồng bộ, cache HIT).

---

## 7. Quản trị, Chuyển chế độ `MOCK ↔ REAL_AI` & Dọn dẹp sau Demo

### Xem log thời gian thực của từng dịch vụ
```powershell
docker logs -f solargis_ai_worker
docker logs --tail 50 solargis_backend
docker logs --tail 50 solargis_frontend
```

### Đổi nhanh `WORKER_MODE` (`REAL_AI` ↔ `MOCK`)
1. Sửa dòng `WORKER_MODE=...` trong tệp `.env`.
2. Chạy riêng container `worker` để áp dụng (không cần build lại):
```powershell
docker compose --env-file .env -f infra/docker-compose.yml up -d worker
```

### Xóa riêng đợt bay Demo/Mock để đưa bản đồ về sạch xanh lá
*(Trigger `AFTER DELETE` trên `flight_campaigns` sẽ tự động hoàn trả các tấm pin bị đánh dấu về `NORMAL / CoA 1`.)*
```powershell
docker exec -it solargis_postgis psql -U solargis -d solargis_db -c "
DELETE FROM flight_campaigns WHERE campaign_name LIKE '%DEMO%' OR campaign_name LIKE 'Mock E2E%';
"
```
Sau đó bấm `Ctrl + Shift + R` trên trình duyệt (hoặc khởi động lại `backend` nếu muốn xóa sạch cache RAM ngay lập tức).

### Tắt hệ thống sau buổi Demo
```powershell
# Tắt an toàn NHƯNG GIỮ LẠI dữ liệu DB & Redis cho lần mở sau
docker compose --env-file .env -f infra/docker-compose.yml down

# Tắt VÀ XÓA SẠCH volume (chỉ dùng khi muốn reset toàn bộ về trắng)
# docker compose --env-file .env -f infra/docker-compose.yml down -v
```

---

## 8. Xử lý sự cố thường gặp (Troubleshooting)

| Hiện tượng | Nguyên nhân phổ biến | Cách khắc phục |
| :--- | :--- | :--- |
| **`frontend` báo lỗi trùng cổng `80`** | Máy đang chạy IIS / Apache / NGINX khác ở cổng 80 | Đổi `FRONTEND_PORT=8088` trong `.env`, chạy lại `up -d frontend`, mở `http://localhost:8088`. |
| **Bản đồ trống (không hiện tấm pin)** | Chưa nạp `.gpkg` sau khi khởi tạo volume mới | Chạy `python infra/postgres/ingest_gpkg_to_postgis.py --all`, rồi nhấn `Ctrl + Shift + R`. |
| **Không thấy ảnh nền trực giao `.pmtiles`** | Thiếu tệp trong `data/artifacts/` hoặc sai tên | Kiểm tra bằng `python infra/check_sync_artifacts.py`. |
| **Upload / Tạo đợt bay / Duyệt QC báo `401 Unauthorized`** | Trong `.env` có đặt `SOLARGIS_API_KEY` nhưng chưa nhập trên UI | Bấm biểu tượng chìa khóa trên thanh trên cùng → dán đúng key → bấm **`Lưu`**. |
| **`worker` dừng hoặc báo thiếu weights** | Đang để `WORKER_MODE=REAL_AI` nhưng chưa chép `.onnx` | Chép đủ weights vào `data/artifacts/weights/`, hoặc đổi tạm `WORKER_MODE=MOCK` để test luồng. |
| **Lỗi kết nối DB/Redis trong container** | Mật khẩu trong `.env` chứa ký tự đặc biệt URL (`@`, `#`, `?`, `:`) | Dùng mật khẩu chỉ gồm chữ, số và `-` / `_`, rồi chạy `down -v` → `up -d`. |
| **Sửa file `.sql` trong `infra/postgres/init/` nhưng không thấy thay đổi** | PostgreSQL chỉ chạy `init/*.sql` đúng 1 lần khi volume trống | Chạy `down -v`, `up -d`, sau đó nạp lại `.gpkg`. |

---

## 9. Checklist 5 phút trước giờ bảo vệ Hội đồng
- [ ] `docker ps` thấy `postgis`, `redis`, `backend`, `frontend` đều `(healthy)` và `worker` đang `Up`.
- [ ] `http://localhost/api/health` trả `postgis_connected: true`, `redis_connected: true`.
- [ ] Tổng số tấm pin trong PostGIS đủ **`145.979`**.
- [ ] Mở sẵn trình duyệt ở `http://localhost`, kiểm tra 4 nhà máy tải mượt `.pmtiles` + `.mvt`.
- [ ] Chuẩn bị sẵn 1 thư mục gồm **5–8 cặp ảnh mẫu `_W.JPG` + `_T.JPG`** cùng dải bay để demo Upload thật không tốn thời gian tìm file.
- [ ] Chuẩn bị sẵn **video quay màn hình demo dự phòng** (phòng sự cố máy chiếu/mạng).
