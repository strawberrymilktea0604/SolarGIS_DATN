# NHẬT KÝ THỰC HIỆN ĐATN (`MẪU ĐATN-02`)

**TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI — KHOA CÔNG NGHỆ THÔNG TIN**  
**CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM — Độc lập - Tự do - Hạnh phúc**  
*(Ban hành kèm theo Quyết định số `483/QĐ-ĐHXDHN` ngày `20/03/2026` của Hiệu trưởng Trường Đại học Xây dựng Hà Nội — Đề cương HP `7724162`)*

---

## I. THÔNG TIN CHUNG
- **Tên đề tài chung:** Hệ thống bản sao số và trí tuệ nhân tạo đa luồng trong giám sát, định vị khuyết tật nhà máy điện mặt trời từ dữ liệu UAV.
- **Đợt ĐATN:** Học kỳ ĐATN 2026–2027 (Khung 15 tuần; lộ trình kỹ thuật tập trung 9 tuần: `16/11/2026` – `17/01/2027`).
- **GV hướng dẫn:** ThS. Nguyễn Đình Quý — Đơn vị: Bộ môn Khoa học Máy tính, Khoa CNTT.
- **Nhóm sinh viên thực hiện:**
  1. **SV1:** Phạm Hồng Thái (`0127067` — Module 1, `33%`)
  2. **SV2:** Lã Minh Khánh (`4004267` — Nhóm trưởng, Module 2, `33%`)
  3. **SV3:** Nguyễn Hải Cường (`0174067` — Module 3, `34%`)

> *Lưu ý hành chính:* Bản Markdown này ghi nhận đầy đủ minh chứng công việc theo đúng các cột của `Mẫu ĐATN-02` (trang 23 QĐ `483/QĐ-ĐHXDHN`). Khi nộp hồ sơ M1/M3, nhóm in/xuất PDF và xin chữ ký xác nhận của GVHD.

---

## II. NHẬT KÝ CHI TIẾT TUẦN 1 (`16/11/2026` – `22/11/2026`)

### 1. Sinh viên 1 — Phạm Hồng Thái (`0127067` — Module 1)

| Loại công việc | Thời gian làm việc | Nhiệm vụ được giao | Kết quả thực hiện | Kiến thức / kỹ năng áp dụng | Các vấn đề cần bổ sung, chỉnh sửa | Tự đánh giá & rút kinh nghiệm | Chữ ký (SV / GVHD) |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :---: |
| **Làm việc độc lập** | `24 giờ` | - Đầu việc `1.2`: Quét 4 file `.gpkg` (`TN19`, `TNDL`, `TT12`, `BIM2`), viết thuật toán PCA khóa hướng từng hàng + `DBSCAN(eps=3.0m)` khôi phục vùng pin méo.<br>- Đầu việc `1.3`: Cắt mảnh Ortho `1024×1024` (chia theo `Block`) và xuất `PMTiles v3` (`--xyz --exclude -z 15-21`). | - Hoàn thiện `4` file `*_completed.gpkg` (`EPSG:32649`), tổng **`145.979` tấm** (`140.024` gốc + `5.955` bù), đảo dấu đúng `18` dãy ngược, `0` trùng `module_id`/`mvt_id`.<br>- Cắt **`927` mảnh V3** và đóng gói `4` file `.pmtiles` (`77,81 MB`, `4.578` ô thực đọc từ header v3). | - Đại số tuyến tính (PCA / hiệp phương sai từng hàng), `DBSCAN`, `STRtree` / `cKDTree`.<br>- `rasterio`, `GDAL gdal2tiles`, `PMTiles v3`. | - Cần sửa `ortho_gsd_fallback_cm` của `ZH20T @ 87m` từ `1.05` về đúng `2.94 cm/px` trong script báo cáo để khớp số cửa sổ `640 vs 1024`.<br>- Giải thích rõ `TN19` lắp ngang (`du=1,904m`) và `BIM2` raster rộng hơn `aoi_boundary`. | Nắm vững bài toán tô-pô lưới pin; cần kiểm tra đơn vị quang học/header `.tif` sớm hơn trước khi tạo bảng mô phỏng. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |
| **Làm việc theo nhóm** | `8 giờ` | - Đầu việc `1.1`: Phối hợp chốt `Mẫu ĐATN-01`, `DATA_CONTRACT.md` và chạy `01_audit_4plants.py` (lấy mẫu `≤ 25` ảnh/thư mục con để ước lượng AGL).<br>- Bàn giao `tn19_ortho.pmtiles` & 4 `.gpkg` cho TV3 đối soát nạp PostGIS. | - Thống nhất khóa `module_id`, `mvt_id` liên tục `1..145.979` và bảng kiểm kê 4 nhà máy.<br>- Phối hợp sửa lỗi `483` mã trùng ở bản nháp `TT12` do TV3 phát hiện chéo. | - Git workflow, hợp đồng giao tiếp dữ liệu (`DATA_CONTRACT.md`), kiểm thử chéo dữ liệu không gian. | - Bổ sung chữ ký thật trên `Mẫu ĐATN-01` bản in/PDF và đồng bộ bảng changelog `DATA_CONTRACT.md`. | Phối hợp nhóm tốt; quy trình kiểm tra chéo với TV3 đã chặn sớm lỗi trùng mã trước khi nạp CSDL. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |

### 2. Sinh viên 2 — Lã Minh Khánh (`4004267` — Module 2, Nhóm trưởng)

| Loại công việc | Thời gian làm việc | Nhiệm vụ được giao | Kết quả thực hiện | Kiến thức / kỹ năng áp dụng | Các vấn đề cần bổ sung, chỉnh sửa | Tự đánh giá & rút kinh nghiệm | Chữ ký (SV / GVHD) |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :---: |
| **Làm việc độc lập** | `26 giờ` | - Đầu việc `1.4`: Chia tập ảnh lẻ RGB cách ly `15m` (`footprint_strict`) & cài đặt khử méo `DewarpData` (`P=K`).<br>- Đầu việc `1.5`: Chuẩn hóa `3.000` ảnh / `12.390` hộp nhãn 4 lớp lỗi nhiệt, tích hợp `DJI Thermal SDK` (`libdirp` Win/Linux) & phân hạng `IEC TS 62446-3` (`CoA 1/2/3`). | - RGB: `1.572` ảnh → `577 / 145 / 244` (loại `606`), `0%` chồng lấn; `verify_task1_4.py` PASS 4/4 (`RMSE = 0.00000 px` với `P=K`).<br>- Thermal: `3.000` ảnh → `1.388 / 442 / 476` (loại `694`); kiểm toán `12.390` hộp (`1.850` kẹp biên) `0` hộp suy biến/tự cắt; đo đối sánh 3 phương pháp đọc nhiệt & triệt tiêu `> 86%` sai số `T_refl`. | - XMP/EXIF DJI, hình học Brown-Conrady (`cv2.undistortPoints P=K`).<br>- `ctypes` C FFI (`dirp_api.h`), tiêu chuẩn `IEC TS 62446-3:2017` (`5×5 px/cell`, Điều 7.4). | - Cập nhật assertion `verify_task1_5.py` từ `x=1.0` (`10.0°C`) lên `x=1.5` (`11.18°C`) cho `SingleHotSpot` và bỏ đường dẫn Windows tuyệt đối.<br>- Ghi rõ giới hạn `ModuleOpenCircuit` (`20/0/18` hộp), `DewarpFlag=1` trên `100%` ảnh thực và `AI 2A` thiếu `TT12`. | Quy trình chia tập `15m` và tích hợp SDK native chặt chẽ; cần đồng bộ unit test ngay mỗi khi cập nhật quy tắc chuẩn IEC. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |
| **Làm việc theo nhóm** | `8 giờ` | - Đầu việc `1.1`: Điều phối nhóm chốt `Mẫu ĐATN-01`, `DATA_CONTRACT.md` (camera profiles, JSON Redis, CoA 1/2/3) và rà soát tiến độ Tuần 1. | - Khóa hợp đồng `DATA_CONTRACT.md` và hoàn tất phân bổ `33%–33%–34%`. | - Quản lý tiến độ nhóm, chuẩn hóa API/schema liên module, viết đặc tả kỹ thuật. | - Hoàn tất bảng mốc `M1–M2–M3` trên `Mẫu ĐATN-01` bản in để xin chữ ký GVHD & Chủ tịch HĐ. | Cần duy trì thói quen cập nhật nhật ký `ĐATN-02` ngay cuối mỗi tuần thay vì tổng hợp dồn. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |

### 3. Sinh viên 3 — Nguyễn Hải Cường (`0174067` — Module 3)

| Loại công việc | Thời gian làm việc | Nhiệm vụ được giao | Kết quả thực hiện | Kiến thức / kỹ năng áp dụng | Các vấn đề cần bổ sung, chỉnh sửa | Tự đánh giá & rút kinh nghiệm | Chữ ký (SV / GVHD) |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- | :---: |
| **Làm việc độc lập** | `26 giờ` | - Đầu việc `1.6`: Hoàn thiện hồ sơ PTTKHT Bước 1–3 (và vượt tiến độ Bước 4–5), dựng Docker `PostGIS 16-3.4` + `Redis 7`, lược đồ 7 bảng, 4 triggers an toàn thời gian, hàm `ST_AsMVT`, script nạp `ingest_gpkg_to_postgis.py`. | - Hoàn thành `6` sơ đồ PlantUML (`.puml` + `.png`) và `PTTKHT_Buoc1_2_3_UseCase_ERD.md` (đủ bảng quan hệ `1:N` & từ điển 7 bảng).<br>- Nạp khớp **`145.979` tấm pin** vào PostGIS; đo `EXPLAIN ANALYZE` tại `Z18` (`63,65 ms` vs `8.931,47 ms`) và `Z19` (`20,53 ms` vs `899,71 ms`). | - PTTKHT (FDD, Use Case, ERD 3NF, Activity, Sequence, Clean Architecture).<br>- PostgreSQL/PostGIS (`GIST`, `ST_AsMVT`, PL/pgSQL Triggers), GeoPackage WKB. | - Đồng bộ số liệu `EXPLAIN ANALYZE` trong văn bản báo cáo khớp 1-1 với tệp JSON đo thật (`Z16/Z18/Z19`, tách Cache HIT vs MISS). | Thiết kế kiến trúc và kiểm soát toàn vẹn dữ liệu tốt; cần luôn trích dẫn trực tiếp số từ JSON đo tự động thay vì giữ số ước lượng bản thảo. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |
| **Làm việc theo nhóm** | `8 giờ` | - Đầu việc `1.1`: Khởi tạo repo GitHub (`Makefile`, `.env.example`, CI workflow), kiểm tra chéo dữ liệu `.gpkg` của TV1 và ký `DATA_CONTRACT.md`. | - Phát hiện sớm `483` mã `module_id` trùng ở bản nháp `TT12` để TV1 khắc phục về `0`.<br>- Đóng gói môi trường PostGIS + Redis chạy 1 lệnh (`make up`). | - Git, Docker Compose, bảo mật biến môi trường (`.env`), đối soát dữ liệu liên module. | - Bổ sung hướng dẫn tải dữ liệu bị `.gitignore` và đối chiếu `ARTIFACT_MANIFEST_SHA256.json` trong `README.md`. | Phối hợp rất ăn ý; kiểm tra chéo ngay từ Tuần 1 giúp cả nhóm tiết kiệm nhiều thời gian sửa lỗi hạ nguồn. | SV: *(Chờ ký)*<br>GVHD: *(Chờ ký)* |
