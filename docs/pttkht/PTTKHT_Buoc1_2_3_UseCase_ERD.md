# HỒ SƠ PHÂN TÍCH THIẾT KẾ HỆ THỐNG (PTTKHT) — BƯỚC 1 ĐẾN BƯỚC 5 (BẢN CHUẨN HÓA V6.3)
**Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162`)  
**Thành viên phụ trách chính:** Thành viên 3 (Module 3 — Thiết kế PTTKHT 6 Bước, CSDL PostGIS & Phần mềm Web Quản trị Bản sao số 100% Full-Stack Rust: `Axum` + `Leptos WASM` + `MapLibre WebGL`)

---

## DANH MỤC 06 SƠ ĐỒ PLANTUML / DBML & ẢNH KẾT XUẤT TRONG THƯ MỤC `docs/pttkht/`
1. **Bước 1 (Phân rã chức năng FDD):** [00_fdd_hierarchy.puml](./00_fdd_hierarchy.puml) | Ảnh: [00_fdd_hierarchy.png](./images/00_fdd_hierarchy.png)
2. **Bước 2 (Sơ đồ Use Case tổng thể):** [01_use_case.puml](./01_use_case.puml) | Ảnh: [01_use_case.png](./images/01_use_case.png)
3. **Bước 3 (Sơ đồ ERD 7 Bảng PostGIS + Trigger An toàn Thời gian):** [02_erd_7tables.puml](./02_erd_7tables.puml) | DBML: [02_erd_7tables.txt](./02_erd_7tables.txt) | Ảnh: [02_erd_7tables.png](./images/02_erd_7tables.png)
4. **Bước 4A (Sơ đồ Hoạt động Activity Diagram Toàn trình):** [03_activity_diagrams.puml](./03_activity_diagrams.puml) | Ảnh: [03_activity_diagrams.png](./images/03_activity_diagrams.png)
5. **Bước 4B (Sơ đồ Tuần tự Sequence Diagram Bất đồng bộ & Lịch sử Không Bóng ma):** [04_sequence_diagrams.puml](./04_sequence_diagrams.puml) | Ảnh: [04_sequence_diagrams.png](./images/04_sequence_diagrams.png)
6. **Bước 5 (Sơ đồ Kiến trúc 4 Tầng Clean Architecture & Docker):** [05_clean_architecture.puml](./05_clean_architecture.puml) | Ảnh: [05_clean_architecture.png](./images/05_clean_architecture.png)

---

## 1. BƯỚC 1: PHÂN TÍCH NGHIỆP VỤ, PHÂN RÃ CHỨC NĂNG (FDD) & ĐẶC TẢ 07 USE CASES CỐT LÕI

### 1.1. Xác định Tác nhân (Actors)
| Mã Tác nhân | Tên Tác nhân | Vai trò & Trách nhiệm trong Hệ thống |
| :--- | :--- | :--- |
| **`ACT-01`** | **Quản trị viên Hệ thống (`System Admin`)** | Khởi tạo danh mục nhà máy điện mặt trời (`TN19`, `BIM2`, `TNDL`, `TT12`), nạp bộ tệp lưới chuẩn `.gpkg` và gói bản đồ trực giao `.pmtiles` / XYZ WebP Raster Tiles, giám sát trạng thái tổng thể. |
| **`ACT-02`** | **Kỹ sư UAV / AI (`UAV / AI Engineer`)** | Kích hoạt Pipeline AI 1 khôi phục vùng tấm pin bị méo do đường ghép ảnh Ortho (seamline); tạo chiến dịch bay khảo sát tầm thấp (`20m–42m`) kèm thông số môi trường chuẩn IEC TS 62446-3:2017; tải lên cặp ảnh lẻ RGB (`_W.JPG`) – Nhiệt (`_T.JPG`) và chạy Pipeline AI 2 chẩn đoán lỗi. |
| **`ACT-03`** | **Kỹ sư Vận hành & Bảo trì (`O&M Technician`)** | Tương tác trực tiếp trên Bản đồ số WebGL 60 FPS, chuyển đổi đối sánh lịch sử các đợt bay, lọc theo cấp độ bất thường `CoA 1 / CoA 2 / CoA 3`, hậu kiểm QC các ca vùng biên (`PENDING_QC`) và xuất biên bản bảo trì PDF chuẩn in ấn bằng `Typst`. |

---

### 1.2. Đặc tả Chi tiết 07 Use Cases Cốt lõi (`UC01` – `UC07`)

#### **UC01: Khởi tạo Trang trại & Nạp Lưới Chuẩn `.gpkg` / `PMTiles`**
- **Tác nhân chính:** `System Admin`.
- **Điều kiện tiên quyết (Preconditions):** Đã có tệp lưới `.gpkg` xuất từ QGIS và gói bản đồ trực giao `.pmtiles` (hoặc cây thư mục `XYZ WebP Raster Tiles` cắt với cờ `--xyz --exclude -z 15-21`).
- **Luồng sự kiện chính (Main Flow):**
  1. Quản trị viên khai báo mã trang trại (`TN19`, `BIM2`, `TNDL`, `TT12`), công suất `capacity_mwp` và đường dẫn `pmtiles_url` vào bảng `solar_plants`.
  2. Hệ thống đọc tệp `.gpkg` (hệ quy chiếu `EPSG:32649`), trích xuất ranh giới `solar_blocks`, `solar_strings` (kèm tính toán vector chỉ phương nội tại PCA $\vec{u}$ đã khóa dấu theo hiệp phương sai từng hàng `Row_ID`) và nạp toàn bộ đa giác tấm pin vào bảng `solar_modules`.
  3. CSDL PostGIS tự động cấp phát khóa nguyên dương duy nhất `mvt_id BIGSERIAL`, gán trạng thái mặc định `current_health_status = 'NORMAL'`, `current_coa_class = 1` (`CoA 1`) và tạo chỉ mục không gian R-Tree `GIST (geom)`.
- **Kết quả sau cùng (Postconditions):** Trang trại sẵn sàng hiển thị ngay trên nền bản đồ WebGL thông qua luồng Vector Tiles động `ST_AsMVT`.

#### **UC02: Chạy Pipeline AI 1 (Ortho-OBB) Khôi phục Vùng Pin Méo Đường Ghép**
- **Tác nhân chính:** `UAV / AI Engineer`, `System Admin`.
- **Điều kiện tiên quyết:** Trang trại đã được khởi tạo ở `UC01`, tồn tại các vùng khuyết thiếu trên lưới `.gpkg` do biến dạng đường ghép ảnh Ortho (seamline distortion).
- **Luồng sự kiện chính:**
  1. Kỹ sư kích hoạt tác vụ quét khôi phục vùng pin méo trên bản đồ Ortho chính.
  2. Hệ thống phân cụm từng dãy bàn pin vật lý và chiếu tọa độ các tấm pin đã có lên hệ trục nội tại PCA $(\vec{u}, \vec{v})$ (khóa hướng bằng hiệp phương sai từng hàng `Row_ID`) để tự ước lượng bước nhảy nội tại $(\Delta u, \Delta v)$ thích nghi theo từng nhà máy (ví dụ: `1,904m × 0,960m` theo cấu hình lắp ngang Landscape tại Thuận Nam 19; `~1,03–1,05m × 1,98–2,05m` theo cấu hình lắp đứng Portrait tại `TNDL`, `TT12`, `BIM2`) và phát hiện các khe khuyết vùng méo.
  3. Mô hình AI 1 (`Ortho-OBB`) quét qua vùng ảnh bị méo, kết hợp bộ lọc chồng lấn `STRtree`, kiểm tra phổ ảnh nền Ortho và thuật toán **Nắn lưới Tô-pô (`Topological Snapping`)** để khôi phục đa giác tấm pin, gán đúng mã `module_id` theo thứ tự và cập nhật vào bảng `solar_modules` với cờ `is_distorted_recovered = TRUE`.
- **Kết quả sau cùng:** Bản đồ số Digital Twin đạt 100% số lượng tấm pin không còn vùng trống.

#### **UC03: Tạo Chiến dịch Bay (Chuẩn IEC TS 62446-3) & Tải lên Cặp Ảnh Lẻ RGB / Nhiệt**
- **Tác nhân chính:** `UAV / AI Engineer`.
- **Điều kiện tiên quyết:** Đã thu thập các cặp ảnh đồng bộ `_W.JPG` (RGB) và `_T.JPG` (R-JPEG 16-bit) từ UAV (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`).
- **Luồng sự kiện chính:**
  1. Kỹ sư tạo đợt bay mới trên giao diện Web (`POST /api/campaigns`), nhập thông số môi trường bắt buộc theo chuẩn **IEC TS 62446-3:2017**: cường độ bức xạ mặt phẳng giàn pin $G_{\text{POA}}$ (`irradiance_wm2`), nhiệt độ môi trường (`ambient_temp_c`), tốc độ gió (`wind_speed_ms`), độ ẩm tương đối (`relative_humidity_pct` mặc định `70%`), nhiệt độ phản xạ nền trời (`reflected_temp_c` mặc định `5.0°C`) và hệ số phát xạ kính mặt trước (`emissivity = 0.85`).
  2. **Luồng kiểm tra nghiệp vụ:** Backend Rust `Axum` ghi bản ghi vào bảng `flight_campaigns` trả về `campaign_id`; nếu $G_{\text{POA}} < 600\text{ W/m}^2$, hệ thống đính kèm cờ cảnh báo *"Bức xạ dưới ngưỡng chuẩn IEC TS 62446-3 ($600\text{ W/m}^2$)"*.
  3. Kỹ sư tải lên hàng trăm cặp ảnh `_W.JPG` & `_T.JPG` qua `POST /api/campaigns/{campaign_id}/upload`. Backend Rust `Axum` dùng `Tokio` đọc bất đồng bộ metadata EXIF/XMP (`DewarpFlag` / trạng thái `In-Camera Dewarping`, tọa độ RTK hoặc giao điểm Laser `LRFTargetLat/Lon` & `LRFTargetDistance` trên `ZH20T`, góc quay gimbal, mã dải bay `strip_id`, thứ tự `strip_sequence_idx`), ghi vào bảng `raw_image_pairs` và đẩy job theo từng dải bay vào hàng đợi Redis `queue:solargis:strip_inspection_jobs`.
