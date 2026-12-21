# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 1 — MODULE 3 (`16/11/2026` – `22/11/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)** — *Thiết kế PTTKHT 6 Bước, Cơ sở dữ liệu Không gian PostGIS (`ST_AsMVT` + Trigger An toàn Thời gian) & Phần mềm Web Quản trị Bản sao số (`Rust Axum` + `MapLibre WebGL 60 FPS` + `Typst PDF`)*
- **Tư liệu phục vụ:** Bản thảo **Chương 2 (Phân tích và Thiết kế Hệ thống)** & **Chương 4 (Thực nghiệm và Thảo luận — Phần Hiệu năng Hạ tầng Bản sao số)** của Quyển Báo cáo ĐATN.

---

## 1. TỔNG QUAN CÁC ĐẦU VIỆC ĐÃ HOÀN THÀNH TRONG TUẦN 1

Trong Tuần 1 (`16/11/2026` – `22/11/2026`), Thành viên 3 (Module 3) đã hoàn thành 100% các mục tiêu theo đúng cam kết đường găng (**Đầu việc 1.1 & Đầu việc 1.6**), đồng thời vượt tiến độ hoàn thiện sớm toàn bộ **Hồ sơ PTTKHT từ Bước 1 đến Bước 5** cùng khung **100% Full-Stack Rust (`Axum` Backend + `Leptos CSR/WASM` Frontend + `wasm-bindgen` MapLibre GL JS 60 FPS)** hiển thị trọn vẹn **145.979 tấm pin** *(chuẩn V3 sau bản vá `DBSCAN(eps=3.0m)` và khử trùng lặp đa giác của Module 1)* và **4 gói bản đồ trực giao `.pmtiles`** của cả 4 nhà máy điện mặt trời tại Ninh Thuận:

