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
| **1** | **Phạm Hồng Thái** | `0127067` | `67CS` | `0127067@st.huce.edu.vn` | **Module 1 (`33%`):** Pipeline AI 1 Ortho-OBB, Nội suy PCA & `spatial_grid_index`, `PMTiles` |
| **2** | **Lã Minh Khánh** *(Nhóm trưởng)* | `4004267` | `67CS` | `4004267@st.huce.edu.vn` | **Module 2 (`33%`):** Pipeline AI 2A/2B, `DJI Thermal SDK`, Chuẩn `IEC 62446-3` & `Strip Homography` |
| **3** | **Nguyễn Hải Cường** | `0174067` | `67CS` | `0174067@st.huce.edu.vn` | **Module 3 (`34%`):** PTTKHT 6 bước, CSDL `PostGIS 7 bảng` & Web `100% Full-Stack Rust` |

- **Giảng viên hướng dẫn (GVHD):** `Ths. Nguyễn Đình Quý` — Bộ môn Khoa học Máy tính, Khoa CNTT.

---

## II. NỘI DUNG NHIỆM VỤ ĐỒ ÁN TỐT NGHIỆP

### 1. Tên đề tài Đồ án tốt nghiệp (Slide chung Nhóm & 03 Quyển thuyết minh cá nhân)
- **Tên đề tài chung của Nhóm (trình bày trên Slide bảo vệ chung):**
  - *Tiếng Việt:* **Hệ thống bản sao số và trí tuệ nhân tạo đa luồng trong giám sát, định vị khuyết tật nhà máy điện mặt trời từ dữ liệu UAV.**
  - *Tiếng Anh:* *A Multi-Threaded AI-Integrated Digital Twin System for Solar Farm Monitoring and Thermal Defect Localization from UAV Data.*
- **03 Tên đề tài riêng trên Quyển thuyết minh 7 chương cá nhân (tách rõ ranh giới cá nhân trên `Hình 1.1`):**
  - **SV1 — Phạm Hồng Thái (`0127067`):** *Phát hiện tấm pin xoay hướng và tái cấu trúc tô-pô lưới bản sao số vùng biến dạng đường ghép trên ảnh trực giao UAV.*
  - **SV2 — Lã Minh Khánh (`4004267`):** *Chẩn đoán khuyết tật nhiệt theo chuẩn IEC TS 62446-3 và định vị cấp tấm pin từ cặp ảnh UAV đa cảm biến.*
  - **SV3 — Nguyễn Hải Cường (`0174067`):** *Phân tích thiết kế và xây dựng nền tảng bản sao số hiệu năng cao quản lý, giám sát khuyết tật nhà máy điện mặt trời.*

