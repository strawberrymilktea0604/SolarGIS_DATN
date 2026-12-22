# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 4 — MODULE 3 (`07/12/2026` – `13/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)**
- **Phạm vi báo cáo Tuần 4:** Hoàn thành toàn bộ **Đầu việc 4.3** (*API Quản lý Chiến dịch Bay đủ 4 tham số môi trường chuẩn IEC TS 62446-3 & Luồng Upload Đa luồng + Bóc tách DJI XMP trong Rust `Axum`*), đồng bộ tệp [PTTKHT_Buoc1_2_3_UseCase_ERD.md](../../pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md) (chuẩn hóa Bước 3), đo kích thước `.wasm` Release và thực hiện bộ **đối chứng thực nghiệm `4.3B`** (`Rust Axum` vs `Python FastAPI`, `PostGIS ST_AsMVT` vs `MongoDB 2dsphere`).
- **Liên kết báo cáo kế tiếp:** Phần giao diện chẩn đoán `RightInspectorDrawer` và kiến trúc chuyển đổi lịch sử không Ghost State được tách riêng tại [tuan_5_tong_ket_module3.md](tuan_5_tong_ket_module3.md).

---

## 1. TỔNG QUAN CÁC HẠNG MỤC ĐÃ HOÀN THÀNH TRONG TUẦN 4