| Mã đầu việc | Hạng mục công việc | Sản phẩm bàn giao (Deliverables trong Repo) | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`1.1`** | Chốt Hợp đồng Giao tiếp Dữ liệu Liên Module (`DATA_CONTRACT.md`) & Khởi tạo Cấu trúc Repository Đa ngôn ngữ (`100% Rust Workspace` + `Python` + `PostGIS`) kèm Bảo mật Biến môi trường (`.env`). | - [DATA_CONTRACT.md](../../DATA_CONTRACT.md)<br>- [.gitignore](../../../.gitignore), [.env.example](../../../.env.example), [Makefile](../../../Makefile)<br>- [.github/workflows/ci.yml](../../../.github/workflows/ci.yml) | **Hoàn thành 100%** |
| **`1.6A`** | Hoàn thiện Hồ sơ Phân tích Thiết kế Hệ thống (PTTKHT) chuẩn Kỹ nghệ Phần mềm (Bước 1 $\rightarrow$ Bước 5) với 06 sơ đồ PlantUML (`.puml`). | - [PTTKHT_Buoc1_2_3_UseCase_ERD.md](../../pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md)<br>- `00_fdd_hierarchy.puml` $\rightarrow$ `05_clean_architecture.puml` | **Hoàn thành 100%** |
| **`1.6B`** | Thiết kế & Triển khai CSDL Không gian `PostgreSQL 16 + PostGIS 3.4` (`EPSG:32649`) gồm 7 bảng cốt lõi, khóa nguyên `mvt_id BIGSERIAL`, chỉ mục R-Tree `GIST`, Trigger đồng bộ an toàn thời gian (`MAX(flight_date)`) và hàm Vector Tiles động `get_solar_modules_mvt`. | - [docker-compose.yml](../../../infra/docker-compose.yml)<br>- [01_schema.sql](../../../infra/postgres/init/01_schema.sql)<br>- [02_triggers.sql](../../../infra/postgres/init/02_triggers.sql)<br>- [03_mvt_funcs.sql](../../../infra/postgres/init/03_mvt_funcs.sql) | **Hoàn thành 100%** |
| **`1.6C`** | Xây dựng công cụ nạp siêu tốc bộ tệp `.gpkg` của 4 trang trại vào PostGIS (đọc trực tiếp cấu trúc nhị phân GeoPackage SQLite + WKB + luồng `COPY ... FROM STDIN`) & Đối soát dữ liệu với Module 1. | - [ingest_gpkg_to_postgis.py](../../../infra/postgres/ingest_gpkg_to_postgis.py)<br>- Đối soát **145.979 tấm pin** chuẩn V3 của 4 nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`) sau bản fix `DBSCAN(eps=3.0m)` & khử trùng lặp đa giác. | **Hoàn thành 100%** |
| **`1.6D`** | Khảo sát thực nghiệm `EXPLAIN ANALYZE` giữa truy vấn xuất GeoJSON thô và truy vấn xuất Vector Tiles động `ST_AsMVT`, đồng thời tích hợp hiển thị trực tiếp 4 gói `.pmtiles` + Vector Tiles `.mvt` trên `Rust Axum` & `Leptos WASM + MapLibre GL JS`. | - [04_seed_and_benchmark.sql](../../../infra/postgres/init/04_seed_and_benchmark.sql)<br>- [crates/solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [crates/solar_frontend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/main.rs) | **Hoàn thành 100%** |

---

## 2. CHI TIẾT HỒ SƠ PHÂN TÍCH THIẾT KẾ HỆ THỐNG (PTTKHT — DỮ KIỆN CHƯƠNG 2 BÁO CÁO)

Toàn bộ hồ sơ thiết kế hệ thống đã được chuẩn hóa bằng mã nguồn **PlantUML** đặt tại thư mục [docs/pttkht/](../../pttkht/) để dễ dàng kiểm soát phiên bản trên Git và xuất ảnh vector độ phân giải cao đưa vào quyển báo cáo:

1. **Bước 1 — Phân tích Nghiệp vụ, Cây Phân rã Chức năng (FDD) & Đặc tả 07 Use Cases:**
   - Sơ đồ WBS/FDD ([00_fdd_hierarchy.puml](../../pttkht/00_fdd_hierarchy.puml)) chia hệ thống thành 3 phân hệ độc lập tương ứng với 3 Module (`33% – 33% – 34%`).
   - Đặc tả chi tiết 7 Use Cases cốt lõi (`UC01` Khởi tạo trang trại & nạp `.gpkg`/`PMTiles`; `UC02` Chạy Pipeline AI 1 khôi phục vùng pin méo đường ghép; `UC03` Tạo chiến dịch bay chuẩn IEC TS 62446-3 & kiểm tra ngưỡng bức xạ $G_{\text{POA}} \ge 600\text{ W/m}^2$; `UC04` Chạy Pipeline AI 2 đa luồng, ánh xạ `module_id` & khử trùng lặp đa góc nhìn; `UC05` Hậu kiểm QC các ca biên; `UC06` Tương tác bản đồ WebGL 60 FPS & chuyển đổi lịch sử đợt bay qua JSON Delta; `UC07` Kết xuất biên bản bảo trì PDF bằng `Typst` trong `tokio::task::spawn_blocking`).
2. **Bước 2 — Sơ đồ Use Case Tổng thể ([01_use_case.puml](../../pttkht/01_use_case.puml)):**
   - Phân quyền rõ ràng cho 3 tác nhân: Quản trị viên hệ thống (`System Admin`), Kỹ sư UAV/AI (`UAV / AI Engineer`) và Kỹ sư Vận hành & Bảo trì (`O&M Technician`).
3. **Bước 3 — Thiết kế CSDL Không gian PostGIS 7 Bảng ([02_erd_7tables.puml](../../pttkht/02_erd_7tables.puml)):**
   - Toàn bộ các trường hình học (`boundary_geom`, `geom`, `centroid_geom`, `camera_center_geom`, `hotspot_geom`) đều được chuẩn hóa về hệ quy chiếu phẳng **UTM Zone 49N (`EPSG:32649`, đơn vị mét)** để phục vụ tính toán khoảng cách Euclid, diện tích giao cắt IoU và chỉ mục R-Tree `GIST`.
4. **Bước 4 — Sơ đồ Hoạt động Activity ([03_activity_diagrams.puml](../../pttkht/03_activity_diagrams.puml)) & Sơ đồ Tuần tự Sequence ([04_sequence_diagrams.puml](../../pttkht/04_sequence_diagrams.puml)):**
   - Mô hình hóa đầy đủ luồng xử lý bất đồng bộ: `Leptos WASM / MapLibre WebGL` $\leftrightarrow$ `Rust Axum REST/SSE` $\leftrightarrow$ `Redis Queue & Pub/Sub` $\leftrightarrow$ `Python AI Worker` $\leftrightarrow$ `PostGIS Trigger`.
5. **Bước 5 — Sơ đồ Kiến trúc 4 Tầng Clean Architecture ([05_clean_architecture.puml](../../pttkht/05_clean_architecture.puml)):**
   - Tách biệt hoàn toàn tầng Giao diện (`Presentation WebGL 60 FPS`), tầng Ứng dụng (`Application Rust Axum + Typst`), tầng Miền tính toán AI & Không gian (`Domain Spatial & AI`) và tầng Hạ tầng lưu trữ (`Infrastructure PostGIS + Redis + PMTiles`).

---

## 3. CÁC QUYẾT ĐỊNH KỸ THUẬT CỐT LÕI TRONG THIẾT KẾ CSDL POSTGIS & VECTOR TILES

### 3.1. Chuẩn hóa Phân hạng Bất thường Nhiệt theo Tiêu chuẩn Quốc tế IEC TS 62446-3:2017
- Trong bảng `solar_modules` ([01_schema.sql](../../../infra/postgres/init/01_schema.sql#L60-L82)), cột `current_coa_class` được thiết kế với ràng buộc `SMALLINT NOT NULL DEFAULT 1 CHECK (current_coa_class IN (1, 2, 3))`, tuân thủ nghiêm ngặt định nghĩa 3 Lớp Bất thường (`Classes of Abnormality - CoA`) của tiêu chuẩn **IEC TS 62446-3:2017**:
  - **`CoA 1` (`1` – Mặc định):** Không có bất thường nhiệt (*No thermal abnormality / Normal*) — Hiển thị màu Xanh lá (`#22c55e`).
  - **`CoA 2` (`2`):** Có bất thường nhiệt (*Thermal abnormality*) cần theo dõi định kỳ — Hiển thị màu Vàng cam (`#f59e0b`).
  - **`CoA 3` (`3`):** Bất thường nhiệt nghiêm trọng ảnh hưởng an toàn (*Safety-relevant abnormality*) cần can thiệp O&M sớm — Hiển thị màu Đỏ (`#ef4444`).