- **Kết quả sau cùng:** Chiến dịch bay ở trạng thái `PROCESSING`, sẵn sàng cho AI Worker xử lý.

#### **UC04: Chạy Pipeline AI 2 Bắt Lỗi Nhiệt, Ánh xạ `module_id` & Khử Trùng lặp Đa Góc nhìn**
- **Tác nhân chính:** `UAV / AI Engineer` (kích hoạt) & `Python AI Worker` (thực thi ngầm).
- **Luồng sự kiện chính:**
  1. AI Worker lấy job dải bay từ Redis, gọi thư viện `DJI Thermal SDK (dirp)` giải mã ma trận nhiệt độ từ `_T.JPG` với đủ 4 tham số (`emissivity = 0.85`, `distance = min(d_actual, 25.0)` ưu tiên `LRFTargetDistance` khi có, `humidity`, `reflection`).
  2. Kiểm tra cờ `dewarp_applied_in_camera`: trên dữ liệu khảo sát thực tế (`19.678` ảnh `ZH20T` & `M2EA`), `100%` ảnh `_W.JPG` đã được khử méo quang học trong camera (`DewarpFlag = 1`); chỉ khi gặp ảnh thô có `DewarpFlag == 0` thì hệ thống mới kích hoạt nhánh dự phòng `cv2.undistortPoints(..., P=K)`. Tiếp đó chạy song song mô hình **AI 2A** (nhận diện tấm pin trên ảnh lẻ RGB) và **AI 2B** (nhận diện 4 lớp lỗi nhiệt: `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`), phân hạng `CoA 2 / CoA 3` và quy đổi $\Delta T_{\text{norm}}$ về $1000\text{ W/m}^2$.
  3. Thực hiện **Định vị Dải bay Hai Chế độ (`anchoring_mode`)**: ở chế độ chuẩn `BIDIRECTIONAL` ($\ge 2$ điểm neo biên đầu/cuối hoặc khe đường nội bộ `AISLE_GAP_EDGE`), nội suy song phương hai đầu dải bay với phép biến đổi `4-DoF Similarity / 6-DoF Affine` liên khung + hàng rào an toàn RTK ($\pm 45\text{ cm}$); ở chế độ suy giảm an toàn `UNIDIRECTIONAL_RTK_CLAMPED` (khi drone RTH thay pin chỉ thấy 1 đầu biên), lan truyền `4-DoF Similarity` từ đầu có biên kết hợp kẹp cứng bán kính RTK ($\pm 10\text{ cm}$, `rtk_fix_flag == 50`, tự động ép `PENDING_QC` nếu `rtk_fix_flag != 50` hoặc độ lệch tích lũy $> 35\text{ cm}$), sau đó chuẩn hóa Hartley giải `8-DoF DLT Homography` + làm mịn mạng lò xo `mass_spring_refine`.
  4. Giải bài toán ghép cặp một-đối-một **Hungarian Hai Ngưỡng** trên tập ứng viên `get_candidates_in_radius(r = 0.524m)`: nếu $\text{IoU} \ge 0,50$, $\Delta d < 52,4\text{ cm}$ và `Decision Margin` $\ge 0,15$ thì gán `AUTO_VERIFIED`, ngược lại gán `PENDING_QC`.
  5. **Hợp nhất Khử trùng lặp Đa góc nhìn (`Multi-View Deduplication`):** Gom cụm các phát hiện thô đa khung hình ngay trong bộ nhớ Python Worker theo khóa `UNIQUE(campaign_id, module_id, fault_class)`, chọn bức ảnh có góc nhìn gần tâm quang học nhất (**nadir nhất** — `MIN(dist_to_image_center_px)`) làm ảnh minh chứng `best_image_pair_id` và giữ `MAX(temp_delta_measured_c)` ghi bản ghi tinh gọn vào `module_inspection_logs`.
  6. Trigger `trg_sync_module_health_after_inspection` tự động đồng bộ trạng thái lỗi nặng nhất lên bảng `solar_modules` (nếu đây là đợt bay mới nhất) và bắn sự kiện qua kênh Redis `pubsub:solargis:campaign_events` $\rightarrow$ SSE đổi màu bản đồ trực tiếp.