| Mã hạng mục | Hạng mục công việc | Tệp mã nguồn / Hồ sơ trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`4.3A`** | **API Quản lý Chiến dịch Bay (`POST /api/campaigns`, `GET /api/plants/:key/campaigns`, `DELETE .../empty`) & Giao diện Nhập Tham số IEC (Cảnh báo sơ bộ):** Lưu đầy đủ 4 tham số hiệu chỉnh bức xạ của `DJI Thermal SDK (dirp)` (`emissivity`, `reflected_temp_c`, `relative_humidity_pct`, `ambient_temp_c`) cùng `irradiance_wm2`, `wind_speed_ms`, `uav_camera_model`, `planned_altitude_m`; tính tự động `gsd_rgb_cm`, `gsd_thermal_cm`; bật cờ **cảnh báo sơ bộ** `low_irradiance_warning` khi $G_{\text{POA}} < 600\text{ W/m}^2$ và cảnh báo mật độ `< 5 × 5 px/cell` danh nghĩa trên modal *(chưa kiểm tra ngưỡng gió tối đa `4 Bft` và góc nhìn bất lợi `30°` của IEC TS 62446-3)*. | - [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [campaign_modal.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/campaign_modal.rs)<br>- [gsd_iec_badge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/gsd_iec_badge.rs) | **Hoàn thành `100%`** |
| **`4.3B`** | **Luồng Upload Đa luồng `Axum + Tokio` (`POST /api/campaigns/:id/upload`), Vá Ghost State Cấp CSDL (`02_triggers.sql`) & Khớp nối `REAL_AI`:** Tiếp nhận Multipart tới `512 MB`; bóc tách `<x:xmpmeta>` + JPEG SOF (`extract_jpeg_dimensions`) song song qua `Tokio Semaphore(16)`; quy đổi tâm quang học OpenCV (`cx_opencv`, `cy_opencv`); ghép cặp tất định `_W/_V` & `_T/_IR` theo `BTreeMap`; ghi nguyên tử `raw_image_pairs` trong 1 PostgreSQL Transaction (`WGS84 → EPSG:32649`); đẩy Job `is_final_strip` sang Redis Queue; bổ sung bộ trigger chống *Ghost State* cấp CSDL (`fn_get_latest_valid_campaign_id`, `AFTER DELETE`, `AFTER UPDATE OF status`); gắn route `/data/crops` & lắng nghe `pubsub:solargis:ortho_events`. | - [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [02_triggers.sql](../../../infra/postgres/init/02_triggers.sql)<br>- [left_sidebar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/left_sidebar.rs)<br>- [api.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/api.rs) | **Hoàn thành `100%`** |
| **`4.3C`** | **Chuẩn hóa Hồ sơ Bước 3 PTTKHT & Đối chứng Công nghệ Backend / CSDL Không gian:** Hoàn thiện **Bảng Phân tích Quan hệ Thực thể (`1:N`)**, **Từ điển Dữ liệu 7 Bảng PostGIS**, **Bảng Khảo sát Tầng 1 Công bố Quốc tế (`TechEmpower / OGC MVT v2.1 / Typst`)**, và chạy kịch bản đo đối chứng trực tiếp `Rust Axum` vs `FastAPI` + `PostGIS ST_AsMVT` vs `MongoDB 2dsphere` + `WASM Release size`. | - [PTTKHT_Buoc1_2_3_UseCase_ERD.md](../../pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md)<br>- [benchmark_week4_upload_and_history.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_upload_and_history.py)<br>- [benchmark_week4_3b_comparisons.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_3b_comparisons.py)<br>- [week4_3b_comparison_benchmark.json](metrics/week4_3b_comparison_benchmark.json) | **Hoàn thành `100%`** |

---

## 2. ĐÓNG GÓP KHOA HỌC MÁY TÍNH & KỸ THUẬT HỆ THỐNG AI (TUẦN 4)

Trong bối cảnh ĐATN, **Đầu việc 4.3** không dừng ở CRUD biểu mẫu mà giải quyết hai bài toán cốt lõi của **AI Systems / MLOps** cho chuỗi xử lý Module 2:

1. **Cổng Kiểm định Vật lý Trước Suy luận (*Physics-Informed Pre-Inference Gate / Chống GIGO*):**
   - Bộ giải mã bức xạ nhiệt `DJI Thermal SDK (dirp)` yêu cầu 4 tham số hiệu chỉnh vật lý chính xác theo từng lần bay để tránh sai số đo nhiệt độ tuyệt đối ($T_{\max}, T_{\text{ref}}$):
     - Độ phát xạ mặt kính trước pin (`emissivity`, mặc định `0.85`, kẹp an toàn `[0.10, 1.00]`).
     - Nhiệt độ phản xạ nền trời (`reflected_temp_c`, mặc định `5.0°C`).
     - Độ ẩm tương đối (`relative_humidity_pct`, mặc định `70.0%`, kẹp `[20.0, 100.0]`).
     - Nhiệt độ môi trường (`ambient_temp_c`, mặc định `32.0°C`).
   - Song song với tham số bức xạ, thành phần [gsd_iec_badge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/gsd_iec_badge.rs) và Backend `create_campaign` đóng vai trò **cảnh báo sơ bộ điều kiện thu nhận theo IEC TS 62446-3:2017 (Table 3 & Phụ lục A.1)** *(chưa phải chứng nhận đủ điều kiện IEC toàn ảnh do gió hiện mới lưu dữ liệu mà chưa bật cảnh báo vượt `4 Bft`, và mật độ `5 × 5 px/cell` tính theo độ cao danh nghĩa chứ chưa xét góc nhìn bất lợi `30°`)*:
     - Kiểm tra bức xạ mặt phẳng giàn pin $G_{\text{POA}} \ge 600\text{ W/m}^2$ (`low_irradiance_warning = irradiance_wm2 < 600.0`) nhằm hạn chế suy giảm tỷ số tín hiệu trên nhiễu (SNR) và khuếch đại sai số khi quy đổi $\Delta T_{\text{norm}}$ về $1.000\text{ W/m}^2$.
     - Kiểm tra mật độ điểm ảnh trên tế bào quang điện tiêu chuẩn $15,6 \times 15,6\text{ cm}$ phải đạt $\ge 5 \times 5\text{ px/cell}$ (khuyến nghị trần độ cao $\le 35\text{m}$ với `DJI_ZH20T` và $\le 23\text{m}$ với `DJI_M2EA`).

2. **Điều phối Suy luận Bất đồng bộ theo Dải bay (*Strip-Aware Producer–Consumer AI Serving*):**
   - Các thuật toán **Bidirectional Strip Homography** và **Multi-View Deduplication** ở Module 2 bắt buộc phải nhận trọn chuỗi ảnh theo thứ tự bay trên từng dải `strip_id` (`strip_sequence_idx = 1..N`) kèm đầy đủ metadata cảm biến (`RelativeAltitude`, `LRFTargetDistance`, `GimbalYawDegree`, `GimbalPitchDegree`, `RtkFlag`, `DewarpFlag`, `DewarpData`).
   - Kiến trúc Rust `Axum` + `Tokio Semaphore` tách hoàn toàn tầng tiếp nhận I/O tốc độ cao khỏi tầng suy luận GPU/Python Worker qua hàng đợi Redis `queue:solargis:strip_inspection_jobs`, cho phép nạp hàng trăm cặp ảnh liên tiếp mà không gây nghẽn đường truyền hay chặn kết nối HTTP phục vụ bản đồ `.mvt`.

---

## 3. KIẾN TRÚC KỸ THUẬT CHI TIẾT ĐẦU VIỆC 4.3

### 3.1. Quản lý Chiến dịch Bay & Quy đổi GSD Quang học (`POST /api/campaigns`)
Handler `create_campaign` trong [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs) chuẩn hóa dữ liệu từ `CreateCampaignModal`, kẹp độ cao hợp lệ `[15.0, 200.0] m` (mặc định `35.0 m`) và tính tự động GSD theo đúng thông số cảm biến trong `DATA_CONTRACT.md §2.1`:

| Mã cảm biến (`uav_camera_model`) | Tiêu cự / Pitch nhiệt | Công thức `gsd_thermal_cm` (cm/px) | Công thức `gsd_rgb_cm` (cm/px) | Kích thước ảnh mặc định (`RGB` / `Thermal`) | Độ cao tối đa đạt $\ge 5\times 5\text{ px/cell}$ |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **`DJI_ZH20T`** *(Mặc định)* | $f = 13,5\text{ mm},\ p = 12\ \mu\text{m}$ | $\text{round}(h \times \frac{12}{135}, 2)$ | $\text{round}(h \times 0,0297, 2)$ | `4056 × 3040` / `640 × 512` | **`≤ 35 m`** |
| **`DJI_M2EA`** | $f = 9,0\text{ mm},\ p = 12\ \mu\text{m}$ | $\text{round}(h \times \frac{12}{90}, 2)$ | $\text{round}(h \times 0,0194, 2)$ | `8000 × 6000` / `640 × 512` | **`≤ 23 m`** |
| **`DJI_P1`** | Chỉ cảm biến RGB | `0.0` | $\text{round}(h \times 0,0125, 2)$ | `8192 × 5460` / — | — |

Ngoài ra, endpoint `DELETE /api/plants/:plant_key/campaigns/empty` cho phép kỹ sư dọn sạch các đợt bay nháp chưa có bản ghi lỗi (`status IN ('PENDING', 'PROCESSING')` và `NOT EXISTS` trong `module_inspection_logs`) chỉ bằng 1 nút bấm trên tab Pipeline mà không ảnh hưởng dữ liệu lịch sử thật.

### 3.2. Luồng Upload Đa luồng, Bóc tách DJI XMP & Khớp nối `REAL_AI`
Quy trình xử lý của endpoint `POST /api/campaigns/{campaign_id}/upload` được chia làm 4 chặng rõ ràng:

1. **Giải mã đồng thời bằng `Tokio Semaphore(16)` (`parse_upload_multipart`):**
   - Chuẩn hóa tên file đầu vào (`sanitize_upload_filename`) để chặn đường dẫn độc hại, tách cặp theo quy ước tên file `classify_uav_filename`: hậu tố `_T` / `_IR` là ảnh nhiệt; hậu tố `_W` / `_V` là ảnh RGB.
   - Đọc tối đa `256 KB` phần đầu của từng tệp (`parse_dji_xmp_metadata`) để quét khối `<x:xmpmeta>...</x:xmpmeta>` hoặc thuộc tính `drone-dji:*`, trích xuất đủ 9 trường:
     - `RelativeAltitude` (fallback về `planned_altitude_m`), `LRFTargetDistance` (`Option<f64>`), `GimbalYawDegree`, `GimbalPitchDegree`, `RtkFlag` (mặc định `50`), `DewarpFlag` (`dewarp_applied_in_camera`), `GpsLatitude`, `GpsLongitude`, và `DewarpData`.
   - **Đọc kích thước JPEG SOF thật (`extract_jpeg_dimensions`):** Quét các marker `SOF0..SOF15` trực tiếp từ luồng nhị phân JPEG để lấy `(W, H)` thật của từng ảnh, phục vụ quy đổi chính xác gốc tọa độ tâm quang học DJI (tính từ tâm cảm biến) sang chuẩn góc trên-trái OpenCV theo `DATA_CONTRACT.md §2.2`:
     $$cx_{\text{opencv}} = \frac{W}{2} + cx_{\text{dewarp}}, \qquad cy_{\text{opencv}} = \frac{H}{2} + cy_{\text{dewarp}}$$
2. **Ghép cặp tất định & Giao dịch PostGIS nguyên tử (`persist_image_pairs`):**
   - Gom nhóm theo `stem` trong `BTreeMap` để đánh số `strip_sequence_idx = 1..=N` có thứ tự tất định.
   - Trong **1 PostgreSQL Transaction**, chèn toàn bộ cặp ảnh vào `raw_image_pairs`, đồng thời chuyển tọa độ WGS84 `(lon, lat)` sang `UTM Zone 49N (EPSG:32649)` bằng `ST_Transform(ST_SetSRID(ST_MakePoint($14, $15), 4326), 32649)` và dùng `RETURNING ST_X(camera_center_geom), ST_Y(camera_center_geom)` lấy ngay `gps_x_utm, gps_y_utm` cho bước điều phối tiếp theo.
   - Cập nhật trạng thái chiến dịch sang `'PROCESSING'` (nếu đẩy Redis) hoặc `'UPLOADED'`.
3. **Đẩy Job Dải bay sang Redis Queue (`dispatch_strip_job_to_redis`):**
   - Đóng gói JSON chuẩn `DATA_CONTRACT.md §4.2` gồm `job_id`, `campaign_id`, `plant_id`, `plant_code`, `uav_camera_model`, `strip_id`, **`is_final_strip`** (mặc định `true`, bật/tắt được từ UI để Worker kích hoạt đối soát dọn "bóng ma CSDL" khi xong dải cuối), `env_params` (đủ 6 tham số vật lý) và mảng `image_pairs`, sau đó `RPUSH` vào `queue:solargis:strip_inspection_jobs`.
4. **Mở luồng tài nguyên tĩnh & Đồng bộ Ortho (`REAL_AI`):**
   - Gắn route tĩnh `.nest_service("/data/crops", ServeDir::new(crops_dir))` (cùng proxy `/data/crops/` trong `Trunk.toml`) để Web hiển thị ảnh cắt lỗi thật do Worker sinh ra.
   - Đăng ký `spawn_redis_pubsub_bridge` lắng nghe đồng thời `pubsub:solargis:campaign_events` và **`pubsub:solargis:ortho_events`** để xóa cache tile khi Module 1 cập nhật thêm tấm pin khôi phục vùng méo.

---

## 4. KẾT QUẢ THỰC NGHIỆM & ĐỐI CHỨNG `4.3B` (`08/12/2026` & `10/12/2026`)

### 4.1. Thực nghiệm Upload Đa luồng `500` Cặp Ảnh & Kích thước WASM Release (`08/12/2026`)
Nguồn dữ liệu đo lưu tại [week4_upload_and_history_benchmark.json](metrics/week4_upload_and_history_benchmark.json) (thực thi qua [benchmark_week4_upload_and_history.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_upload_and_history.py)):

| Hạng mục đo kiểm | Ngữ cảnh / Cấu hình thử nghiệm | Kết quả đo thực tế | Đánh giá |
| :--- | :--- | :--- | :---: |
| **1. Upload Đa luồng `Axum + Tokio` (`POST /api/campaigns/:id/upload`)** | `500` cặp ảnh fixture tổng hợp (`1.000` tệp `~3,6–4 KB/tệp` gắn XMP DJI, không có JPEG SOF thật; **`dispatch_redis=false`**) $\rightarrow$ ghi đĩa + parse XMP + Transaction PostGIS *(cô lập chi phí metadata/DB, chưa gồm `RPUSH` Redis hay upload ảnh DJI thật `4–8 MB/tệp`)* | - Thời gian xử lý phía Server: **`925,49 ms`**<br>- Thời gian toàn trình HTTP: **`949,37 ms`**<br>- Thông lượng: **`540,3 cặp/giây`** (`~1.080+ tệp/giây`)<br>- Độ chính xác bóc tách: `Dewarp = 500/500`, `RTK Fix = 500/500` | **ĐẠT (FIXTURE NHỎ)** |
| **2. Cảnh báo Sơ bộ Vật lý IEC (`POST /api/campaigns`)** | Tạo đợt bay với bức xạ $G_{\text{POA}} = 580\text{ W/m}^2 < 600$ và độ cao danh nghĩa `31,0 m` (`DJI_ZH20T`) | `low_irradiance_warning = true`, `gsd_thermal_cm = 2,76 cm/px` *(`31,00 m` danh định; `30,99 m` thực địa TN19 là `2,75 cm/px`)* | **ĐẠT `100%`** |
| **3. Dung lượng Gói WASM Frontend (`--release` & `wasm-opt -Oz`)** | Biên dịch `crates/solar_frontend` sang `wasm32-unknown-unknown --release` *(đối chiếu trước và sau `wasm-opt -Oz` từ [week6_wasm_size_benchmark.json](metrics/week6_wasm_size_benchmark.json))* | - Trước `-Oz`: **`3.030.832 B` (`2,89 MiB`)** raw / **`678.859 B` (`662,95 KiB`)** gzip<br>- Sau `wasm-opt -Oz`: **`1.014.018 B` (`990,25 KiB`)** raw / **`352.168 B` (`343,91 KiB`)** gzip-6 (**`-66,5%`** raw) | **ĐẠT** |

### 4.2. Thực nghiệm Đối chứng Kiến trúc `4.3B` (`10/12/2026`, `0` lỗi)
Thực hiện bằng kịch bản [benchmark_week4_3b_comparisons.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_3b_comparisons.py) (lưu tại [week4_3b_comparison_benchmark.json](metrics/week4_3b_comparison_benchmark.json)) trên ô tile vận hành thực tế **`Z18`** (`/api/tiles/1/18/210335/122697.mvt`, chứa **`7.812` tấm pin** thuộc kho `36.739` tấm `TN19`):

| Nhóm đối chứng | Phương án đo kiểm | Kích thước gói | Thông lượng (`req/s`) | Độ trễ `P50` / `P95` / `P99` (Mean) | Tỷ lệ vượt trội (`SolarGIS`) |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Tầng HTTP Backend** (`500` **request tổng**, `concurrency = 50`, `0` lỗi) | **Rust `Axum` (`solar_backend` Release + Cache)** | `655,6 KB` (`655.551 B`) | **`319,45 req/s`** | **`148,9 / 172,8 / 252,0 ms`** (`149,1 ms`) | **Phương án chọn (`0` lỗi)** |
| | Python `FastAPI` (`Uvicorn` + Cache RAM 1:1) | `655,9 KB` (`655.851 B`) | `201,04 req/s` | `232,8 / 293,2 / 440,9 ms` (`236,6 ms`) | **So sánh ngang hàng:** Axum nhanh hơn **`1,59×`**, giảm `P99` **`42,8%`** |
| | Python `FastAPI` (`Uvicorn` + Pool 8 kết nối PostGIS) | `640,6 KB` (`640.608 B`) | `44,84 req/s` | `1.093,0 / 1.214,9 / 1.755,4 ms` (`1.064,8 ms`) | *Tham khảo khác cache:* Axum+Cache nhanh hơn `7,12×`, giảm `P95` `7,03×` |
| **Tầng CSDL Không gian** (`50` lượt, `7.812` đa giác) | **PostGIS `ST_AsMVT` (`GIST`, Protobuf nhị phân)** | **`640,6 KB`** (`640.608 B`) | — | **`98,8 / 110,1 ms`** (`101,0 ms`) | **Nhỏ hơn `3,55×` & nhanh hơn `1,78×`** |
| | MongoDB `2dsphere` (`$geoIntersects`, GeoJSON) | `2.277,1 KB` (`2.277.134 B`) | — | `174,0 / 213,8 ms` (`179,7 ms`) | Nặng hơn `3,55×`, `P95` cao hơn **`94,2%`**, thiếu ACID/Trigger |

> *Ghi chú kiểm toán minh bạch cho `4.3B`:* Phép đo HTTP sử dụng **tổng `500` requests ở `concurrency = 50`** (không phải tải ép cố định `500 req/s`). Tỷ lệ chênh lệch kích thước gói tin giữa `Axum cached` (`655.551 B`), `FastAPI cached` (`655.851 B`) và `PostGIS direct` (`640.608 B`, chênh `~2,3%`) sẽ được giải mã MVT (`mvt_id`, số feature, thuộc tính) kiểm chứng tương đương trong đợt kiểm thử Tuần 5.

Đồng thời trong tuần 4, hồ sơ [PTTKHT_Buoc1_2_3_UseCase_ERD.md](../../pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md) đã được chuẩn hóa đầy đủ **Bảng Phân tích Mối quan hệ Thực thể (`1:N`)**, **Từ điển Dữ liệu Chi tiết 7 Bảng PostGIS**, và **Bảng Khảo sát Tầng 1 Công bố Quốc tế (`TechEmpower / OGC MVT v2.1 / Typst`)** phục vụ trực tiếp cho Chương 2 và Chương 3 quyển ĐATN.