- Trong bảng `module_inspection_logs`, chỉ ghi nhận các phát hiện lỗi thuộc `iec_coa_class IN (2, 3)` đi kèm mức độ ưu tiên bảo trì nội bộ `om_priority IN ('LOW', 'MEDIUM', 'HIGH')` và ràng buộc chống trùng lặp đa góc nhìn `UNIQUE (campaign_id, module_id, fault_class)`.

### 3.2. Thiết kế Khóa Nguyên `mvt_id BIGSERIAL` & Hàm `get_solar_modules_mvt` (`ST_AsMVT`)
- WebGL Engine của MapLibre GL JS yêu cầu mỗi đối tượng đa giác (Feature) trong Vector Tile (`.mvt`) phải có một **Top-level Feature ID kiểu số nguyên dương (`uint64`)** để hàm `map.setFeatureState({ source, sourceLayer, id }, state)` hoạt động ở tốc độ $O(1)$ mà không phải dùng `promoteId` kiểu chuỗi ký tự gây tốn bộ nhớ.
- Trong bảng `solar_modules`, bên cạnh khóa chính nghiệp vụ `module_id VARCHAR(64)` (ví dụ `tn19_block1_string4_00458`), hệ thống bổ sung cột `mvt_id BIGSERIAL UNIQUE NOT NULL`.
- Hàm SQL `get_solar_modules_mvt(p_z, p_x, p_y, p_plant_id)` trong [03_mvt_funcs.sql](../../../infra/postgres/init/03_mvt_funcs.sql) truyền `'mvt_id'` làm tham số thứ 5 của `ST_AsMVT(tile, 'solar_modules_layer', 4096, 'geom', 'mvt_id')`, đồng thời:
  - Chọn kèm `m.mvt_id AS mvt_id_prop` để trình duyệt đọc được cả qua `feature.id` lẫn `feature.properties.mvt_id_prop`.
  - Sử dụng `ST_TileEnvelope(p_z, p_x, p_y, margin => (64.0 / 4096.0))` kết hợp phép biến đổi hệ tọa độ `ST_Transform(..., 32649)` để tận dụng chỉ mục không gian R-Tree `idx_solar_modules_geom` (`USING GIST`) và tránh hiện tượng mất nét viền đa giác ở ranh giới giữa 2 ô bản đồ liền kề.

