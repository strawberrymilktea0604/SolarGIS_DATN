# PHIẾU GIAO NHIỆM VỤ ĐỒ ÁN TỐT NGHIỆP (`MẪU ĐATN-01`)

- **Trường:** Trường Đại học Xây dựng Hà Nội (HUCE)
- **Khoa:** Công nghệ Thông tin — **Bộ môn:** Khoa học Máy tính
- **Ngành đào tạo:** Khoa học Máy tính — **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (`7724162` – `14` tín chỉ)
- **Quy chiếu biểu mẫu:** `Mẫu ĐATN-01` (Ban hành kèm theo Quyết định số `483/QĐ-ĐHXDHN` ngày `20/03/2026`)
- **Bản định dạng in ấn Word (`.docx`):** [Mau_DATN_01_Phieu_Giao_Nhiem_Vu.docx](./Mau_DATN_01_Phieu_Giao_Nhiem_Vu.docx)

---

## I. THÔNG TIN NHÓM SINH VIÊN THỰC HIỆN & GIẢNG VIÊN HƯỚNG DẪN

| TT | Họ và tên sinh viên | Mã số SV | Lớp | Email học vụ / Liên hệ | Phân hệ độc lập & Tỷ trọng |
| :-: | :--- | :---: | :---: | :--- | :--- |
| **1** | **Phạm Hồng Thái** *(Nhóm trưởng)* | `0127067` | `[Điền Lớp]` | `0127067@st.huce.edu.vn` | **Module 1 (`33%`):** Pipeline AI 1 Ortho-OBB, Nội suy PCA & `spatial_grid_index`, `PMTiles` |
| **2** | **Lã Minh Khánh** | `4004267` | `[Điền Lớp]` | `4004267@st.huce.edu.vn` | **Module 2 (`33%`):** Pipeline AI 2A/2B, `DJI Thermal SDK`, Chuẩn `IEC 62446-3` & `Strip Homography` |
| **3** | **Nguyễn Hải Cường** | `[Điền MSSV]` | `[Điền Lớp]` | `nguyenhaicuong1707@gmail.com` | **Module 3 (`34%`):** PTTKHT 6 bước, CSDL `PostGIS 7 bảng` & Web `100% Full-Stack Rust` |

- **Giảng viên hướng dẫn (GVHD):** `[Họ hàm, Học vị, Họ và tên GVHD]` — Bộ môn Khoa học Máy tính, Khoa CNTT.

---

## II. NỘI DUNG NHIỆM VỤ ĐỒ ÁN TỐT NGHIỆP

### 1. Tên đề tài Đồ án tốt nghiệp
- **Tiếng Việt:** *Xây dựng hệ thống Bản sao số (Digital Twin) tích hợp Trí tuệ nhân tạo nhận diện tấm pin biến dạng và định vị khuyết tật nhiệt từ dữ liệu UAV phục vụ quản lý vận hành nhà máy điện mặt trời.*
- **Tiếng Anh:** *Building an AI-Integrated Digital Twin System for Distorted Solar Panel Detection and UAV Thermal Defect Localization in Photovoltaic Plant Operations and Maintenance.*