#### **UC05: Kiểm duyệt Hậu kiểm QC Các Ca Biên (`PENDING_QC`)**
- **Tác nhân chính:** `O&M Technician`, `UAV / AI Engineer`.
- **Luồng sự kiện chính:**
  1. Kỹ sư mở danh sách các phát hiện có trạng thái `PENDING_QC` trên bảng điều khiển.
  2. Giao diện phóng tới vị trí tấm pin trên bản đồ, hiển thị cặp ảnh cắt RGB – Nhiệt và đa giác chiếu.
  3. Kỹ sư xác nhận (`HUMAN_CONFIRMED`), bác bỏ lỗi giả (`QC_REJECTED`) hoặc điều chỉnh sang mã `corrected_module_id` bên cạnh (`HUMAN_CORRECTED`) qua API `PATCH /api/inspections/{log_id}/qc`.
  4. Trigger PostGIS tự động tính lại sức khỏe cho cả tấm pin cũ (`OLD.module_id`) và tấm pin mới (`NEW.module_id`), trả về danh sách `affected_modules` để MapLibre cập nhật màu tức thì.

#### **UC06: Tương tác Bản đồ số 60 FPS & Chuyển đổi Lịch sử các Đợt bay qua JSON Delta**
- **Tác nhân chính:** `O&M Technician`, `UAV / AI Engineer`, `System Admin`.
- **Luồng sự kiện chính:**
  1. Trình duyệt tải luồng Vector Tiles nhị phân (`GET /api/tiles/{plant_id}/{z}/{x}/{y}.mvt`, `Z19 ≈ 37,97 KB/tile` trung bình trên 10 ô thực tế) chồng khít lên lớp nền `PMTiles / XYZ WebP`.
  2. Khi người dùng chuyển sang xem một đợt bay lịch sử (`campaign_id`):
     - Trình duyệt gọi `map.removeFeatureState({ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' })` để xóa sạch "bóng ma trạng thái" cũ.
     - Nạp gói JSON lỗi siêu nhẹ (`GET /api/campaigns/{campaign_id}/fault_states`, `~20 KB`) qua `map.setFeatureState` theo khóa nguyên `mvt_id`.
     - Chuyển biểu thức tô màu sang `["coalesce", ["feature-state", "coa_class"], 1]` (mặc định các tấm không lỗi ở đợt bay lịch sử về `1 = CoA 1 Normal`).
  3. Khi lọc theo loại lỗi hoặc cấp độ CoA, trình duyệt lọc mảng `matchedMvtIds` trong bộ nhớ tuyến tính WASM (`Vec<f64>`) và gọi `map.setFilter('modules-coa-fill', ['in', ['id'], ['literal', matchedMvtIds]])` (khắc phục triệt để [MapLibre Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213)).

#### **UC07: Kết xuất Biên bản Bảo trì PDF Chuẩn IEC TS 62446-3 bằng `Typst`**
- **Tác nhân chính:** `O&M Technician`.
- **Luồng sự kiện chính:**
  1. Kỹ sư bấm nút *"Xuất Biên bản Bảo trì PDF"* (`POST /api/campaigns/{campaign_id}/report.pdf`).
  2. Backend Rust `Axum` truy vấn thông tin chiến dịch bay, thông số môi trường ($G_{\text{POA}}, \varepsilon = 0,85$, độ ẩm, nhiệt độ phản xạ) và danh sách các tấm pin lỗi (`CoA 2 / CoA 3`, `om_priority`, $\Delta T_{\text{measured}}, \Delta T_{\text{norm}}$).
  3. Backend gọi trình biên dịch `Typst v0.12.0` CLI bên trong `tokio::task::spawn_blocking` (tránh chặn luồng async Tokio) để kết xuất tệp PDF chuẩn in ấn tiếng Việt trong `227–513 ms` (`< 550 ms` CLI; `< 150 ms` khi nhúng crate nội tiến trình) và trả về trình duyệt.

---

## 2. BƯỚC 2: SƠ ĐỒ USE CASE TỔNG THỂ (PLANTUML)
- Mã nguồn PlantUML được lưu tại: [01_use_case.puml](./01_use_case.puml).

---

## 3. BƯỚC 3: THIẾT KẾ CSDL KHÔNG GIAN POSTGIS 7 BẢNG & TRIGGER AN TOÀN THỜI GIAN
- Mã nguồn PlantUML ERD 7 bảng chuẩn hóa 3NF (`solar_plants`, `solar_blocks`, `solar_strings`, `solar_modules`, `flight_campaigns`, `raw_image_pairs`, `module_inspection_logs`) được lưu tại: [02_erd_7tables.puml](./02_erd_7tables.puml).
  *(Ghi chú kiến trúc dữ liệu: Các phát hiện thô từng khung hình trước bước khử trùng lặp đa góc nhìn được gom cụm trực tiếp trong bộ nhớ / tệp Parquet trung gian của Python Worker và chỉ lưu bản ghi tinh gọn cuối cùng vào `module_inspection_logs` nhằm giữ CSDL PostGIS chuẩn 3NF tinh gọn và truy vấn tốc độ cao).*
- Mã nguồn thực thi SQL khởi tạo tự động trong Docker PostGIS:
  1. [01_schema.sql](../../infra/postgres/init/01_schema.sql): Khởi tạo 7 bảng không gian (`EPSG:32649`), chỉ mục R-Tree `GIST`, khóa nguyên `mvt_id BIGSERIAL` và ràng buộc chuẩn IEC TS 62446-3 (`current_coa_class DEFAULT 1`).
  2. [02_triggers.sql](../../infra/postgres/init/02_triggers.sql): Bộ **04 Triggers An toàn Thời gian & Hình học** dùng chung hàm `fn_get_latest_valid_campaign_id(plant_id)` (bỏ qua đợt `PENDING`/`FAILED` rỗng nhưng chấp nhận đợt `COMPLETED` 0 lỗi như `TT12`): `trg_sync_solar_module_geom_3857`, `trg_sync_module_health_after_inspection` (bắt đủ `INSERT / UPDATE / DELETE` & tính lại cả `OLD`/`NEW` khi QC sửa mã), `trg_reconcile_plant_after_campaign_delete` (`AFTER DELETE CASCADE` chống Ghost State), và `trg_reconcile_plant_after_campaign_complete` (`AFTER UPDATE OF status` đối soát tấm lành về `NORMAL / CoA 1`).
  3. [03_mvt_funcs.sql](../../infra/postgres/init/03_mvt_funcs.sql): Hàm `get_solar_modules_mvt(z, x, y, plant_id)` sử dụng `ST_AsMVT(..., 'mvt_id')` kèm `mvt_id_prop` và `ST_TileEnvelope(..., margin => 64.0 / 4096.0)`.
  4. [04_seed_and_benchmark.sql](../../infra/postgres/init/04_seed_and_benchmark.sql) & [ingest_gpkg_to_postgis.py](../../infra/postgres/ingest_gpkg_to_postgis.py): Nạp lưới `.gpkg` 4 trang trại và đo kiểm `EXPLAIN ANALYZE` (`ST_AsMVT` vs GeoJSON thô).