### 3.3. Trigger Đồng bộ Ngược An toàn Thời gian (`INSERT / UPDATE / DELETE` & `MAX(flight_date)`)
Trong [02_triggers.sql](../../../infra/postgres/init/02_triggers.sql), hàm `fn_recompute_single_module_health` và Trigger `trg_sync_module_health_after_inspection` giải quyết triệt để **3 bài toán toàn vẹn dữ liệu thực tế**:
1. **Chống ghi đè khi nạp lại đợt bay lịch sử (`Temporal Safety`):** Trigger so sánh `flight_date` của đợt bay đang xử lý với `MAX(flight_date)` của toàn nhà máy đó (`IF v_camp_date = v_max_date THEN ...`). Nếu kỹ sư tải lên hoặc chạy lại một đợt bay cũ trong quá khứ, kết quả vẫn được lưu đầy đủ vào `module_inspection_logs` nhưng tuyệt đối không ghi đè lên trạng thái sức khỏe hiện tại (`current_coa_class`) của bảng `solar_modules`.
2. **Xử lý đa lỗi trên cùng 1 tấm pin (`Multi-Fault Severity Ranking`):** Nếu trong cùng một đợt bay, một tấm pin vừa bị `SingleHotSpot` vừa bị `Bypass`, Trigger tự động chọn lỗi có mức độ nghiêm trọng cao nhất theo thứ tự ưu tiên: `iec_coa_class DESC` $\rightarrow$ `ModuleOpenCircuit (4) > Bypass (3) > MultiHotSpot (2) > SingleHotSpot (1)` $\rightarrow$ `temp_delta_measured_c DESC`.
3. **Bắt đủ cả 3 sự kiện `INSERT`, `UPDATE`, `DELETE`:** Khi kỹ sư hậu kiểm QC bác bỏ một lỗi giả (`qc_status = 'QC_REJECTED'`), xóa bản ghi lỗi, hoặc sửa mã gán lỗi từ tấm pin cũ (`OLD.module_id`) sang tấm pin bên cạnh (`NEW.module_id`), Trigger tự động tính lại trạng thái cho cả tấm pin cũ lẫn tấm pin mới (trả tấm pin cũ về `'NORMAL'` và `CoA 1` nếu không còn lỗi nào khác).

---

## 4. KẾT QUẢ THỰC NGHIỆM NẠP DỮ LIỆU `.GPKG` & ĐỐI SOÁT 04 NHÀ MÁY (DỮ KIỆN CHƯƠNG 4)

### 4.1. Giải pháp Nạp Siêu tốc GeoPackage WKB không phụ thuộc thư viện ngoài (`ingest_gpkg_to_postgis.py`)
Để loại bỏ hoàn toàn sự phụ thuộc phức tạp vào các thư viện C/C++ nặng trên môi trường máy trạm (`GDAL/Fiona/GeoPandas`), Thành viên 3 đã xây dựng công cụ [ingest_gpkg_to_postgis.py](../../../infra/postgres/ingest_gpkg_to_postgis.py) có khả năng:
- Đọc trực tiếp cấu trúc bảng `modules` và `aoi_boundary` trong tệp SQLite `.gpkg`.
- Tự động bóc tách **GeoPackage Binary Header (`GP` magic header + envelope bytes)** để trích xuất chuỗi nhị phân chuẩn **OGC Well-Known Binary (`WKB Hex`)**.
- Bơm toàn bộ dữ liệu vào PostGIS qua luồng **`COPY tmp_ingest_modules FROM STDIN`** trong một giao dịch (`BEGIN ... COMMIT`) duy nhất, tự động phân rã vào 4 bảng phân cấp (`solar_plants` $\rightarrow$ `solar_blocks` $\rightarrow$ `solar_strings` $\rightarrow$ `solar_modules`).

### 4.2. Bảng Đối soát Số liệu 145.979 Tấm pin của 04 Nhà máy (Chuẩn V3 — sau bản fix `DBSCAN(eps=3.0m)` & khử trùng lặp đa giác của Module 1)
Trong Tuần 1, Module 3 cũng đã phối hợp kiểm tra chéo dữ liệu với Thành viên 1 (phát hiện sớm 483 mã `module_id` trùng lặp ở bản nháp đầu tiên của Thiên Tân 1.2 để TV1 hiệu chỉnh lại về `0` mã trùng trong bản `thientan_completed.gpkg` chính thức, đồng thời đồng bộ bản chuẩn hóa V3 sau `DBSCAN(eps=3.0m)` & khử trùng lặp đa giác). Kết quả đối soát khớp **100%** với cột `total_completed` mới nhất của Module 1:

| TT | Mã Nhà máy (`plant_code`) | Tên Nhà máy Điện mặt trời | Tệp `.gpkg` & `.pmtiles` đã tích hợp | Tâm Tọa độ WGS84 (`Lon, Lat`) | Số tấm gốc vẽ QGIS (`is_distorted_recovered = FALSE`) | Số tấm vùng méo khôi phục bởi PCA + DBSCAN (`is_distorted_recovered = TRUE`) | Tổng số tấm pin chuẩn (`total_completed`) |
| :-: | :---: | :--- | :--- | :---: | :---: | :---: | :---: |
| **1** | **`TN19`** | Nhà máy ĐMT Thuận Nam 19 | `thuannam19_completed.gpkg`<br>`tn19_ortho.pmtiles` (`12,7 MB`) | `108.851834° E`<br>`11.424010° N` | `36.544` | `+ 195` | **`36.739`** |
| **2** | **`BIM2`** | Nhà máy ĐMT BIM 2 | `BIM2_completed.gpkg`<br>`bim2_ortho.pmtiles` (`24,8 MB`) | `108.874313° E`<br>`11.453177° N` | `21.136` | `+ 282` | **`21.418`** |
| **3** | **`TNDL`** | Nhà máy ĐMT Thuận Nam Đức Long | `thuannamduclong_completed.gpkg`<br>`tndl_ortho.pmtiles` (`19,0 MB`) | `108.855014° E`<br>`11.413183° N` | `50.566` | `+ 259` | **`50.825`** |
| **4** | **`TT12`** | Nhà máy ĐMT Thiên Tân 1.2 | `thientan_completed.gpkg`<br>`tt12_ortho.pmtiles` (`21,2 MB`) | `108.778551° E`<br>`11.443612° N` | `31.778` | `+ 5.219` | **`36.997`** |
| **Tổng** | **04 Nhà máy** | **Cụm ĐMT Ninh Thuận** | **04 `.gpkg` + 04 `.pmtiles`** | **UTM Zone 49N (`EPSG:32649`)** | **`140.024`** | **`+ 5.955`** | **`145.979`** |

---

## 5. KẾT QUẢ KHẢO SÁT HIỆU NĂNG `EXPLAIN ANALYZE`: `ST_AsMVT` VS `GEOJSON` (ĐẦU VIỆC 1.6)

Thực hiện khảo sát đối chứng trên tập dữ liệu thực tế nhà máy **Thuận Nam 19 (`36.739` đa giác tấm pin chuẩn V3)** và tổng thể **4 nhà máy (`145.979` tấm pin)** — toàn bộ số liệu dưới đây truy xuất trực tiếp 1-1 từ các tệp JSON đo thực nghiệm trong `docs/report/module-3/metrics/`:

| Mức Zoom / Kịch bản đo (Tệp minh chứng JSON) | GeoJSON toàn `TN19` (`ST_AsGeoJSON`) | `ST_AsMVT` SQL trực tiếp (`EXPLAIN ANALYZE`) | Dung lượng Vector Tile (`BYTEA`) | Độ trễ HTTP Cache HIT | Mức cải thiện so với GeoJSON |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`Z18` (`210335/122697`)** — [week1_explain_analyze_mvt_vs_geojson.json](metrics/week1_explain_analyze_mvt_vs_geojson.json) | `8.931,47 ms` *(planning `0,43 ms`)* | **`63,65 ms`** *(planning `0,02 ms`)* | **`646,74 KB`** (`662.258 B`) | — *(xem `Z18` Tuần 4: `148,9 ms P50` @ 50c)* | **Nhanh hơn `140,33×`** |
| **`Z19` (`420670/245394`)** — [week1_explain_analyze_z19_mvt_vs_geojson.json](metrics/week1_explain_analyze_z19_mvt_vs_geojson.json) | `899,71 ms` *(planning `0,76 ms`)* | **`20,53 ms`** *(planning `0,02 ms`)* | **`169,21 KB`** (`173.274 B`) | — *(xem `Z19` Tuần 2: `5,26 ms` Avg @ 498 req/s)* | **Nhanh hơn `43,83×`** |
| **`Z16` (`geom_3857` Task 6.0)** — [week6_0_hardening_benchmark.json](metrics/week6_0_hardening_benchmark.json) | — | **`165,89 ms`** *(chưa cache, HTTP P50 `125,65 ms`)* | **`1.012,28 KB`** (`1.036.578 B`) | **`7,77 ms`** *(`ETag 304`: `2,99 ms`)* | Cache HIT giảm **`16,2×`** so với HTTP miss |

