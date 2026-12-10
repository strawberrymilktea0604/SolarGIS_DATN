# BÁO CÁO TỔNG KẾT KỸ THUẬT TUẦN 4 — MODULE 3 (`07/12/2026` – `13/12/2026`)
## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường / Khoa / Bộ môn:** Trường Đại học Xây dựng Hà Nội (HUCE) — Khoa Công nghệ Thông tin — Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Phân hệ phụ trách:** **Module 3 (Tỷ trọng `34%` — Thành viên 3)**
- **Phạm vi báo cáo:** Hoàn thành **Đầu việc 4.3** (*API Quản lý Chiến dịch Bay đủ 4 tham số IEC TS 62446-3 & Luồng Upload Đa luồng Rust Axum*) và **Đầu việc 5.3** (*Giao diện Chẩn đoán Chi tiết từng `module_id` & Chuyển đổi Lịch sử Đợt bay Không bị "Bóng ma Trạng thái"*), cùng kiểm thử thực nghiệm trên `PostGIS 16-3.4`, `Redis 7`, `Rust Axum` (Release) và `Leptos WASM + MapLibre WebGL`.

---

## 1. TỔNG QUAN CÁC HẠNG MỤC ĐÃ HOÀN THÀNH

| Mã hạng mục | Hạng mục công việc | Tệp mã nguồn đã hoàn thiện trong Repo | Trạng thái |
| :---: | :--- | :--- | :---: |
| **`4.3A`** | **API Quản lý Chiến dịch Bay (`POST /api/campaigns`, `GET /api/plants/:key/campaigns`, `DELETE .../empty`):** Lưu đủ 4 tham số hiệu chỉnh bức xạ của **DJI Thermal SDK (`dirp`)** (`emissivity`, `reflected_temp_c`, `relative_humidity_pct`, `ambient_temp_c`), bức xạ $G_{\text{POA}}$, tốc độ gió, tính `gsd_thermal_cm`, cảnh báo `low_irradiance_warning` khi $G_{\text{POA}} < 600\text{ W/m}^2$ và kiểm tra độ phân giải chuẩn cell $\ge 5 \times 5\text{ px/cell}$ trên giao diện. | - [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [campaign_modal.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/campaign_modal.rs)<br>- [gsd_iec_badge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/gsd_iec_badge.rs) | **Hoàn thành 100%** |
| **`4.3B`** | **Luồng Upload Đa luồng Rust `Axum` (`POST /api/campaigns/:id/upload`):** Nhận Multipart lên tới `512 MB`, xử lý ghi tệp & bóc tách **DJI XMP** bất đồng bộ qua `Tokio Semaphore(16)` (`RelativeAltitude`, `LRFTargetDistance`, `GimbalYawDegree`, `GimbalPitchDegree`, `RtkFlag`, `DewarpFlag`, `DewarpData`), tự ghép cặp `_W.JPG` & `_T.JPG` theo `strip_sequence_idx`, ghi `raw_image_pairs` trong 1 Transaction PostGIS (`WGS84 -> EPSG:32649`) và đẩy Job dải bay chuẩn `DATA_CONTRACT.md §4.2` sang Redis Queue. | - [solar_backend/src/main.rs](../../../modules/module3_digital_twin_app/crates/solar_backend/src/main.rs)<br>- [left_sidebar.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/left_sidebar.rs)<br>- [api.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/api.rs) | **Hoàn thành 100%** |
| **`5.3A`** | **Giao diện Chẩn đoán Chi tiết (`RightInspectorDrawer`) & Hậu kiểm QC (`PATCH /api/inspections/:log_id/qc`):** Trình bày 5 phần thông tin cho từng `module_id` (Định vị & IEC CoA badge, Dual-Crop Thermal IR vs RGB + `bbox_thermal_px`, Đo lường $\Delta T_{\text{measured}}$ / $\Delta T_{\text{norm}}$, Chỉ số hình học AI `Spatial IoU` / `Centroid Error` / `Hungarian Margin` / `Anchoring Mode`, và Quy trình QC `HumanConfirmed / HumanCorrected / QcRejected` cập nhật tức thì qua `upsert_single_module_state`). Bổ sung theo dõi diễn tiến $\Delta(\Delta T_{\text{norm}})$ và bảng **Online QC Precision**. | - [inspector_drawer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/inspector_drawer.rs)<br>- [dual_crop_viewer.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/dual_crop_viewer.rs)<br>- [coa_badge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/domain/coa_badge.rs) | **Hoàn thành 100%** |
| **`5.3B`** | **Chuyển đổi Lịch sử Đợt bay Không Bị "Bóng ma Trạng thái" & Bộ lọc WASM Issue #6213:** Triệt tiêu 100% Ghost State bằng `map.removeFeatureState({ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' })`, cô lập biểu thức tô màu & viền giữa `is_latest=true` (`coalesce(feature-state, get(current_coa_class), 1)`) với `is_latest=false` (`coalesce(feature-state, 1)`), và lọc tuyến tính `Vec<f64>` trong RAM WASM trước khi truyền `['in', ['id'], ['literal', ...]]` (và `['!', ['in', ['id'], ...]]` cho riêng `CoA 1`). | - [maplibre_bridge.js](../../../modules/module3_digital_twin_app/crates/solar_frontend/js/maplibre_bridge.js)<br>- [map_bridge.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/map_bridge.rs)<br>- [map_hud_overlays.rs](../../../modules/module3_digital_twin_app/crates/solar_frontend/src/components/layout/map_hud_overlays.rs) | **Hoàn thành 100%** |

---

## 2. GIẢI THÍCH CÁCH MODULE 3 VÀ HAI TASK TUẦN 4 ÁP DỤNG HIỆU QUẢ KIẾN THỨC TRÍ TUỆ NHÂN TẠO

Khi đánh giá đóng góp Khoa học Máy tính của **Module 3** bên cạnh các mô hình học sâu ở Module 1–2, 2 task tuần 4 trực tiếp giải quyết bài toán **AI Systems / MLOps & Human-in-the-Loop AI** — giúp các mô hình AI vận hành đáng tin cậy ở quy mô `145.979` tấm pin:

1. **Kiểm soát chất lượng dữ liệu đầu vào theo ràng buộc vật lý (*Physics-Informed Data Validation / Chống GIGO*):**
   - AI 2B suy luận trên trường nhiệt bức xạ tuyệt đối từ `DJI Thermal SDK (dirp)`. Khi API `POST /api/campaigns` khóa đủ 4 tham số vật lý (`emissivity`, `reflected_temp_c`, `relative_humidity_pct`, `ambient_temp_c`), kiểm định ngưỡng bức xạ $G_{\text{POA}} \ge 600\text{ W/m}^2$ (`low_irradiance_warning`) và độ phân giải GSD $\ge 5 \times 5\text{ px/cell}$, tầng Backend + Frontend đóng vai trò **cổng kiểm định vật lý trước suy luận (Pre-Inference Quality Gate)** nhằm ngăn hiện tượng *Domain Shift* và suy giảm tỷ số tín hiệu trên nhiễu (SNR) làm sai lệch phân hạng `CoA 1 / 2 / 3`.
2. **Điều phối suy luận AI bất đồng bộ theo cấu trúc dải bay (*Strip-Aware Producer–Consumer AI Serving*):**
   - Thuật toán **Bidirectional Strip Homography** và **Multi-View Deduplication** ở Module 2 đòi hỏi nhận trọn chuỗi ảnh liên tiếp trong cùng một dải bay `strip_id` kèm metadata cảm biến EXIF/XMP (`Recorded AGL`, `LRF Target Distance`, `Gimbal Yaw/Pitch`, `RTK Flag`, `DewarpData`).
   - Luồng Upload đa luồng bằng `Tokio Semaphore` trong Rust Axum tách bạch hoàn toàn tầng I/O chịu tải cao khỏi tầng suy luận GPU/Python Worker, gom nhóm theo dải bay và chuyển tiếp qua Redis Queue, giúp hệ thống không nghẽn HTTP khi tải hàng trăm cặp ảnh cùng lúc.
3. **Trí tuệ nhân tạo có khả năng giải thích (*Explainable AI — XAI*) & Sàng lọc độ bất định (*Uncertainty Triage*):**
   - Trong môi trường công nghiệp có rủi ro an toàn (`CoA 3`), kỹ sư O&M cần bằng chứng đối chứng chứ không chỉ nhãn dự đoán hộp đen. `RightInspectorDrawer` hiển thị song song **Dual-Crop Thermal IR + RGB** (loại trừ báo động giả do bóng râm, phân chim, lá cây) cùng các thước đo độ bất định của chuỗi AI: `confidence`, `spatial_iou`, `centroid_error_cm`, `hungarian_margin`, `anchoring_mode`, và `observation_count`. Các ca có biên quyết định thấp được định tuyến vào hàng đợi **`PENDING_QC`**.
4. **Học chủ động có con người tham gia (*Human-in-the-Loop — HITL*) & Theo dõi suy thoái theo thời gian (*Temporal AI Consistency*):**
   - Thao tác `HUMAN_CONFIRMED`, `HUMAN_CORRECTED` (`corrected_module_id`), và `QC_REJECTED` không chỉ cập nhật tức thì WebGL qua Trigger PostGIS mà còn tính trực tiếp **Precision thực địa (Online QC Eval)** và tích lũy tập nhãn chuẩn (*Hard Negatives* & lỗi lệch gán cột) cho vòng tái huấn luyện AI.
   - Cơ chế chuyển đổi lịch sử không Ghost State kết hợp tính tự động độ chênh $\Delta(\Delta T_{\text{norm}})$ giữa 2 đợt bay gần nhất giúp theo dõi xu hướng leo thang suy thoái nhiệt trên từng `module_id` qua thời gian.

---

## 3. KIẾN TRÚC KỸ THUẬT CHI TIẾT CỦA HAI TASK

### 3.1. Đầu việc 4.3 — Luồng Upload Đa luồng & Bóc tách DJI XMP trong Rust `Axum`
1. **Đọc đồng thời Multipart & Bóc tách XMP (`parse_dji_xmp_metadata`):**
   - Từng tệp tải lên được đưa vào `tokio::spawn` giới hạn bởi `Arc<tokio::sync::Semaphore::new(16)>`, vừa ghi bất đồng bộ xuống `{UPLOAD_DIR}/{plant_code}/{campaign_id}/`, vừa quét vùng header `<x:xmpmeta>` (`<= 256 KB` đầu tệp) để trích trực tiếp `RelativeAltitude`, `LRFTargetDistance`, `GimbalYawDegree`, `GimbalPitchDegree`, `RtkFlag`, `DewarpFlag`, `DewarpData` (`fx, fy, cx_opencv, cy_opencv, k1, k2, p1, p2, k3`), và `GpsLatitude/GpsLongitude`.
2. **Ghép cặp tự động & Lưu nguyên tử vào PostGIS:**
   - Chuẩn hóa tên gốc (`_W`/`_V` là RGB, `_T`/`_IR` là Thermal) trong `BTreeMap` để đánh số `strip_sequence_idx = 1..=N` có thứ tự tất định.
   - Toàn bộ các cặp ảnh được ghi trong **1 PostgreSQL Transaction**, tự động quy đổi tọa độ `WGS84 (4326)` $\rightarrow$ `UTM Zone 49N (32649)` bằng `ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 32649)` và trả về `gps_x_utm, gps_y_utm` để đóng gói JSON Job đẩy vào Redis `queue:solargis:strip_inspection_jobs`.

### 3.2. Đầu việc 5.3 — Chống "Bóng ma Trạng thái" & Bộ lọc WASM Tuyến tính
1. **Cô lập 3 lớp khi chuyển đổi đợt bay lịch sử (`apply_campaign_fault_states`):**
   - **Lớp 1 (Xóa sạch `feature-state` cũ):** Gọi `mapInstance.removeFeatureState({ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' })` và làm rỗng tập `activeFeatureStateIds`, sau đó khôi phục riêng khóa `selected` nếu người dùng đang mở Inspector.
   - **Lớp 2 (Phân tách biểu thức tô màu & viền `effectiveCoaExpression`):**
     - Khi `is_latest == true`: dùng `["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"], 1]`.
     - Khi `is_latest == false` (đợt bay lịch sử): dùng `["coalesce", ["feature-state", "coa_class"], 1]` để mọi tấm pin khỏe mạnh tại đợt bay cũ luôn nhận `1` (`CoA 1`), tuyệt đối không bị lộ màu lỗi của đợt mới nhất trong `.mvt`.
   - **Lớp 3 (Trigger PostGIS `MAX(flight_date)`):** Đảm bảo việc upload bổ sung hoặc sửa một đợt bay cũ không bao giờ ghi đè `solar_modules.current_coa_class` của đợt bay mới nhất.
2. **Lọc WASM Linear Memory (`filter_modules_on_webgl` — Lách MapLibre Issue #6213):**
   - Do `map.setFilter` không hỗ trợ biểu thức `["feature-state", ...]`, Rust WASM duyệt tuyến tính mảng `fault_cache` trong RAM tạo `Vec<f64>` các `mvt_id` khớp điều kiện (`CoA 2`, `CoA 3`, `PENDING_QC`, hoặc 4 lớp lỗi) để truyền `['in', ['id'], ['literal', idList]]`; riêng bộ lọc **`CoA 1 · Bình thường`** dùng `['!', ['in', ['id'], ['literal', faultIds]]]` để ẩn các tấm đang lỗi mà không phải tải hàng chục nghìn ID lành vào câu lọc JS.

---

## 4. KẾT QUẢ KIỂM THỬ & ĐO LƯỜNG THỰC TẾ (`08/12/2026`)

Các phép đo dưới đây được thực thi trực tiếp với `solar_backend.exe` (biên dịch `--release`), `PostGIS 16-3.4`, `Redis 7`, và kịch bản [benchmark_week4_upload_and_history.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_upload_and_history.py) (lưu tại [week4_upload_and_history_benchmark.json](metrics/week4_upload_and_history_benchmark.json)):

| Hạng mục đo kiểm | Ngữ cảnh / Quy mô kiểm thử | Kết quả đo thực tế | Đánh giá |
| :--- | :--- | :--- | :---: |
| **1. Upload đa luồng `Axum + Tokio` (`POST /api/campaigns/:id/upload`)** | `500` cặp ảnh (`1.000` tệp `_W.JPG` + `_T.JPG` gắn sẵn thẻ XMP DJI `DewarpData`, `RtkFlag=50`) $\rightarrow$ ghi đĩa + parse XMP + Transaction PostGIS | - Thời gian xử lý phía Server: **`925,49 ms`**<br>- Thời gian toàn trình HTTP: **`949,37 ms`**<br>- Thông lượng: **`540,3 cặp/giây`** (`1.080+ tệp/giây`)<br>- Độ chính xác bóc tách: `Dewarp=500/500`, `RTK Fix=500/500` | **ĐẠT VƯỢT CHUẨN** |
| **2. Cảnh báo Vật lý IEC (`POST /api/campaigns`)** | Tạo đợt bay với bức xạ $G_{\text{POA}} = 580\text{ W/m}^2 < 600$ và độ cao `31m` | `low_irradiance_warning = true`, `gsd_thermal_cm = 2,75 cm/px` ($\ge 5 \times 5\text{ px/cell}$) | **ĐẠT 100%** |
| **3. Cô lập Lịch sử Đợt bay & Chống Ghost State** | Tạo đợt `T1` (`2026-04-15`, 5 module `CoA 2`) và `T2` (`2027-01-15`, 5 module khác `CoA 3`); chèn `T2` trước rồi chèn `T1` sau | - `T1` bị chặn không ghi đè `solar_modules` (`MAX=1`)<br>- `T2` giữ nguyên `CoA 3` trong `solar_modules`<br>- `GET /fault_states` trả về `is_latest=false` (T1) và `is_latest=true` (T2) trong **`29,91 ms`**; 2 tập `mvt_id` hoàn toàn rời nhau (`0%` Ghost State) | **ĐẠT 100%** |
| **4. Kích thước gói WASM Frontend (`cargo --release`)** | Biên dịch `crates/solar_frontend` sang `wasm32-unknown-unknown --release` | - Dung lượng thô `solar_frontend.wasm` (chưa chạy `wasm-opt -Oz` do môi trường offline): **`3.030.832 bytes` (`2,89 MB`)**<br>- Sau nén truyền tải `gzip`: **`678.859 bytes` (`662,95 KB`)** | **ĐẠT** |

### Ghi nhận kỹ thuật quan trọng phát hiện trong quá trình kiểm thử
- Khi xóa một chiến dịch bay đã có log bằng `DELETE FROM flight_campaigns WHERE id = ...`, ràng buộc khóa ngoại `ON DELETE CASCADE` sẽ xóa dòng cha trong `flight_campaigns` trước khi Trigger `AFTER DELETE` trên `module_inspection_logs` chạy. Do đó, câu lệnh `SELECT plant_id, flight_date FROM flight_campaigns WHERE id = p_campaign_id` bên trong hàm Trigger `fn_recompute_single_module_health` trả về `NULL` và không tự trả `solar_modules` về `CoA 1`.
- **Cách xử lý chuẩn vận hành:** Khi cần xóa một chiến dịch đã có bản ghi kiểm tra (hoặc trong kịch bản test), thực hiện `DELETE FROM module_inspection_logs WHERE campaign_id = ...` **trước** rồi mới xóa `flight_campaigns` — kiểm thử thực tế xác nhận `solar_modules` tự động khôi phục về `current_coa_class = 1` (`NORMAL`) đạt `100%`. (Lưu ý: nút **Dọn đợt bay test trống** trong UI chỉ xóa các đợt chưa có log nên không bị ảnh hưởng.)

---

## 5. CẬP NHẬT HOÀN THIỆN KHỚP NỐI TUẦN 4–5 & HỒ SƠ ĐỐI CHỨNG `4.3B` (`08/12/2026`)

Sau phiên kiểm toán chéo với [DATA_CONTRACT.md](../../DATA_CONTRACT.md) V6.1, [DESIGN.md](../../DESIGN.md) V1.1 và [chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md](../../chuan_hoa_form_phuong_phap_luan_va_khao_sat_toan_du_an.md), các điểm khớp nối quan trọng sau đã được vá dứt điểm:

1. **Khớp nối Backend `solar_backend` $\leftrightarrow$ Worker Python (`REAL_AI`):**
   - Bổ sung bộ đọc header JPEG SOF (`extract_jpeg_dimensions`) trong `parse_dji_xmp_metadata` để quy đổi đúng gốc tọa độ quang học OpenCV `cx_opencv = W/2.0 + cx_dewarp`, `cy_opencv = H/2.0 + cy_dewarp` (khớp 100% `DATA_CONTRACT.md §2.1`), đồng bộ hệ số GSD nhiệt theo từng dòng cảm biến (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`).
   - Bổ sung trường `"is_final_strip"` (mặc định `true`, cấu hình được trên UI Upload) vào JSON đẩy Redis Queue `queue:solargis:strip_inspection_jobs` để kích hoạt đối soát dọn "bóng ma CSDL" khi hoàn tất đợt bay.
   - Gắn route tĩnh `.nest_service("/data/crops", ServeDir::new(...))` (kèm proxy `/data/crops/` trong `Trunk.toml`) và đăng ký lắng nghe thêm kênh `pubsub:solargis:ortho_events` để tự động xóa `tile_cache` ngay khi Module 1 cập nhật tấm pin vùng méo mới.
2. **Khớp nối Frontend `solar_frontend` WASM & `maplibre_bridge.js`:**
   - Sửa `DualCropViewer` căn khung viền lỗi theo tỷ lệ tương đối khớp `pad_ratio = 0.35` của ảnh cắt Nadir (`20.6% / 58.8%`) thay vì clamp tọa độ pixel gốc `640×512` sang `%`.
   - Hoàn thiện Bước 3 Đầu việc `5.3`: tự động nạp `fault_states` của đợt bay mới nhất vào `fault_cache` khi mở trang ở chế độ mặc định (`selected_campaign_id == None`), đồng bộ chuẩn kích thước cell `15,6 cm` trong `GsdIecBadge`.
   - Thêm bộ lọc **`Vùng méo PCA (Khôi phục)`** (`is_distorted_recovered = TRUE`) và đồng bộ bộ lọc lớp `modules-coa3-heatmap` theo `fault_cache` khi xem đợt bay lịch sử (triệt tiêu hoàn toàn Ghost Heatmap).
3. **Hoàn thiện Hồ sơ `4.3B` & Kết quả Đo Đối chứng Thực nghiệm (`10/12/2026`, `0` lỗi):**
   - Đã bổ sung **Bảng Phân tích Mối quan hệ Thực thể (`1:N`)**, **Từ điển Dữ liệu Chi tiết 7 Bảng PostGIS**, và **Bảng Khảo sát Tầng 1 Công bố Quốc tế (`TechEmpower / OGC MVT v2.1 / Typst`)** vào [PTTKHT_Buoc1_2_3_UseCase_ERD.md](../../pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md).
   - Kết quả chạy thực tế [benchmark_week4_3b_comparisons.py](../../../modules/module3_digital_twin_app/scripts/benchmark_week4_3b_comparisons.py) (lưu tại [week4_3b_comparison_benchmark.json](metrics/week4_3b_comparison_benchmark.json)) trên ô tile vận hành `Z18` (`7.812` tấm pin thuộc kho `36.739` tấm `TN19`, `500` requests, `concurrency = 50`, `0` lỗi):

| Nhóm đối chứng | Phương án đo kiểm | Dung lượng gói tin | Thông lượng (`req/s`) | Độ trễ `P50` / `P95` / `P99` | Tỷ lệ vượt trội (`SolarGIS`) |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Backend HTTP (`500` req, `c=50`)** | **Rust `Axum` (`solar_backend` Release + Cache)** | `655,6 KB` | **`319,45 req/s`** | **`148,9 / 172,8 / 252,0 ms`** | **Chuẩn chọn (`0` lỗi)** |
| | Python `FastAPI` (`Uvicorn` + Cache RAM 1:1) | `655,9 KB` | `201,04 req/s` | `232,8 / 293,2 / 440,9 ms` | Axum nhanh hơn **`1,59×`**, giảm `P99` **`42,8%`** |
| | Python `FastAPI` (`Uvicorn` + Pool 8 kết nối PostGIS) | `640,6 KB` | `44,84 req/s` | `1.093,0 / 1.214,9 / 1.755,4 ms` | Axum nhanh hơn **`7,12×`**, giảm `P95` **`7,03×`** |
| **CSDL Không gian (`50` lượt, `7.812` tấm)** | **PostGIS `ST_AsMVT` (`GIST`, Protobuf nhị phân)** | **`640,6 KB`** | — | **`98,8 / 110,1 ms`** *(Mean `101,0 ms`)* | **Giảm `3,55×` dung lượng & nhanh hơn `1,78×`** |
| | MongoDB `2dsphere` (`$geoIntersects`, GeoJSON) | `2.277,1 KB` (`2,28 MB`) | — | `174,0 / 213,8 ms` *(Mean `179,7 ms`)* | Chậm hơn `1,78×` (`P95` cao hơn `94,2%`), thiếu ACID/Trigger |