### 3.1. Bảng Phân tích Mối quan hệ Thực thể (`Entity Relationship Analysis`)

| STT | Thực thể Cha (Bên `1`) | Thực thể Con (Bên `N` / `0..N`) | Bản số | Khóa ngoại & Quy tắc Toàn vẹn Tham chiếu | Ý nghĩa Nghiệp vụ trong Hệ thống Bản sao số |
| :---: | :--- | :--- | :---: | :--- | :--- |
| 1 | `solar_plants` | `solar_blocks` | `1 : N` | `solar_blocks.plant_id -> solar_plants.id` (`ON DELETE CASCADE`) | Một nhà máy điện mặt trời (`TN19`, `BIM2`, `TNDL`, `TT12`) được chia thành nhiều khu vực / Block Inverter (`UNIQUE(plant_id, block_code)`). |
| 2 | `solar_blocks` | `solar_strings` | `1 : N` | `solar_strings.block_id -> solar_blocks.id` (`ON DELETE CASCADE`) | Mỗi Block Inverter chứa nhiều dãy bàn pin (String) độc lập kèm vector trục nội tại PCA $(\vec{u}_x, \vec{u}_y)$ đã khóa dấu theo hàng. |
| 3 | `solar_strings` | `solar_modules` | `1 : N` | `solar_modules.string_id -> solar_strings.id` (`ON DELETE CASCADE`) | Mỗi dãy bàn pin gồm hàng chục đến hàng trăm tấm pin mặt trời định danh duy nhất theo `(row_id, pin_index)` và `module_id`. |
| 4 | `solar_plants` | `solar_modules` | `1 : N` | `solar_modules.plant_id -> solar_plants.id` (`ON DELETE CASCADE`) | Liên kết phân vùng trực tiếp giúp truy vấn Vector Tile `get_solar_modules_mvt(z,x,y,plant_id)` và chỉ mục `(plant_id, mvt_id)` đạt `O(log N)` không cần JOIN 3 tầng. |
| 5 | `solar_blocks` | `solar_modules` | `1 : N` | `solar_modules.block_id -> solar_blocks.id` (`ON DELETE CASCADE`) | Hỗ trợ thống kê nhanh KPI và cây phân cấp Block Inverter trên Sidebar Frontend mà không cần duyệt lại toàn bộ bảng `solar_strings`. |
| 6 | `solar_plants` | `flight_campaigns` | `1 : N` | `flight_campaigns.plant_id -> solar_plants.id` (`ON DELETE CASCADE`) | Một nhà máy có nhiều đợt bay khảo sát UAV theo trục thời gian (`flight_date DESC`), phục vụ theo dõi suy thoái nhiệt đa thời điểm. |
| 7 | `flight_campaigns` | `raw_image_pairs` | `1 : N` | `raw_image_pairs.campaign_id -> flight_campaigns.id` (`ON DELETE CASCADE`) | Một đợt bay gồm nhiều cặp ảnh thô đồng bộ RGB (`_W.JPG`) & Nhiệt (`_T.JPG`) xếp thứ tự theo `(strip_id, strip_sequence_idx)`. |
| 8 | `flight_campaigns` | `module_inspection_logs` | `1 : N` | `module_inspection_logs.campaign_id -> flight_campaigns.id` (`ON DELETE CASCADE`) | Một đợt bay sinh ra danh sách các bản ghi lỗi nhiệt (`CoA 2 / CoA 3`) đã khử trùng lặp đa góc nhìn (`UNIQUE(campaign_id, module_id, fault_class)`). |
| 9 | `solar_modules` | `module_inspection_logs` | `1 : N` | `module_inspection_logs.module_id -> solar_modules.module_id` (`ON DELETE CASCADE`) | Một tấm pin có thể xuất hiện lỗi qua nhiều đợt bay khác nhau; Trigger PostGIS chỉ đồng bộ trạng thái của đợt có `MAX(flight_date)` ngược lên `solar_modules`. |
| 10 | `raw_image_pairs` | `module_inspection_logs` | `1 : 0..N` | `module_inspection_logs.best_image_pair_id -> raw_image_pairs.id` (`ON DELETE SET NULL`) | Liên kết từ bản ghi lỗi đã hợp nhất về cặp ảnh gốc có góc nhìn gần tâm quang học nhất (Nadir nhất) để trích xuất bằng chứng ảnh cắt RGB/Nhiệt. |

### 3.2. Từ điển Dữ liệu Chi tiết 7 Bảng PostGIS (`Data Dictionary`)

#### Bảng 1: `solar_plants` — Danh mục Nhà máy Điện mặt trời
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `SERIAL` | `PRIMARY KEY` | Khóa chính tự tăng nội bộ của nhà máy. |
| `plant_code` | `VARCHAR(16)` | `UNIQUE NOT NULL CHECK (IN ('TN19','BIM2','TNDL','TT12'))` | Mã chuẩn 4 nhà máy khảo sát ĐATN. |
| `plant_name` | `VARCHAR(128)` | `NOT NULL` | Tên đầy đủ của nhà máy điện mặt trời. |
| `capacity_mwp` | `DOUBLE PRECISION` | `NULL` | Công suất lắp đặt danh định (MWp). |
| `crs_epsg` | `INT` | `NOT NULL DEFAULT 32649` | Hệ quy chiếu phẳng UTM Zone 49N (`EPSG:32649`). |
| `pmtiles_url` | `TEXT` | `NOT NULL` | Đường dẫn gói bản đồ trực giao nền `.pmtiles`. |
| `raster_tile_url_template` | `TEXT` | `NULL` | Mẫu URL dự phòng cho lớp nền XYZ WebP Raster Tiles. |
| `boundary_geom` | `GEOMETRY(MultiPolygon, 32649)` | `NOT NULL`, `GIST Index` | Đường bao không gian ranh giới toàn nhà máy. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Thời điểm khởi tạo bản ghi nhà máy. |

#### Bảng 2: `solar_blocks` — Khu vực / Block Inverter
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `SERIAL` | `PRIMARY KEY` | Khóa chính tự tăng của Block Inverter. |
| `plant_id` | `INT` | `NOT NULL FK -> solar_plants(id) ON DELETE CASCADE` | Tham chiếu nhà máy chủ quản. |
| `block_code` | `VARCHAR(32)` | `NOT NULL`, `UNIQUE(plant_id, block_code)`, `GIN Index (pg_trgm)` | Mã Block Inverter đã chuẩn hóa chữ thường (`.lower()`), lập chỉ mục `idx_solar_blocks_code_trgm`. |
| `geom` | `GEOMETRY(MultiPolygon, 32649)` | `NOT NULL`, `GIST Index` | Đa giác bao khu vực Block Inverter. |