### 2. Các dữ liệu ban đầu và tài liệu chính
- Bộ cơ sở dữ liệu bản đồ số `.gpkg` (`148.899` tấm pin trên hệ quy chiếu phẳng `EPSG:32649`) và ảnh trực giao `.tif` của **04 nhà máy điện mặt trời tại Ninh Thuận** (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`) cùng dữ liệu bay khảo sát thực tế ở các độ cao `87m`, `42m`, `39m`, `35m`, `31m`, `30m`, `20m` (cặp ảnh lẻ RGB `_W.JPG` và ảnh nhiệt bức xạ 16-bit R-JPEG `_T.JPG` thu từ cảm biến `DJI Zenmuse H20T`, `DJI Mavic 2 Enterprise Advanced`, `DJI Zenmuse P1`).
- Tiêu chuẩn quốc tế **IEC TS 62446-3:2017** (*Photovoltaic (PV) systems – Requirements for testing, documentation and maintenance – Part 3: Photovoltaic modules and plants – Outdoor infrared thermography*) và báo cáo kỹ thuật **IEA PVPS Task 13**.

### 3. Nội dung các phần thuyết minh và tính toán (Phân chia cân bằng `33% – 33% – 34%` theo Điều 7 – QĐ `483/QĐ-ĐHXDHN`)
- **Phần chung (Cả nhóm phối hợp):**
  - Khảo sát nghiệp vụ quản lý vận hành & bảo trì (O&M) nhà máy điện mặt trời theo chuẩn IEC TS 62446-3:2017; xác định bài toán Đầu vào – Đầu ra trên 04 trang trại Ninh Thuận; ký kết Hợp đồng Giao tiếp Dữ liệu Liên Module (`DATA_CONTRACT.md`); tích hợp hệ thống End-to-End và thực nghiệm tổng thể.
- **Sinh viên 1 — Phạm Hồng Thái (`Module 1 – 33%`):**
  - Khai thác bộ tệp `.gpkg` của 04 trang trại; xây dựng thuật toán quét phát hiện vùng khuyết và tự động nội suy khung bù vùng tấm pin bị méo do đường ghép ảnh Ortho (seamline) theo **Hệ trục nội tại PCA khóa hướng từng hàng (`Row-Wise Covariance Orientation-Locked PCA`)** kết hợp phân cụm không gian `DBSCAN`.
  - Tạo bộ dữ liệu mảnh cắt Ortho `1024 × 1024` kèm phép biến đổi giả lập đường ghép mảnh (`SeamlineShift` + `ElasticTransform`), khảo sát 04 họ kiến trúc & 02 chế độ khởi tạo trên `Stratified Subset`, huấn luyện mới hoàn toàn mô hình **AI 1 (`Ortho-OBB Detector`)** và tối ưu sang `ONNX Runtime`.
  - Xây dựng gói thư viện không gian dùng chung **`spatial_grid_index`** (`STRtree` / `cKDTree`, hàm trích xuất điểm neo biên hai đầu dải bay `get_block_string_boundary_landmarks`, thuật toán nắn lưới tô-pô `Topological Snapping` và mạng lò xo đàn hồi `Elastic Mass-Spring Regularization`).
  - Xuất bản đồ nền trực giao đa mức zoom **`XYZ WebP Raster Tiles` (`--xyz --exclude -z 15-21`)** đóng gói thành tệp tĩnh **`.pmtiles`** cho cả 04 nhà máy.
- **Sinh viên 2 — Lã Minh Khánh (`Module 2 – 33%`):**
  - Khôi phục siêu dữ liệu EXIF/XMP từ ảnh UAV gốc, tính đa giác vùng phủ mặt đất (`Camera Ground Footprint`) và chia tập dữ liệu ảnh lẻ RGB & ảnh nhiệt theo **dải đệm không gian cách ly `15m` (`0%` rò rỉ dữ liệu)**.
  - Tích hợp thư viện gốc **`DJI Thermal SDK (dirp)`** giải mã ma trận nhiệt độ bức xạ 16-bit R-JPEG với đủ 04 tham số vật lý (`emissivity = 0.85`, `distance = min(agl, 25.0m)`, `humidity`, `reflection`), phân tích ngưỡng độ phân giải quang học $5 \times 5\text{ px/cell}$ (Phụ lục A.1 IEC TS 62446-3), chuẩn hóa $\Delta T_{\text{norm}}$ về $1000\text{ W/m}^2$ và phân hạng **`CoA 1 / CoA 2 / CoA 3`**.
  - Khử méo ống kính **`DewarpData`** (chuyển gốc tâm cảm biến $(W/2, H/2)$ và truyền ma trận chiếu **`P=K`** trong `cv2.undistortPoints`); khảo sát 04 họ mô hình & 02 chế độ khởi tạo, huấn luyện mới hoàn toàn **AI 2A** (nhận diện tấm pin ảnh lẻ RGB) và **AI 2B** (phát hiện 04 lớp lỗi nhiệt `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit` với `OBB Copy-Paste` + `Class-Weighted Focal Loss`).
  - Xây dựng ma trận ghép cặp đồng trục `Dual-sensor Homography` đa độ cao (`31m`, `35m`, `42m`), phép chiếu không gian **`8-DoF DLT Homography`** có nội suy song phương hai đầu dải bay (**`Bidirectional Strip Anchoring`** `4-DoF/6-DoF` liên khung + chuẩn hóa Hartley), thuật toán ghép cặp tối ưu **`Hungarian Hai Ngưỡng`** và gom cụm khử trùng lặp đa góc nhìn (**`Multi-View Deduplication`**) định vị chính xác vào mã `module_id`.
- **Sinh viên 3 — Nguyễn Hải Cường (`Module 3 – 34%`):**
  - Phân tích và thiết kế hệ thống chuẩn 06 bước **PTTKHT** (Cây chức năng FDD, 07 Use Cases, ERD 07 bảng chuẩn 3NF, Sơ đồ Activity, Sequence bất đồng bộ & Kiến trúc 04 tầng Clean Architecture).
  - Thiết kế và triển khai CSDL không gian **`PostgreSQL 16 / PostGIS 3.4`** gồm 07 bảng (`EPSG:32649`), khóa nguyên `mvt_id BIGSERIAL`, chỉ mục không gian R-Tree `GIST`, **Trigger đồng bộ ngược an toàn thời gian (`MAX(flight_date)`)** bắt đủ `INSERT / UPDATE / DELETE` và hàm truy vấn Vector Tiles động **`ST_AsMVT` (`mvt_id_prop`, `margin => 64.0/4096.0`)**.
  - Xây dựng phần mềm Quản trị Bản sao số kiến trúc **`100% Full-Stack Rust`** gồm `solar_shared`, Backend hiệu năng cao `solar_backend` (`Axum + Tokio + SQLx + Redis Queue/PubSub SSE` + xuất biên bản bảo trì PDF chuẩn IEC TS 62446-3 bằng **`Typst`** trong `tokio::task::spawn_blocking`) và giao diện `solar_frontend` (`Leptos CSR/WASM + Trunk` kết nối `MapLibre GL JS WebGL` đạt **`60 FPS`**, triệt tiêu lỗi *Ghost State* bằng `removeFeatureState` khi đối sánh lịch sử các đợt bay).

### 4. Các bản vẽ và sản phẩm phần mềm cần nộp
- Quyển Báo cáo thuyết minh ĐATN ($\le 150$ trang A4 theo Điều 8 – QĐ `483/QĐ-ĐHXDHN`) kèm bộ bản vẽ 06 bước PTTKHT và lưu đồ thuật toán AI / Ánh xạ không gian.
- Mã nguồn hoàn chỉnh của 03 Module (`solargis-digital-twin-rust`), gói thư viện `spatial_grid_index`, bộ tệp `.gpkg` & `.pmtiles` của 04 nhà máy, bộ trọng số huấn luyện mới (`.pt`, `.onnx`) và hệ thống Docker Compose chạy thực tế.

### 5. Thời gian thực hiện
- **Ngày giao nhiệm vụ:** `16/11/2026`
- **Ngày hoàn thành nộp báo cáo:** `17/01/2027`

---

## III. XÁC NHẬN CAM KẾT CỦA NHÓM SINH VIÊN

- **Sinh viên 1 (Module 1 – 33%):** Phạm Hồng Thái *(Đã ký xác nhận)*
- **Sinh viên 2 (Module 2 – 33%):** Lã Minh Khánh *(Đã ký xác nhận)*
- **Sinh viên 3 (Module 3 – 34%):** Nguyễn Hải Cường *(Đã ký xác nhận)*