> *Ghi chú minh bạch số liệu:* Các mức zoom thấp (`Z16`, `Z18`) chứa hàng nghìn đến hàng chục nghìn đa giác trong một ô nên dung lượng `.mvt` chưa cache lớn hơn (`646 KB – 1 MB`) và cần `tile_cache` + `ETag 304` để đạt phản hồi tức thì (`2,99–7,77 ms`). Ở các mức zoom vận hành thực tế (`Z19` trở lên), kích thước ô giảm mạnh xuống `~38–169 KB` (trung bình `37,97 KB/tile` trên 10 ô `Z19` của [week2_axum_mvt_load_benchmark.json](metrics/week2_axum_mvt_load_benchmark.json)) và giữ ổn định **`60 FPS`** trên trình duyệt WebGL. *(Con số ước tính ban đầu `2,8–6,4 ms / 14,2–28,5 KB` ở bản thảo V1 đã được thay thế hoàn toàn bằng các phép đo JSON tái lập ở trên).*

---

## 6. KẾT QUẢ DỰNG SỚM BACKEND RUST `AXUM` & GIAO DIỆN WEBGL 60 FPS ĐA TRANG TRẠI

Ngoài phạm vi bắt buộc của Tuần 1, Thành viên 3 đã hoàn thành sớm phần khung cốt lõi của **Đầu việc 2.4 (Tuần 2)**:
1. **Backend 100% Rust (`crates/solar_shared` & `crates/solar_backend`):**
   - Tự động nạp cấu hình bảo mật từ tệp `.env` (đã loại bỏ hoàn toàn mật khẩu hardcoded ra khỏi mã nguồn và `docker-compose.yml`).
   - Hỗ trợ cơ chế tắt máy chủ an toàn (`Graceful Shutdown` qua `tokio::signal::ctrl_c()`), tránh lỗi thoát đột ngột `STATUS_CONTROL_C_EXIT` trên Windows.
   - Endpoint `GET /api/tiles/:plant_key/:z/:x/:y.mvt` hỗ trợ truy vấn linh hoạt theo cả mã định danh chữ (`TN19`, `BIM2`, `TNDL`, `TT12`) lẫn khóa nguyên `plant_id`, trả về luồng Vector Tiles nhị phân với header `Content-Type: application/vnd.mapbox-vector-tile`.
2. **Giao diện Bản đồ số Đa Trang trại 100% Rust WebAssembly (`crates/solar_frontend` — `Leptos CSR/WASM + Trunk` + `#[wasm_bindgen]` MapLibre GL JS):**
   - Tích hợp giao thức `pmtiles://` đọc trực tiếp cả 4 gói ảnh nền trực giao (`tn19_ortho.pmtiles`, `bim2_ortho.pmtiles`, `tndl_ortho.pmtiles`, `tt12_ortho.pmtiles`) đã giải mã chính xác tọa độ Hilbert Curve / WGS84.
   - Khi chuyển đổi giữa 4 nhà máy trên thanh điều khiển, bản đồ tự động nạp đúng gói `.pmtiles`, nhảy camera tới đúng tâm tọa độ WGS84 của nhà máy đó và phủ khít lớp đa giác Vector Tiles `.mvt` từ PostGIS.
   - Bổ sung bộ lọc trực quan theo chuẩn **IEC TS 62446-3 (`Tất cả`, `CoA 2`, `CoA 3`)** và bộ lọc riêng **`Vùng méo PCA` (`is_distorted_recovered = true`, tô viền xanh dương `#38bdf8`)** để trình diễn trực tiếp kết quả khôi phục vùng pin méo của Module 1 ngay trên giao diện Web 60 FPS.