#### Bảng 3: `solar_strings` — Dãy Bàn pin & Hệ trục Nội tại PCA
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `SERIAL` | `PRIMARY KEY` | Khóa chính tự tăng của dãy bàn pin. |
| `block_id` | `INT` | `NOT NULL FK -> solar_blocks(id) ON DELETE CASCADE` | Tham chiếu Block Inverter chứa dãy pin. |
| `string_code` | `VARCHAR(32)` | `NOT NULL`, `UNIQUE(block_id, string_code)`, `GIN Index (pg_trgm)` | Mã dãy bàn pin chuẩn hóa đồng nhất giữa `.gpkg` và PostGIS (`idx_solar_strings_code_trgm`). |
| `tilt_deg` | `DOUBLE PRECISION` | `NOT NULL DEFAULT 12.0` | Góc nghiêng mặt giàn pin (độ). |
| `azimuth_deg` | `DOUBLE PRECISION` | `NOT NULL DEFAULT 180.0` | Góc phương vị hướng đón nắng của giàn pin (độ). |
| `pca_axis_u_x`, `pca_axis_u_y` | `DOUBLE PRECISION` | `NULL` | Thành phần vector đơn vị trục dọc $\vec{u}$ (đã khóa hướng theo hiệp phương sai từng hàng `Row_ID`). |
| `row_count` | `SMALLINT` | `NOT NULL DEFAULT 4` | Số hàng tấm pin song song trên mặt bàn giàn. |
| `expected_modules` | `INT` | `NULL` | Tổng số tấm pin thiết kế dự kiến trên dãy. |
| `geom` | `GEOMETRY(Polygon, 32649)` | `NOT NULL`, `GIST Index` | Đa giác bao dãy bàn pin. |

#### Bảng 4: `solar_modules` — Kho Bản sao số Tấm pin (`Master Digital Twin Inventory`, `145.979` bản ghi)
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `mvt_id` | `BIGSERIAL` | `UNIQUE NOT NULL`, `BTREE(plant_id, mvt_id)` | Khóa nguyên dương dùng làm Feature ID gốc cho `ST_AsMVT` và `map.setFeatureState`. |
| `module_id` | `VARCHAR(64)` | `PRIMARY KEY`, `GIN Index (pg_trgm)` | Mã định danh toàn cục từng tấm pin theo chuẩn `{plant}_block{B}_string{S}_{pin:05d}` (VD: `tn19_block1_string4_00458`), lập chỉ mục `idx_solar_modules_id_trgm` phục vụ `ILIKE`. |
| `plant_id`, `block_id`, `string_id` | `INT` | `NOT NULL FK -> solar_plants/blocks/strings` | Liên kết phân cấp hành chính & không gian của tấm pin. |
| `row_id` | `SMALLINT` | `NOT NULL CHECK (row_id BETWEEN 1 AND 6)` | Chỉ số hàng trên bàn giàn (hỗ trợ cả cấu hình 2, 4, 6 hàng). |
| `pin_index` | `INT` | `NOT NULL CHECK (pin_index > 0)` | Số thứ tự vị trí tấm pin dọc theo trục PCA $\vec{u}$. |
| `is_distorted_recovered` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Cờ đánh dấu tấm pin được AI 1 + Topological Snapping khôi phục từ vùng méo đường ghép ảnh Ortho. |
| `current_health_status` | `VARCHAR(32)` | `NOT NULL DEFAULT 'NORMAL' CHECK (5 lớp)` | Tình trạng sức khỏe hiện hành từ đợt bay mới nhất (`NORMAL`, `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`). |
| `current_coa_class` | `SMALLINT` | `NOT NULL DEFAULT 1 CHECK (IN (1,2,3))` | Cấp độ bất thường IEC TS 62446-3 hiện hành (`1`=Bình thường, `2`=Bất thường, `3`=Nguy hiểm). |
| `centroid_geom` | `GEOMETRY(Point, 32649)` | `NOT NULL`, `GIST Index` | Tọa độ tâm hình học tấm pin (dùng cho truy vấn bán kính Hungarian `0,524 m`). |
| `geom` | `GEOMETRY(Polygon, 32649)` | `NOT NULL`, `GIST Index` | Đa giác 4 đỉnh tấm pin trên hệ tọa độ UTM Zone 49N. |
| `geom_3857` | `GEOMETRY(Polygon, 3857)` | `NULL`, `GIST Index (idx_solar_modules_geom_3857)` | Đa giác chiếu sẵn sang Web Mercator (`EPSG:3857`) bởi trigger `trg_sync_solar_module_geom_3857` (Tuần 6 — `6.0`) để tăng tốc `get_solar_modules_mvt`. |