### 2. Các dữ liệu ban đầu và tài liệu chính
- Bộ cơ sở dữ liệu bản đồ số `.gpkg` (`145.979` tấm pin chuẩn V3 trên hệ quy chiếu phẳng `EPSG:32649`) và ảnh trực giao `.tif` của **04 nhà máy điện mặt trời tại Ninh Thuận** (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`) cùng dữ liệu bay khảo sát thực tế ở các độ cao `87m`, `42m`, `39m`, `35m`, `31m`, `30m`, `20m` (cặp ảnh lẻ RGB `_W.JPG` và ảnh nhiệt bức xạ 16-bit R-JPEG `_T.JPG` thu từ cảm biến `DJI Zenmuse H20T`, `DJI Mavic 2 Enterprise Advanced`, `DJI Zenmuse P1`).
- Tiêu chuẩn quốc tế **IEC TS 62446-3:2017** (*Photovoltaic (PV) systems – Requirements for testing, documentation and maintenance – Part 3: Photovoltaic modules and plants – Outdoor infrared thermography*) và báo cáo kỹ thuật **IEA PVPS Task 13**.

### 3. Nội dung các phần thuyết minh và tính toán (Phân chia cân bằng `33% – 33% – 34%` theo Điều 7 – QĐ `483/QĐ-ĐHXDHN`)
- **Phần chung (Cả 03 thành viên phối hợp — 07 nhóm việc làm chung):**
  - Khảo sát nghiệp vụ quản lý vận hành & bảo trì (O&M) nhà máy điện mặt trời theo chuẩn IEC TS 62446-3:2017; xác định bài toán Đầu vào – Đầu ra trên 04 trang trại Ninh Thuận và chốt `Mẫu ĐATN-01`.
  - Gom dữ liệu tiền sơ khai 4 nhà máy và ký kết Hợp đồng Giao tiếp Dữ liệu Liên Module (`DATA_CONTRACT.md`); tích hợp sớm Mock End-to-End 10 cặp ảnh mẫu (Tuần 3), gia cố tính đúng đắn dữ liệu/hiệu năng & thực nghiệm toàn trình `REAL_AI` 4 nhà máy nghiệm thu giữa kỳ M2 (Tuần 6).
  - Thống nhất tài sản học thuật nền tảng cho 03 quyển riêng (`Hình 1.1` khoanh ranh giới cá nhân, danh mục ký hiệu/chữ viết tắt), đóng gói `docker-compose.yml` chạy 1 lệnh (tích hợp cổng `NGINX Reverse Proxy`, phân phối bản đồ `.pmtiles` qua `Cloudflare R2` và triển khai kiểm chứng trực tuyến trên tên miền `.id.vn` song hành cùng trạm mặt đất cục bộ), kiểm thử chéo liên module, rà soát chống trùng lặp văn bản 03 quyển riêng, lập Nhật ký họp nhóm `Mẫu ĐATN-02`, thiết kế 01 bộ Slide bảo vệ chung (Slide 1–6 không nêu thuật toán) và luyện tập phản biện.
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

### 4. Kế hoạch / mốc tiến độ dự kiến (Chuẩn `Mẫu ĐATN-01` — trang 22 QĐ `483/QĐ-ĐHXDHN`)
> *Lưu ý lịch trình:* Lộ trình **9 tuần triển khai kỹ thuật tập trung (`16/11/2026` – `17/01/2027`)** của nhóm nằm trọn trong **khung 15 tuần của học phần `7724162`** (6 tuần còn lại dành cho chuẩn bị đề cương, đánh giá các mốc M1/M2, hoàn thiện thuyết minh 7 chương, phản biện và bảo vệ M3).

| STT | Kế hoạch (Khối lượng / Sản phẩm dự kiến đạt được) | Thời gian (Mốc) | Ghi chú |
| :-: | :--- | :---: | :--- |
| **1** | **Mốc M1 (Đầu kỳ — 20%):** Chốt `ĐATN-01`, `DATA_CONTRACT.md`, dữ liệu sạch 4 nhà máy (`145.979` tấm V3, `PMTiles`, split `15m` RGB/Thermal), PTTKHT 6 bước, khung Rust/PostGIS và bảng khảo sát huấn luyện `AI 1`, `AI 2A`, `AI 2B`. | Tuần 1–2 (`16/11 – 29/11/2026`) | Theo Đề cương `7724162` & Điều 23 QĐ `483` |
| **2** | **Mốc M2 (Giữa kỳ — 30%):** Nối thông Mock E2E (Tuần 3), hoàn thiện `spatial_grid_index`, `Strip Homography`, `Hungarian` + `Multi-View Deduplication`, tối ưu `ONNX`/`Typst PDF`, chạy thực nghiệm `REAL_AI` toàn trình 4 nhà máy. | Tuần 3–6 (`30/11 – 27/12/2026`) | Theo Đề cương `7724162` & Điều 24 QĐ `483` |
| **3** | **Mốc M3 (Bảo vệ — 50%):** Kiểm chứng triển khai lai (`Field GCS` + `VPS .id.vn / R2`), hoàn thiện 03 quyển thuyết minh 7 chương ($\le 150$ trang A4), `Phụ lục C/D` (`Mẫu ĐATN-02`), Slide chung & bảo vệ Hội đồng. | Tuần 7–9 & Bảo vệ (`28/12/2026 – 17/01/2027`) | Theo Đề cương `7724162` & Điều 25 QĐ `483` |

### 5. Các bản vẽ và sản phẩm phần mềm cần nộp
- **03 Quyển Báo cáo thuyết minh ĐATN viết riêng theo cấu trúc 7 chương chuẩn Bộ môn KHMT** ($\le 150$ trang A4/quyển theo Điều 8 – QĐ `483/QĐ-ĐHXDHN`, kèm Lời cam đoan phân định phần chung/riêng, `Phụ lục C` Khai báo mức độ sử dụng AI thang 0–4 và `Phụ lục D` Nhật ký thực hiện ĐATN `Mẫu ĐATN-02`) + **01 Bộ Slide bảo vệ chung của nhóm** (tuân thủ nghiêm quy tắc Slide Mở đầu chỉ nêu Bài toán, Đầu vào và Đầu ra — không nêu tên thuật toán/mô hình).
- Bộ bản vẽ 06 bước PTTKHT (`00_fdd_hierarchy.puml` $\rightarrow$ `05_clean_architecture.puml`, bảng phân tích quan hệ thực thể và từ điển dữ liệu 7 bảng PostGIS) cùng lưu đồ thuật toán AI / Ánh xạ không gian.
- Mã nguồn hoàn chỉnh của 03 Module (`solargis-digital-twin-rust`), gói thư viện `spatial_grid_index`, bộ tệp `.gpkg` & `.pmtiles` của 04 nhà máy, bộ trọng số huấn luyện mới (`.pt`, `.onnx` tối ưu CPU/GPU), quy trình `CI/CD` tự động kiểm thử – đóng gói container và hệ thống `Docker Compose` vận hành thực tế (trạm mặt đất cục bộ & cổng trực tuyến `.id.vn`).

### 6. Thời gian thực hiện
- **Ngày giao nhiệm vụ:** `16/11/2026`
- **Ngày hoàn thành nộp báo cáo:** `17/01/2027`

---

## III. XÁC NHẬN CAM KẾT & CHỮ KÝ (BẢN NHÁP MARKDOWN — CHỜ KÝ SCAN THẬT)
> *Ghi chú hành chính:* Tệp Markdown này là bản tổng hợp nội dung chờ in/ký; bản có hiệu lực pháp lý nộp Mốc M1 là bản giấy/PDF đã có đủ chữ ký thật của **Sinh viên**, **GV hướng dẫn** và **Chủ tịch Hội đồng** theo đúng `Mẫu ĐATN-01` (trang 22 QĐ `483/QĐ-ĐHXDHN`).

| Sinh viên (Ký, ghi rõ họ tên) | GV hướng dẫn (Ký, ghi rõ họ tên) | Chủ tịch Hội đồng (Ký, ghi rõ họ tên) |
| :---: | :---: | :---: |
| *(Chờ ký bản in/scan)*<br>**Phạm Hồng Thái (`0127067`)**<br>**Lã Minh Khánh (`4004267`)**<br>**Nguyễn Hải Cường (`0174067`)** | *(Chờ ký bản in/scan)*<br>**ThS. Nguyễn Đình Quý** | *(Chờ ký bản in/scan)*<br>……………………………… |