#### Bảng 5: `flight_campaigns` — Chiến dịch Bay Khảo sát UAV (Chuẩn IEC TS 62446-3)
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT uuid_generate_v4()` | Mã định danh duy nhất của đợt bay khảo sát. |
| `plant_id` | `INT` | `NOT NULL FK -> solar_plants(id) ON DELETE CASCADE` | Nhà máy được khảo sát trong đợt bay. |
| `campaign_name` | `VARCHAR(128)` | `NOT NULL` | Tên mô tả đợt bay (VD: `TN19_2026_Q4_31M`). |
| `flight_date` | `TIMESTAMPTZ` | `NOT NULL`, `INDEX(plant_id, flight_date DESC)` | Thời điểm bay thực địa — khóa mốc thời gian cho Trigger `MAX(flight_date)`. |
| `uav_camera_model` | `VARCHAR(32)` | `NOT NULL CHECK (IN ('DJI_ZH20T','DJI_M2EA','DJI_P1'))` | Chủng loại cảm biến UAV sử dụng trong đợt bay. |
| `planned_altitude_m`, `recorded_altitude_m` | `DOUBLE PRECISION` | `NULL` | Độ cao bay thiết kế và độ cao trung bình ghi nhận thực tế (m AGL). |
| `gsd_rgb_cm`, `gsd_thermal_cm` | `DOUBLE PRECISION` | `NULL` | Độ phân giải mặt đất RGB và Nhiệt (cm/px) phục vụ kiểm định $\ge 5 \times 5\text{ px/cell}$. |
| `irradiance_wm2` | `DOUBLE PRECISION` | `NOT NULL DEFAULT 850.0` | Cường độ bức xạ mặt phẳng giàn pin $G_{\text{POA}}$ ($\text{W/m}^2$, ngưỡng IEC $\ge 600$). |
| `ambient_temp_c`, `wind_speed_ms` | `DOUBLE PRECISION` | `NOT NULL DEFAULT 32.0 / 2.5` | Nhiệt độ môi trường ($^\circ\text{C}$) và tốc độ gió thực địa ($\text{m/s}$). |
| `relative_humidity_pct`, `reflected_temp_c`, `emissivity` | `DOUBLE PRECISION` | `NOT NULL DEFAULT 70.0 / 5.0 / 0.85` | 3 tham số hiệu chỉnh bức xạ cốt lõi truyền trực tiếp vào `DJI Thermal SDK (dirp)`. |
| `status` | `VARCHAR(32)` | `NOT NULL DEFAULT 'PROCESSING' CHECK (6 trạng thái)` | Vòng đời xử lý chiến dịch (`PENDING`, `UPLOADED`, `PROCESSING`, `PROCESSING_AI`, `COMPLETED`, `FAILED`). |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Thời điểm tạo bản ghi chiến dịch trên hệ thống. |

#### Bảng 6: `raw_image_pairs` — Cặp Ảnh Thô Đồng Bộ RGB & Nhiệt Theo Dải Bay
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT uuid_generate_v4()` | Khóa chính cặp ảnh đồng bộ. |
| `campaign_id` | `UUID` | `NOT NULL FK -> flight_campaigns(id) ON DELETE CASCADE` | Chiến dịch bay sở hữu cặp ảnh. |
| `strip_id`, `strip_sequence_idx` | `VARCHAR(64)`, `INT` | `NOT NULL`, `INDEX(campaign_id, strip_id, strip_sequence_idx)` | Mã dải bay và thứ tự khung ảnh liên tiếp phục vụ `Bidirectional Strip Anchoring`. |
| `rgb_path`, `thermal_path` | `TEXT` | `NOT NULL` / `NULL` | Đường dẫn tệp ảnh góc rộng `_W.JPG` và ảnh nhiệt bức xạ 16-bit `_T.JPG`. |
| `recorded_agl_m`, `lrf_target_distance_m` | `DOUBLE PRECISION` | `NOT NULL` / `NULL` | Độ cao khí áp/RTK AGL và khoảng cách đo xa Laser LRF (ưu tiên cho phép chiếu & `dirp`). |
| `gimbal_yaw`, `gimbal_pitch` | `DOUBLE PRECISION` | `NOT NULL` | Góc quay phương vị và góc cúi Gimbal trích từ DJI XMP (độ). |
| `rtk_fix_flag` | `SMALLINT` | `NOT NULL DEFAULT 50` | Trạng thái định vị RTK (`50` = Fixed cm-level; khác `50` kích hoạt cảnh báo QC). |
| `dewarp_applied_in_camera` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Cờ `DewarpFlag` xác nhận camera đã khử méo quang học sẵn hay chưa. |
| `dewarp_params` | `JSONB` | `NULL` | Bộ tham số nội tại `(fx, fy, cx_opencv, cy_opencv, k1, k2, p1, p2, k3)` dùng khi `DewarpFlag = 0`. |
| `camera_center_geom` | `GEOMETRY(Point, 32649)` | `NOT NULL`, `GIST Index` | Tâm chiếu camera đã quy đổi sang hệ tọa độ phẳng `EPSG:32649`. |

#### Bảng 7: `module_inspection_logs` — Nhật ký Phát hiện Lỗi Nhiệt & Hậu kiểm QC
| Tên cột | Kiểu dữ liệu | Ràng buộc & Mặc định | Mô tả nghiệp vụ |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT uuid_generate_v4()` | Mã định danh duy nhất của bản ghi lỗi đã khử trùng lặp. |
| `campaign_id` | `UUID` | `NOT NULL FK -> flight_campaigns(id) ON DELETE CASCADE` | Đợt bay phát hiện lỗi. |
| `module_id` | `VARCHAR(64)` | `NOT NULL FK -> solar_modules(module_id) ON DELETE CASCADE` | Tấm pin được gán lỗi sau bước Hungarian. |
| `best_image_pair_id` | `UUID` | `NULL FK -> raw_image_pairs(id) ON DELETE SET NULL` | Cặp ảnh có góc nhìn gần tâm quang học nhất (Nadir nhất) sau khử trùng lặp đa góc nhìn. |
| `observation_count` | `SMALLINT` | `NOT NULL DEFAULT 1` | Số khung hình liên tiếp cùng nhìn thấy vật thể lỗi này trong dải bay. |
| `fault_class` | `VARCHAR(32)` | `NOT NULL CHECK (4 lớp lỗi)` | Phân loại lỗi hình thái nhiệt (`SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`). |
| `iec_coa_class` | `SMALLINT` | `NOT NULL CHECK (IN (2, 3))` | Cấp độ bất thường IEC (`2` = Bất thường, `3` = Nguy hiểm). |
| `om_priority` | `VARCHAR(16)` | `NOT NULL CHECK (IN ('LOW','MEDIUM','HIGH'))` | Mức độ ưu tiên bảo trì O&M tương ứng. |
| `confidence` | `DOUBLE PRECISION` | `NOT NULL` | Độ tin cậy suy luận của mô hình AI 2B (`[0, 1]`). |
| `temp_max_c`, `temp_median_ref_c` | `DOUBLE PRECISION` | `NOT NULL` | Nhiệt độ cực đại điểm lỗi và nhiệt độ trung vị tham chiếu bề mặt tấm pin ($^\circ\text{C}$). |
| `temp_delta_measured_c`, `temp_delta_norm_1000wm2_c` | `DOUBLE PRECISION` | `NOT NULL` | Độ chênh nhiệt thực đo và độ chênh nhiệt chuẩn hóa về $1000\text{ W/m}^2$ theo Điều 7.4 IEC TS 62446-3 ($x = 1,5$ cục bộ `SingleHotSpot`, $x = 1,0$ diện rộng). |
| `spatial_iou`, `centroid_error_cm`, `hungarian_margin` | `DOUBLE PRECISION` | `NULL` | Bộ 3 chỉ số hình học & biên quyết định làm bằng chứng giải thích XAI cho bước gán `module_id`. |
| `anchoring_mode` | `VARCHAR(32)` | `NOT NULL DEFAULT 'BIDIRECTIONAL' CHECK (2 chế độ)` | Chế độ neo dải bay (`BIDIRECTIONAL` hoặc `UNIDIRECTIONAL_RTK_CLAMPED`). |
| `qc_status` | `VARCHAR(32)` | `NOT NULL DEFAULT 'AUTO_VERIFIED' CHECK (5 trạng thái)` | Trạng thái kiểm duyệt (`AUTO_VERIFIED`, `PENDING_QC`, `HUMAN_CONFIRMED`, `HUMAN_CORRECTED`, `QC_REJECTED`). |
| `reviewer_note` | `TEXT` | `NULL` | Ghi chú của kỹ sư O&M khi hậu kiểm QC. |
| `crop_rgb_url`, `crop_thermal_url` | `TEXT` | `NULL` | Đường dẫn tĩnh `/data/crops/...` tới ảnh cắt đối chứng RGB & Nhiệt. |
| `bbox_thermal_px` | `JSONB` | `NOT NULL` | Tọa độ hộp bao điểm nóng trên ảnh nhiệt gốc (`x, y, w, h` và cờ `normalized_pct` nếu có). |
| `hotspot_geom` | `GEOMETRY(Polygon, 32649)` | `NULL` | Đa giác không gian vết nóng sau phép chiếu Homography. |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Thời điểm cập nhật bản ghi gần nhất (phục vụ kiểm toán QC). |
| *Ràng buộc duy nhất* | `CONSTRAINT uq_campaign_module_fault` | `UNIQUE (campaign_id, module_id, fault_class)` | Khóa cứng chống trùng lặp lỗi đa góc nhìn ngay ở tầng CSDL. |

---

## 4. BƯỚC 4: SƠ ĐỒ HOẠT ĐỘNG (ACTIVITY) & SƠ ĐỒ TUẦN TỰ (SEQUENCE)
- **Sơ đồ Hoạt động (Activity Diagram):** [03_activity_diagrams.puml](./03_activity_diagrams.puml) — Mô tả luồng phân làn (Swimlanes) giữa `Leptos WASM + MapLibre WebGL`, `Rust Axum`, `Python AI Worker` và `PostGIS`: kiểm tra ngưỡng bức xạ $G_{\text{POA}} \ge 600\text{ W/m}^2$, xử lý song song 2 nhánh AI 2A (kiểm tra `DewarpFlag` + dự phòng `P=K`) & AI 2B (DJI SDK 4 tham số $\varepsilon=0,85$), định vị dải bay 2 chế độ (`BIDIRECTIONAL` / `UNIDIRECTIONAL_RTK_CLAMPED`), ghép cặp Hungarian hai ngưỡng, khử trùng lặp đa góc nhìn (chọn ảnh gần tâm quang học nadir nhất) và đồng bộ qua Trigger PostGIS.
- **Sơ đồ Tuần tự (Sequence Diagram):** [04_sequence_diagrams.puml](./04_sequence_diagrams.puml) — Mô tả chi tiết 4 giai đoạn giao tiếp bất đồng bộ:
  1. Tải Vector Tiles động `ST_AsMVT` (`Z19 ≈ 37,97 KB/tile`) chồng nền `PMTiles`.
  2. Khởi tạo đợt bay (`POST /api/campaigns`), upload cặp ảnh (`POST /api/campaigns/{id}/upload`), đẩy job qua `queue:solargis:strip_inspection_jobs` và bắn sự kiện realtime qua `pubsub:solargis:campaign_events` $\rightarrow$ SSE về `Leptos WASM`.
  3. Chuyển đổi xem đợt bay lịch sử sạch 100% không bị "bóng ma trạng thái" qua cầu nối `#[wasm_bindgen]` (`map.removeFeatureState` + gói JSON Delta `~20 KB` khớp `solar_shared` + fallback `1 = CoA 1` + lọc `Vec<f64>` trên bộ nhớ tuyến tính WASM truyền vào `['in', ['id'], ['literal', matchedMvtIds]]`).
  4. Duyệt hậu kiểm QC và kết xuất biên bản bảo trì PDF bằng `Typst` bên trong `tokio::task::spawn_blocking`.

---

## 5. BƯỚC 5: SƠ ĐỒ KIẾN TRÚC HỆ THỐNG 4 TẦNG (`POLYGLOT HYBRID` & CLEAN ARCHITECTURE — 100% FULL-STACK RUST)
- **Sơ đồ Kiến trúc Clean Architecture & Triển khai Lai (PlantUML):** [05_clean_architecture.puml](./05_clean_architecture.puml) — Tách biệt rõ 4 tầng độc lập kèm cổng biên bảo mật & phân tầng lưu trữ lai:
  0. **Edge & Reverse Proxy Gateway (`Field GCS` hoặc `VPS .id.vn`):** Tên miền `.id.vn` qua `Cloudflare DNS + SSL/TLS Full (Strict) Origin CA` trỏ về container `NGINX Single-Origin` (phục vụ tĩnh `Leptos WASM` tại `/`, định tuyến `/api/*` sang `solar_backend:8080`, tắt `proxy_buffering` cho luồng `SSE` và loại bỏ mở `CORS` tùy tiện).
  1. **Presentation Layer (100% Rust WebAssembly + WebGL 60 FPS):** `crates/solar_frontend` (`Leptos CSR/WASM + Trunk`, Fine-Grained Reactive Signals, dùng chung `solar_shared` đạt End-to-End Type Safety) kết nối với `MapLibre GL JS (WebGL)` qua cầu nối mỏng `#[wasm_bindgen]` gồm 4 hàm FFI bản đồ cốt lõi (+ 11 hàm phụ trợ UX SCADA).
  2. **Application Layer (100% Rust Workspace):** `crates/solar_backend` (`Axum + Tokio + SQLx` + MVT Cache theo `plant_id`/`ETag`), `Typst PDF Engine` (`spawn_blocking`) và `crates/solar_shared` (chạy dưới quyền hạn tối thiểu non-root `appuser`).
  3. **Domain AI & Spatial Computing Layer (`linux/amd64`, non-root `worker`):** `Module 1` (`spatial_grid_index`: R-Tree/KD-Tree, PCA Row-Wise, Topological Snapping, Mass-Spring) và `Module 2` (`DJI Thermal SDK`, `YOLO-OBB / ONNX Runtime`, `Strip Anchoring`, `Hungarian`, `Multi-View Deduplication` — tách rời bất đồng bộ khỏi Web Server để không nghẽn luồng bản đồ `< 5 ms`).
  4. **Infrastructure & Hybrid Persistence Layer:** `PostGIS 16-3.4` (`EPSG:32649`, 7 bảng 3NF), `Redis 7` (`ortho_jobs`, `strip_inspection_jobs`, `campaign_events` có xác thực nội bộ), **Local Hot Volume** (chia sẻ ảnh thô `_W.JPG`/`_T.JPG` tốc độ đĩa cho C FFI `libdirp.so`) và **Cloudflare R2 Object Storage (`cdn.<ten-mien>.id.vn`)** (phân phối 4 gói `.pmtiles` qua giao thức `HTTP 206 Range Requests` không phí băng thông Egress).

---

## 6. KẾT QUẢ KHẢO SÁT HIỆU NĂNG TRUY VẤN `EXPLAIN ANALYZE` (ĐẦU VIỆC 1.6 — CHƯƠNG 2 & CHƯƠNG 4)

Toàn bộ số liệu dưới đây truy xuất trực tiếp 1-1 từ các tệp JSON đo thật trong `docs/report/module-3/metrics/` (phân biệt rõ mức zoom & trạng thái cache):

| Mức Zoom / Kịch bản đo (Tệp minh chứng JSON) | GeoJSON toàn `TN19` (`ST_AsGeoJSON`) | `ST_AsMVT` SQL trực tiếp (`EXPLAIN ANALYZE`) | Dung lượng Vector Tile (`BYTEA`) | HTTP Cache HIT | Mức độ Cải thiện |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`Z18` (`210335/122697`)** — [week1_explain_analyze_mvt_vs_geojson.json](../report/module-3/metrics/week1_explain_analyze_mvt_vs_geojson.json) | `8.931,47 ms` | **`63,65 ms`** *(planning `0,02 ms`)* | **`646,74 KB`** (`662.258 B`) | — | **Nhanh hơn `140,33×`** |
| **`Z19` (`420670/245394`)** — [week1_explain_analyze_z19_mvt_vs_geojson.json](../report/module-3/metrics/week1_explain_analyze_z19_mvt_vs_geojson.json) | `899,71 ms` | **`20,53 ms`** *(planning `0,02 ms`)* | **`169,21 KB`** (`173.274 B`) | — | **Nhanh hơn `43,83×`** |
| **`Z16` (`geom_3857`, Task 6.0)** — [week6_0_hardening_benchmark.json](../report/module-3/metrics/week6_0_hardening_benchmark.json) | — | **`165,89 ms`** *(HTTP miss P50 `125,65 ms`)* | **`1.012,28 KB`** (`1.036.578 B`) | **`7,77 ms`** (`ETag 304`: `2,99 ms`) | Cache HIT giảm **`16,2×`** |

### 6.1. Đo Thực nghiệm Đối chứng Trực tiếp Đầu việc `4.3B` (`TN19`, ô `Z18` — `7.812` tấm pin trong kho `36.739` tấm, `10/12/2026`)
Chi tiết tệp kết quả JSON tại [week4_3b_comparison_benchmark.json](../report/module-3/metrics/week4_3b_comparison_benchmark.json) (`0` lỗi trên toàn bộ `500` requests đồng thời `concurrency = 50` và `50` lượt truy vấn CSDL):

| Nhóm đối chứng | Phương án đo kiểm | Dung lượng gói tin | Thông lượng (`req/s`) | Độ trễ `P50` / `P95` / `P99` | Nhận xét |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **CSDL Không gian (`50` lượt)** | **PostGIS `ST_AsMVT` (`GIST`, Protobuf)** | **`640,6 KB`** | — | **`98,8 / 110,1 ms`** *(Mean `101,0 ms`)* | Nhẹ hơn **`3,55×`** & nhanh hơn **`1,78×`** |
| | MongoDB `2dsphere` (`$geoIntersects`, GeoJSON) | `2.277,1 KB` (`2,28 MB`) | — | `174,0 / 213,8 ms` *(Mean `179,7 ms`)* | Nặng hơn `3,55×`, `P95` cao hơn `94,2%` |
| **Backend HTTP (`500` req, `c=50`)** | **Rust `Axum` (`solar_backend` Release + Cache)** | `655,6 KB` | **`319,45 req/s`** | **`148,9 / 172,8 / 252,0 ms`** | Nhanh nhất, `0` lỗi |
| | Python `FastAPI` (`Uvicorn` + Cache RAM 1:1) | `655,9 KB` | `201,04 req/s` | `232,8 / 293,2 / 440,9 ms` | Axum nhanh hơn **`1,59×`**, giảm `P99` **`42,8%`** |
| | Python `FastAPI` (`Uvicorn` + Pool 8 kết nối PostGIS) | `640,6 KB` | `44,84 req/s` | `1.093,0 / 1.214,9 / 1.755,4 ms` | Axum nhanh hơn **`7,12×`**, giảm `P95` **`7,03×`** |

---

## 7. KHẢO SÁT TẦNG 1: THAM CHIẾU CÔNG BỐ QUỐC TẾ CHO HẠ TẦNG WEB & GIS (PHỤC VỤ CHƯƠNG 2)

> **Lưu ý biên giới học thuật (theo chuẩn Phương pháp luận toàn dự án):** Các số liệu trong bảng dưới đây là **kết quả công bố chuẩn quốc tế ngoài mạng** dùng để luận giải lựa chọn kiến trúc công nghệ ở **Chương 2 (Cơ sở lý thuyết & Lựa chọn công nghệ)** — hoàn toàn tách biệt với số đo thực nghiệm tự chạy trên phần cứng và dữ liệu `145.979` tấm pin của ĐATN ở **Chương 6** (xem [tuan_4_tong_ket_module3.md](../report/module-3/tuan_4_tong_ket_module3.md)).

| Khía cạnh Kiến trúc | Công nghệ Được chọn (`SolarGIS`) | Phương án Đối chứng Phổ biến | Số liệu Công bố Tham chiếu & Nguồn Chuẩn | Lý do Chọn cho Hệ thống `SolarGIS` |
| :--- | :--- | :--- | :--- | :--- |
| **1. Backend HTTP & Concurrency** | **Rust `Axum` + `Tokio` (`SQLx`)** | Python `FastAPI` (`Uvicorn` + `ASGI`), Node.js `Express` | **TechEmpower Web Framework Benchmarks (Round 22, Plaintext & JSON Serialization):** Rust (`axum`/`hyper`) đạt thông lượng cao gấp `~8×–15×` Python ASGI (`uvicorn`/`fastapi`) và độ trễ đuôi `P99` ổn định không có tạm dừng Garbage Collector. | Phù hợp cho bài toán phục vụ đồng thời hàng trăm yêu cầu Vector Tile `.mvt` và upload đa luồng `500+` cặp ảnh UAV + bóc tách XMP không nghẽn GIL. |
| **2. CSDL Không gian & Truyền tải Bản đồ** | **PostgreSQL + PostGIS `ST_AsMVT`** | MongoDB `2dsphere` (GeoJSON), GeoServer WMS/WFS | **Chuẩn OGC / Mapbox Vector Tile Specification v2.1 & PostGIS 3.4:** Đóng gói nhị phân Protobuf theo lưới cắt lát `Z/X/Y` + chỉ mục R-Tree `GIST` giảm kích thước gói truyền `> 100×–600×` so với GeoJSON văn bản và giải mã trực tiếp trên WebWorker WebGL. | Cho phép hiển thị mượt `145.979` đa giác tấm pin ở `60 FPS` và hỗ trợ ràng buộc quan hệ 3NF + Trigger ACID đồng bộ lịch sử an toàn thời gian. |
| **3. Kết xuất Báo cáo PDF Công nghiệp** | **Rust `Typst` (nhúng trong `spawn_blocking`)** | `WeasyPrint` (Python HTML/CSS), `Puppeteer` (Headless Chrome), `LaTeX` | **Typst Compiler Benchmarks (Typst GmbH, 2024–2025):** Thời gian biên dịch tài liệu kỹ thuật nhiều trang chỉ tính bằng `10–150 ms` (nhanh hơn `10×–50×` so với khởi chạy Headless Chrome/Puppeteer hoặc `pdflatex`) và tiêu thụ RAM `< 50 MB`. | Tích hợp thuần Rust không cần cài trình duyệt phụ trợ trong Docker, xuất biên bản O&M IEC TS 62446-3 tiếng Việt tức thời. |
| **4. Frontend WebGL & Type Safety** | **Rust `Leptos CSR/WASM` + `MapLibre GL JS`** | React/TypeScript + Leaflet (SVG/DOM) | **MapLibre GL JS Architecture & Rust WASM (`wasm-bindgen`):** WebGL GPU Instancing vẽ `50.000+` polygon ở `60 FPS` (so với SVG/DOM bắt đầu nghẽn ở `~2.000` phần tử); chia sẻ trực tiếp crate `solar_shared` đảm bảo End-to-End Type Safety giữa Backend và Frontend. | Triệt tiêu sai lệch schema JSON lúc runtime và lọc `Vec<f64>` trong bộ nhớ tuyến tính WASM đạt `< 1 ms` (lách `MapLibre Issue #6213`). |
