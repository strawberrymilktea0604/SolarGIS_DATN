# KẾ HOẠCH PHÂN CÔNG CÔNG VIỆC CHI TIẾT GIAI ĐOẠN 1 & LỘ TRÌNH 9 TUẦN (`16/11/2026` – `17/01/2027`) — BẢN HOÀN THIỆN V6.3 (ĐỒNG BỘ CHUẨN 7 CHƯƠNG, PHƯƠNG PHÁP LUẬN & TRIỂN KHAI HYBRID CLOUD `.id.vn` / R2)

## ĐỀ TÀI: HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) & AI ĐA LUỒNG GIÁM SÁT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

* **Quy mô nhóm:** `03` Thành viên — Phân bổ tải trọng cân bằng **`33% (TV1) – 33% (TV2) – 34% (TV3)`**
* **Thời gian thực hiện:** `16/11/2026` – `17/01/2027` (`09` tuần)
* **Danh mục 05 lỗ hổng logic ngầm & 02 tinh chỉnh san tải đường găng đã khóa chặt 100% trong Bản V6 (Trước khi ký `DATA_CONTRACT.md` ngày `16/11/2026`):**
  1. **Triệt tiêu Bug "Bóng ma trạng thái" (`Ghost State`) & Giới hạn `setFilter` trên MapLibre GL JS (TV3 – Đầu việc 5.3):** Khi người dùng chuyển sang xem một đợt bay cũ trong lịch sử (`isHistoricalView = true`), trình duyệt bắt buộc gọi [map.removeFeatureState](https://maplibre.org/maplibre-gl-js/docs/API/classes/Map/) `({ source: 'solar_modules', sourceLayer: 'solar_modules_layer' })` trước khi áp gói JSON lỗi (`~20 KB`), đồng thời đổi biểu thức tô màu sang `["coalesce", ["feature-state", "coa_class"], 1]` (mặc định tấm không nằm trong JSON lỗi về `1 = Normal`, tuyệt đối không fallback về cột `["get", "current_coa_class"]` của đợt bay mới nhất). Khi lọc chỉ hiển thị tấm pin lỗi ở đợt bay lịch sử, do [MapLibre Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213) không hỗ trợ `["feature-state", ...]` trong `layer.filter`, giao diện dùng `map.setFilter('solar-modules-fill', ['in', ['id'], ['literal', faultMvtIds]])` (hoặc điều khiển `fill-opacity: 0` trong `paint`).
  2. **Chống Race Condition & Ghi đè Đợt bay cũ / Đa lỗi trong PostgreSQL Trigger `trg_sync_module_health_after_inspection` (TV2 & TV3 – Đầu việc 1.6 & 5.2):** Trong hàm Trigger PL/pgSQL, bắt buộc kiểm tra điều kiện `IF v_camp_date = (SELECT MAX(flight_date) FROM flight_campaigns WHERE plant_id = v_plant_id)` mới cho phép cập nhật bảng `solar_modules` (tránh lỗi re-upload đợt bay tháng 4 ghi đè mất trạng thái đợt bay tháng 10), và khi 1 tấm pin mắc đồng thời nhiều lỗi trong cùng đợt bay thì ưu tiên giữ `MAX(iec_coa_class)` và `fault_class` nặng nhất (`ModuleOpenCircuit > Bypass > MultiHotSpot > SingleHotSpot`).
  3. **Giải trình giới hạn độ phân giải $5 \times 5\text{ pixels/cell}$ theo Phụ lục A.1 [IEC TS 62446-3:2017](https://datatec.es/wp-content/uploads/2019/09/Normativa-IEC-TS-62446-3.pdf) khi bay `31m – 42m` (TV2 – Đầu việc 6.2 & 7.2):** Đưa phép tính quang học của cảm biến nhiệt Zenmuse H20T ($f = 13,5\text{ mm}, p = 12\ \mu\text{m}$) vào báo cáo: ở `31m` đạt $\text{GSD}_{\text{thermal}} \approx 2,75\text{ cm/px}$ ($\ge 5,6 \times 5,6\text{ px/cell}$ — đạt chuẩn kiểm định cấp cell cho cell $15,6\text{ cm}$), ở `35m` đạt $\approx 3,11\text{ cm/px}$ (xấp xỉ biên $5 \times 5$), còn ở `42m` đạt $\approx 3,73\text{ cm/px}$ ($\approx 4,2 \times 4,2\text{ px/cell}$ — chịu hiệu ứng trung bình hóa diện tích điểm ảnh *Spot-Size Effect* làm giảm nhẹ $\Delta T_{\text{measured}}$ của lỗi `SingleHotSpot`), qua đó chứng minh cơ sở vật lý cho khuyến nghị bay ở dải `31m–35m`.
  4. **Khử trôi dạt tỷ lệ phối cảnh (`Perspective Scale Drift`) ở độ cao 31m bằng Nội suy Song phương Hai đầu Dải bay (`Bidirectional Strip Anchoring`) với `4-DoF/6-DoF` liên khung (TV2 – Đầu việc 4.2):** Thay vì nhân chuỗi ma trận phối cảnh 8 bậc tự do qua 15–25 khung hình liên tiếp, TV2 neo cứng cả 2 đầu dải bay ($t_{\text{start}}$ và $t_{\text{end}}$ nhìn thấy biên lối đi hai bên), ước lượng phép biến đổi cứng `4-DoF Similarity / 6-DoF Affine` giữa các khung hình liên tiếp kết hợp nội suy song phương hai đầu với hàng rào an toàn RTK ($\pm 45\text{ cm}$ khi `BIDIRECTIONAL`, kẹp chặt $\pm 10\text{ cm}$ khi `UNIDIRECTIONAL_RTK_CLAMPED`) trước khi giải `8-DoF DLT Homography (Hartley)` cục bộ với lưới `.gpkg`.
  5. **Thêm cờ `--exclude` và giới hạn `-z 15-21` trong lệnh [gdal2tiles.py](https://opengxt.mangosystem.com/gdal/programs/gdal2tiles.html) + Tinh chỉnh San tải Đường găng (TV1, TV2, TV3 – Đầu việc 1.3, 2.4, 3.3):**
     - Lệnh `gdal2tiles.py --xyz --exclude --processes=8 -z 15-21 --tiledriver=WEBP --webp-quality=85` bỏ qua toàn bộ các ô rỗng ở viền đen/trong suốt và dừng ở mức zoom `21` (tương ứng độ phân giải gốc $1\text{ cm/px}$ 1:1, tránh tốn gấp 4 lần ổ cứng ở mức zoom 22). TV1 xuất trước gói `PMTiles/MBTiles` của nhà máy `Thuận Nam 19` ngay ngày thứ 3 của Tuần 1 để TV3 dựng Web sớm.
     - Chuyển việc viết `Dockerfile` đóng gói `libdirp.so` + `libv_*.so` + `libv_list.ini` và khung `Redis Worker` ở Tuần 3 sang cho TV1 & TV3 phụ trách để giảm tải cho TV2; đồng thời TV3 chốt kiến trúc **100% Full-Stack Rust Workspace (`solar_shared` + Backend `Axum` + Frontend `Leptos CSR/WASM + Trunk` gọi `MapLibre GL JS` qua cầu nối mỏng `wasm-bindgen` gồm đúng 4 hàm FFI bậc cao)** ngay từ đầu Tuần 2 để đồng nhất kiểu dữ liệu End-to-End và dành trọn thời gian tối ưu UX 60 FPS, bộ lọc lịch sử đợt bay, QC Queue và mẫu báo cáo `Typst`.

---

## DANH MỤC 06 NGUỒN DỮ LIỆU TIỀN SƠ KHAI CHÍNH THỨC (CHỈ ĐỊNH RÕ RÀNG CHO TỪNG MODULE)

1. **Nguồn 1 — Bộ tệp Lưới `.gpkg` đã vẽ bằng QGIS của cả 4 Trang trại (Dành cho TV1 & TV3):**
   * Tệp [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk) (`36.544` tấm pin chia 6 Block, 148 String + lớp ảnh `orthophoto_87m`), các file `Block1.gpkg`..`Block6.gpkg` trong [Mapping 1](https://www.google.com/search?q=https://drive.google.com/drive/folders/1YRM4ZKcbs0kbv4Erp4QW1XaB3p4jYbjl) và các file `.gpkg` đã vẽ bằng QGIS trên máy của 3 trang trại `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`.
2. **Nguồn 2 — Bản đồ Trực giao Chính (`.tif`), Mô hình Độ cao (`DEM .tif`) & File Hiệu chuẩn Camera (`SonarPanel.xml`) của 4 Trang trại (Dành cho TV1 & TV2):**
   * Thư mục [SolarGISExport](https://drive.google.com/drive/folders/1AZRTJ8_ywbQ5bM90SK7C_bmgeReL6B9n) gồm 4 nhánh:
     * [1. Nhà máy BIM 2 - 10.4](https://www.google.com/search?q=https://drive.google.com/drive/folders/1WTOCRZBoMsuxe5vDS0Rzmpc8R9JJM73b) ([SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/19k_ia4llf9KCkB4fFUKR3GyV2AQadmxu/view?usp=drivesdk), [SonarPanel.xml](https://drive.google.com/file/d/1webOywFx4nrVcAh5fksJt--954sU1QA2/view?usp=drivesdk)).
     * [2. Nhà máy Thuận Nam 19 -11/4](https://www.google.com/search?q=https://drive.google.com/drive/folders/1Ij6uwNGUt4jcxVz_ziVh8GVTnxhW8PQK) ([SonarPanel.tif](https://drive.google.com/file/d/1-DUPuL4MTz3m78p0BV1IeujSOut_esIq/view?usp=drivesdk), [SonarPanel.xml](https://drive.google.com/file/d/1URpxCueIAsw04BcJr-eepvSqc9Adxp5k/view?usp=drivesdk)).
     * [3. Nhà máy Thuận Nam Đức Long - 11.4](https://www.google.com/search?q=https://drive.google.com/drive/folders/1XW-7dqv9eY4zyisO54M3ynrzFFfTy3r3) ([SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/1WrAFbh_WOvAMbpFP5e0eNgodggf2d1ZR/view?usp=drivesdk), [SolarPanel.xml](https://drive.google.com/file/d/1iSMODWjS_OoNbsqysz-rTDqKmrIBxBgL/view?usp=drivesdk)).
     * [4. Điện mặt trời Thiên Tân 1.2](https://www.google.com/search?q=https://drive.google.com/drive/folders/1DZBOKkgHn8xfMliNeHWyKJgSSHCuktCW) ([SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/1fpnqBPQdIcpw2t9ZezBEkOzJlTu3e1hn/view?usp=drivesdk), [SonarPanel.xml](https://drive.google.com/file/d/1COdFfCHdxIVqLjq5ajmPcO03jlosvIgk/view?usp=drivesdk), [Thien Tan 12.tif](https://drive.google.com/file/d/1BjYr4Y6dzG9JuYvb8vnt1Ep4IqQVR5gF/view?usp=drivesdk)).
3. **Nguồn 3 — Các bản đồ Ortho vùng bay thấp (`31m`, `35m`, `42m`) & Ortho nhiệt (Dành cho TV1 & TV2):**
   * Thư mục [SolarPanel\_ExportOrtho](https://www.google.com/search?q=https://drive.google.com/drive/folders/1r9IpvEDOiUttqkTFHFfX1D4kgsqZk2y0) ([ThuanNam19\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1nKL1GspOozQI_p4wT0ag-9gmeWVX7pD-), [BIM2\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1CDPEBNRe62Ww0FEpxhtZ5eI15oRB2Ynx), [ThuanNamDucLong\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1VOOgETSe7tz01MwSoQH8UEZUsJ4FYsZ4), [ThienTan\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/15PpXKcDpTmQzyksb6AUqgixrLBb6Oy3O)).
4. **Nguồn 4 — Ảnh bay UAV gốc (Cặp ảnh lẻ RGB `_W.JPG` & Ảnh nhiệt R-JPEG `_T.JPG`) của 4 Trang trại (Dành cho TV2):**
   * Thư mục [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9) (`12.557` ảnh tại Thuận Nam 19 và các thư mục ảnh gốc của BIM 2, Thuận Nam Đức Long, Thiên Tân 1.2).
5. **Nguồn 5 — Bộ nhãn OBB Tiền sơ khai Nhận diện Tấm pin trên Ảnh lẻ RGB (Dành cho TV2 – Nhánh AI 2A):**
   * Thư mục `images` và `labels` gốc trong kho [SolarGIS\_Dataset\_1](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_1) và kho [**Roboflow solar-segment-obb**](https://universe.roboflow.com/qu-nguyn-nh-s-workspace/solar-segment-obb) *(xóa bỏ toàn bộ file `.pt`, `.csv` cũ và không dùng bộ `Fine-Tuning`)*.
6. **Nguồn 6 — Bộ nhãn OBB Tiền sơ khai 4 Lớp Lỗi Nhiệt trên Ảnh Nhiệt (Dành cho TV2 – Nhánh AI 2B):**
   * Thư mục [**Dataset SolarGIS - Thermal**](https://drive.google.com/drive/folders/13FbPVPVISPv3EP0hrTF-lqKFfJ2dJ8zl) gồm [images](https://www.google.com/search?q=https://drive.google.com/drive/folders/11xlcA2VLmS8bQmlqPn-pzMMjSOykfHch) và [labels](https://www.google.com/search?q=https://drive.google.com/drive/folders/1sQxDAJ9hVDUGEOWMcv5d90ZxNRPz9yaW) (chứa các file `ThuanNam19__31M/35M/42M__DJI_..._T.jpg` và `.txt`), cùng dữ liệu gốc trong kho [SolarGIS\_Dataset\_2](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_2) *(xóa bỏ file `fault_obb_4class.pt` cũ)*.

---

## PHẦN I: CHI TIẾT TỪNG ĐẦU VIỆC GIAI ĐOẠN 1 (TUẦN 1 & TUẦN 2: `16/11/2026` – `29/11/2026`)
*(Mục tiêu kết thúc Giai đoạn 1: Báo cáo **Mốc M1 – 20% điểm** gồm Đề cương nhiệm vụ `Mẫu ĐATN-01`, Bản vẽ 6 bước PTTKHT, Bộ dữ liệu sạch đã chia Train/Val/Test và Bảng khảo sát huấn luyện mô hình mới từ đầu).*

### TUẦN 1 (`16/11/2026` – `22/11/2026`): Tập hợp Đủ `.gpkg` 4 Trang trại, Nội suy Vùng Pin Méo bằng Trục PCA Khóa Hướng Từng Hàng, Xuất Sớm `PMTiles` Thuận Nam 19, Khử Méo `DewarpData` (`P=K`), Giải mã `DJI SDK` (Chuẩn `CoA 1/2/3`) & Thiết kế PTTKHT

#### Đầu việc 1.1 (Cả nhóm – Ngày 16/11 đến 17/11): Chốt Phiếu giao nhiệm vụ `Mẫu ĐATN-01`, Gom đủ `.gpkg` 4 Trang trại & Ký Hợp đồng Giao tiếp Dữ liệu (`DATA_CONTRACT.md`)
* **1. Phải làm những gì:**
  * Điền hoàn chỉnh biểu mẫu `Mẫu ĐATN-01` (trong `HUCE_QD_DATN_v2_260119.docx`) ghi rõ tên đề tài và 3 Module cá nhân đã cân bằng tải (`33% – 33% – 34%`).
  * Tập hợp toàn bộ các file `.gpkg` đã vẽ bằng QGIS của cả 4 nhà máy (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`) lên chung 1 thư mục chuẩn.
  * Khởi tạo kho GitHub mới tinh (`solargis-digital-twin-rust`) và ký kết văn bản `DATA_CONTRACT.md` quy định rõ kiểu dữ liệu đầu vào/đầu ra giữa 3 Module (chữ ký hàm `spatial_grid_index`, JSON Schema qua Redis Queue, quy ước `CoA 1 = Normal`, `CoA 2/3 = Abnormality`, Trigger kiểm tra `MAX(flight_date)` và cơ chế `removeFeatureState` trên MapLibre).
* **2. Dùng những bộ dữ liệu gì:**
  * File `Quy định Tổ chức thực hiện và đánh giá ĐATN của Trường ĐHXDHN.pdf`, `HUCE_QD_DATN_v2_260119.docx`, `2. Đề cương HP-ĐATN-V2.docx`, [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk) và các file `.gpkg` của 3 nhà máy còn lại.
* **3. Cách thức làm:**
  * Thống nhất quy tắc đặt khóa chính `module_id` là `{plant_code}_block{B}_string{S}_{ID_Pin:05d}` (đi kèm khóa số nguyên dương `mvt_id BIGSERIAL UNIQUE` dùng thống nhất cho Vector Tiles `.mvt` và `MapLibre setFeatureState`), hệ tọa độ lưu trữ trong PostGIS là `EPSG:32649` (UTM Zone 49N), hệ tọa độ truyền Vector Tiles lên Web là `EPSG:3857` (Web Mercator), và 4 mã lớp lỗi nhiệt là `0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`.
* **4. Khảo sát như thế nào:**
  * Viết 1 script Python đọc trực tiếp header của các file Ortho `.tif`, `.xml` và `.gpkg` của cả 4 nhà máy để xuất ra **Bảng kiểm kê thông số kỹ thuật 4 trang trại Ninh Thuận**: Loại drone/camera (`ZH20T`, `M2EA`, `Zenmuse P1`), độ cao bay kế hoạch vs thực tế, GSD RGB & GSD Nhiệt thực tế (cm/px), mã EPSG gốc và tổng số tấm pin đã vẽ trong mỗi file `.gpkg`.

#### Đầu việc 1.2 (Thành viên 1 – Module 1): Quét bộ `.gpkg` của 4 Trang trại tìm vùng tấm pin bị méo chưa vẽ & Tự động nội suy khung bù theo Hệ trục Nội tại PCA Khóa Hướng Từng Hàng (`Row-Wise Covariance Orientation-Locked PCA`)
* **1. Phải làm những gì:**
  * Khi vẽ lưới tấm pin trên QGIS cho 4 trang trại, những vùng tấm pin bị méo nặng do đường ghép ảnh Ortho (seamline) đã bị bỏ trống. Bạn phải viết thuật toán tự động tìm tất cả các lỗ khuyết đó trên các file `.gpkg` và vẽ bù đa giác vào mà không phụ thuộc vào góc xoay của giàn pin, không bị lật dấu khi String bị khuyết cột đầu/cuối hoặc đánh số zíc-zắc.
* **2. Dùng những bộ dữ liệu gì:**
  * Bảng `modules` trong [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk), các file `Block1.gpkg`..`Block6.gpkg` trong [Mapping 1](https://www.google.com/search?q=https://drive.google.com/drive/folders/1YRM4ZKcbs0kbv4Erp4QW1XaB3p4jYbjl) và các file `.gpkg` đã vẽ bằng QGIS của `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`, đối chiếu với ảnh nền `SonarPanel.tif` / `SonarPanelOrthoGeoTIFF.tif` trong [SolarGISExport](https://drive.google.com/drive/folders/1AZRTJ8_ywbQ5bM90SK7C_bmgeReL6B9n).
* **3. Cách thức làm (Đã gia cố khóa hướng PCA theo tương quan từng hàng `Row_ID`):**
  * **Bước 1 (Xác định Hệ trục Nội tại $(\vec{u}, \vec{v})$ bằng PCA và Khóa Dấu bằng Hiệp phương sai Từng Hàng):** Với mỗi `(Block, String_ID)`, lấy tập hợp tâm các tấm pin đã vẽ, phân tích thành phần chính (**PCA**) để tìm vector riêng dọc theo chiều dài dãy pin $\vec{u} = (\cos\theta, \sin\theta)$. Thay vì chỉ lấy 2 điểm cực trị $\mathbf{p}_{\min}, \mathbf{p}_{\max}$, thuật toán tính hiệp phương sai dọc theo từng hàng `Row_ID` $r \in \{1, 2, 3, 4\}$ riêng biệt:
    $$\text{Cov}_r(u, \text{ID\_Pin}) = \sum_{i \in \text{Row } r} (u_i - \bar{u}_r)(\text{ID\_Pin}_i - \overline{\text{ID\_Pin}}_r)$$
    Nếu $\sum_r \text{Cov}_r < 0$ thì đổi dấu $\vec{u} \leftarrow -\vec{u}$ (đồng thời nếu phát hiện hàng $r$ nào có dấu $\text{Cov}_r$ ngược với hàng còn lại thì tự động chuẩn hóa lại chiều đánh số zíc-zắc của hàng đó), và cố định vector pháp tuyến $\vec{v} = (-u_y, u_x)$ theo quy tắc bàn tay phải.
  * **Bước 2 (Phát hiện lỗ khuyết trên trục nội tại):** Chiếu tâm các tấm pin lên hệ trục $(u, v)$ của String. Bước lưới $(\Delta u, \Delta v)$ được **tự ước lượng thích nghi theo trung vị từng nhà máy** (do `TN19` lắp ngang *Landscape* với $\Delta u \approx 1,904\text{ m}, \Delta v \approx 0,960\text{ m}$; còn `TNDL`, `TT12`, `BIM2` lắp đứng *Portrait* với $\Delta u \approx 1,03\text{–}1,05\text{ m}, \Delta v \approx 1,98\text{–}2,05\text{ m}$). Chỗ nào số thứ tự `ID_Pin` bị nhảy cóc hoặc khoảng cách dọc vượt ngưỡng thích nghi theo $\Delta u$ từng nhà máy, thuật toán đánh dấu đó là lỗ khuyết vùng méo.
  * **Bước 3 (Nội suy đa giác bù):** Dịch chuyển dọc theo vector $\vec{u}$ các bước bằng đúng $\Delta u$ (hoặc chiếu từ hàng nguyên vẹn lân cận sang theo vector $\vec{v}$ một đoạn $\Delta v$) để tự động sinh các đa giác bù vào đúng chỗ tấm pin bị méo, gắn cờ `panel_type = 'distorted_seamline'`.
* **4. Khảo sát như thế nào:**
  * Lập bảng thống kê trên cả 4 trang trại: Góc nghiêng trung bình $\theta$ (độ) của các dãy pin ở từng nhà máy, số lượng String đánh số thuận chiều vs zíc-zắc phát hiện được nhờ $\text{Cov}_r$, số tấm pin chuẩn đã vẽ sẵn trong `.gpkg`, và số lượng tấm pin vùng méo nội suy bù thêm được ở từng trang trại.

#### Đầu việc 1.3 (Thành viên 1 – Module 1): Cắt mảnh Bản đồ Ortho $1024 \times 1024$ từ `.gpkg` Đa Trang trại & Xuất Cây Thư mục `XYZ WebP Raster Tiles` (`--exclude -z 15-21` + Xuất sớm Thuận Nam 19 trong Tuần 1)
* **1. Phải làm những gì:**
  * Cắt ảnh Ortho `.tif` và đa giác trong `.gpkg` (đã có đủ cả tấm pin thẳng lẫn tấm pin méo từ Đầu việc 1.2) thành bộ dữ liệu chuẩn YOLO-OBB ($1024 \times 1024$ pixel), chia tập `Train / Valid / Test` theo phân khu không gian đa trang trại.
  * Chạy kịch bản `GDAL` có cờ `--exclude` và giới hạn `-z 15-21` để xuất **XYZ Tiles (`.webp`) / gói `PMTiles`**. **Lịch bàn giao sớm chống nghẽn:** Xuất xong nhà máy `Thuận Nam 19` ngay ngày thứ 3 của Tuần 1 (`18/11/2026`) để TV3 có dữ liệu dựng bản đồ WebGL sớm; 3 nhà máy còn lại cho chạy nền trong Tuần 2.
* **2. Dùng những bộ dữ liệu gì:**
  * Bộ file `.gpkg` đã bù vùng méo và các file ảnh `SonarPanel.tif` / `SonarPanelOrthoGeoTIFF.tif` của 4 nhà máy trong [SolarGISExport](https://drive.google.com/drive/folders/1AZRTJ8_ywbQ5bM90SK7C_bmgeReL6B9n) cùng các bản đồ vùng tại [SolarPanel\_ExportOrtho](https://www.google.com/search?q=https://drive.google.com/drive/folders/1r9IpvEDOiUttqkTFHFfX1D4kgsqZk2y0).
* **3. Cách thức làm (Đã bổ sung `--exclude` và giới hạn `-z 15-21` theo [GDAL gdal2tiles](https://opengxt.mangosystem.com/gdal/programs/gdal2tiles.html)):**
  * **Bước 1 (Chia tập Train/Val/Test không rò rỉ):** Chia theo ranh giới các `Block` trong `.gpkg` của 4 trang trại: `Train (60%)` gồm `Block2`, `Block4` của Thuận Nam 19 + các Block huấn luyện của `BIM 2`, `Thuận Nam Đức Long`; `Valid (15%)` gồm `Block1`, `Block3` của Thuận Nam 19 + Block kiểm định của `BIM 2`; `Test (25%)` giữ độc lập `Block5`, `Block6` của Thuận Nam 19 và các phân khu kiểm thử của `Thiên Tân 1.2` / `BIM 2`.
  * **Bước 2 (Cắt ảnh huấn luyện):** Dùng `rasterio` trượt cửa sổ $1024 \times 1024$ pixel (chồng lấn `20%`), đổi tọa độ 4 đỉnh đa giác (kèm mã `module_id` gốc) từ mét (`EPSG:32649`) sang tọa độ pixel của ô cắt; nếu xoay ảnh $270^\circ$ thì áp dụng cùng ma trận xoay cho tọa độ 4 đỉnh đa giác, cộng thêm `10%` ô ảnh nền âm tính.
  * **Bước 3 (Xuất XYZ WebP Raster Tiles bằng câu lệnh chuẩn GDAL có `--exclude`):** Bắt buộc dùng cờ `--xyz` (để gốc $y=0$ ở phía Bắc), `--exclude` (bỏ qua toàn bộ các ô rỗng ở viền đen/trong suốt quanh nhà máy) và giới hạn ở `-z 15-21` (vì GSD $\approx 1\text{ cm/px}$ đã đạt độ phân giải 1:1 ở mức zoom 21):
    ```bash
    gdal2tiles.py --xyz --exclude --processes=8 -z 15-21 --tiledriver=WEBP --webp-quality=85 input_ortho.tif output_tiles/
    ```
    *(Sau đó đóng gói cây thư mục `output_tiles/` thành 1 file `.pmtiles` hoặc `.mbtiles` duy nhất để triển khai Docker cực gọn).*
* **4. Khảo sát như thế nào:**
  * Khảo sát đối sánh giữa kích thước ô cắt ($640 \times 640$ vs $1024 \times 1024$), lượng dung lượng ổ cứng tiết kiệm được khi bật cờ `--exclude -z 15-21` (giảm $> 75\%$ số lượng file rỗng so với chạy `-z 14-22` không lọc) và tốc độ tải mảnh bản đồ `.webp` (`< 5 ms/tile`).

#### Đầu việc 1.4 (Thành viên 2 – Module 2, Nhánh AI 2A): Chia tập Ảnh lẻ RGB cách ly `15m` & Khử méo ống kính (`DewarpFlag`, Gốc Tâm ảnh `W/2, H/2` & Tham số `P=K` trong `cv2.undistortPoints`)
* **1. Phải làm những gì:**
  * Lấy bộ ảnh lẻ RGB và nhãn OBB tiền sơ khai (xóa bỏ mọi file `.pt`, `.csv` cũ), chia thành 3 tập `Train (60%) – Valid (15%) – Test (25%)` có dải đệm cách ly `15m`.
  * Viết hàm **Khử méo ống kính (Lens Undistortion)** xử lý đúng gốc tọa độ tâm quang học của DJI, cờ `DewarpFlag` và truyền đúng ma trận chiếu `P=K` khi khử méo tọa độ đỉnh nhãn OBB.
* **2. Dùng những bộ dữ liệu gì:**
  * Thư mục `images` và `labels` tiền sơ khai trong [SolarGIS\_Dataset\_1](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_1) và [**Roboflow solar-segment-obb**](https://universe.roboflow.com/qu-nguyn-nh-s-workspace/solar-segment-obb).
  * Ảnh lẻ gốc `_W.JPG` ở các độ cao `31m`, `35m`, `42m` trong [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9) và các file hiệu chuẩn [SonarPanel.xml](https://drive.google.com/file/d/1URpxCueIAsw04BcJr-eepvSqc9Adxp5k/view?usp=drivesdk).
* **3. Cách thức làm (Đã vá lỗi tọa độ chuẩn hóa của [cv2.undistortPoints](https://docs.pupil-labs.com/alpha-lab/undistort/)):**
  * **Bước 1 (Chia dải cách ly 15m):** Đọc tọa độ RTK (`GPSLatitude`, `GPSLongitude`, `RtkFlag = 50`), mã dải bay (`strip_id`), số thứ tự ảnh trong dải bay (`strip_sequence_idx`) và độ cao thực tế (`Recorded AGL`: `30,9m`, `34,9m`, `41,9m`) trong EXIF để tính đa giác vùng phủ mặt đất (`Camera Ground Footprint`). Chia khu vực bay thành 3 dải cột không gian ngăn cách bởi **dải đệm rộng `15m`** (loại bỏ mọi ảnh có footprint chạm vào dải đệm).
  * **Bước 2 (Kiểm tra `DewarpFlag`, Quy đổi gốc `(cx, cy)` & Truyền `P=K` vào `cv2.undistortPoints`):**
    1. Đọc thẻ XMP `drone-dji:DewarpFlag`: nếu `DewarpFlag == 1`, ghi `dewarp_applied_in_camera = TRUE` và không gọi `cv2.undistort`.
    2. Nếu `DewarpFlag == 0`: đọc chuỗi `drone-dji:DewarpData = "date;fx,fy,cx,cy,k1,k2,p1,p2,k3"` (hoặc đọc từ `SonarPanel.xml` làm nguồn dự phòng). Cộng thêm nửa kích thước ảnh để đổi gốc từ tâm cảm biến sang góc trên bên trái của OpenCV:
       $$c_{x,\text{opencv}} = \frac{W}{2.0} + c_{x,\text{dewarp}}, \quad c_{y,\text{opencv}} = \frac{H}{2.0} + c_{y,\text{dewarp}}$$
    3. Lập ma trận nội tại $K = \begin{bmatrix} f_x & 0 & c_{x,\text{opencv}} \\ 0 & f_y & c_{y,\text{opencv}} \\ 0 & 0 & 1 \end{bmatrix}$. Gọi `cv2.undistort(img, K, distCoeffs)` cho ảnh `_W.JPG` và **bắt buộc truyền `P=K`** khi biến đổi tọa độ pixel của 4 đỉnh nhãn OBB:
       ```python
       pts_undistorted_px = cv2.undistortPoints(pts_px, K, distCoeffs, R=None, P=K)
       pts_yolo_norm = pts_undistorted_px / np.array([W, H], dtype=np.float32)
       ```
* **4. Khảo sát như thế nào:**
  * Lập bảng khảo sát độ nhạy của dải đệm (`5m`, `10m`, `15m`, `20m`) và kiểm chứng trực quan bằng cách vẽ chồng hộp nhãn OBB sau khi `cv2.undistortPoints(..., P=K)` lên ảnh đã khử méo.

#### Đầu việc 1.5 (Thành viên 2 – Module 2, Nhánh AI 2B): Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt, Tích hợp Đủ 4 Trường `DJI Thermal SDK (dirp)` & Chuẩn hóa Phân hạng `CoA 1 / CoA 2 / CoA 3` theo IEC TS 62446-3
* **1. Phải làm những gì:**
  * Chuẩn hóa bộ dữ liệu ảnh nhiệt `_T.JPG` ($640 \times 512$) và nhãn OBB 4 lớp lỗi nhiệt theo dải cách ly `15m`.
  * Bọc thư viện chuẩn **DJI Thermal SDK (`dirp`)** kèm các tệp phụ thuộc `libv_*.so`, `libv_list.ini`, truyền đủ 4 trường vật lý của `dirp_measurement_params_t` (theo [dirp_api.h](https://github.com/Mendru/DJI_thermal_SDK/blob/main/tsdk-core/api/dirp_api.h)) và áp dụng đúng định nghĩa phân hạng **CoA 1 (Normal) / CoA 2 (Thermal Abnormality) / CoA 3 (Safety-Relevant Abnormality)** của chuẩn [IEC 62446 Standards](https://solarthermography.com/blog/iec-62446-standards/).
* **2. Dùng những bộ dữ liệu gì:**
  * Thư mục [**Dataset SolarGIS - Thermal**](https://drive.google.com/drive/folders/13FbPVPVISPv3EP0hrTF-lqKFfJ2dJ8zl) ([images](https://www.google.com/search?q=https://drive.google.com/drive/folders/11xlcA2VLmS8bQmlqPn-pzMMjSOykfHch) & [labels](https://www.google.com/search?q=https://drive.google.com/drive/folders/1sQxDAJ9hVDUGEOWMcv5d90ZxNRPz9yaW) gồm các file `ThuanNam19__31M/35M/42M__DJI_..._T.jpg` và `.txt`), dữ liệu gốc trong [SolarGIS\_Dataset\_2](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_2) và cặp ảnh gốc `_T.JPG` trong [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9).
* **3. Cách thức làm:**
  * **Bước 1:** Kiểm tra tự động toàn bộ file `.txt` để đảm bảo mỗi khung OBB bao trọn 1 tấm pin bị lỗi (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`); các tấm pin bình thường không có hộp lỗi (mặc định thuộc `CoA 1 = Normal`).
  * **Bước 2 (Gọi `dirp_get_measurement_params` trước rồi ghi đè đủ 4 trường vật lý):**
    1. Đặt `libdirp.so` cùng thư mục với toàn bộ các file `libv_*.so` và `libv_list.ini`.
    2. Khởi tạo handle bằng `dirp_create_from_rjpeg`, gọi **`dirp_get_measurement_params(handle, &params)`** trước để đọc cấu hình gốc trong R-JPEG, sau đó ghi đè 4 trường:
       * `params.emissivity = 0.85` (mặt kính cường lực phía trước ở góc chụp nadir theo [IEA PVPS Task 13](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf)).
       * `params.distance = min(recorded_agl_m, 25.0)` (kẹp trần trong dải `[1.0m – 25.0m]` của `dirp_api.h`).
       * `params.humidity = relative_humidity_pct` (mặc định `70.0%`).
       * `params.reflection = reflected_temp_c` (giữ giá trị hiện trường trong R-JPEG hoặc lấy nhiệt độ bức xạ biểu kiến nền trời quang từ `flight_campaigns`). *Lưu ý thuyết minh: sai số dịch chuyển trên $T_{\max}$ tuyệt đối do thiếu tấm phản xạ nhôm nhăn ASTM E1862 bị triệt tiêu bậc nhất khi lấy hiệu số $\Delta T_{\text{measured}} = T_{\max} - T_{\text{median\_string}}$ trên cùng mặt kính đồng nhất.*
    3. Gọi `dirp_set_measurement_params` và `dirp_measure_ex` để lấy mảng nhiệt độ thực `float32` ($640 \times 512$) tính bằng độ C.
  * **Bước 3 (Phân hạng `CoA 2 / CoA 3` kết hợp Hình thái + $\Delta T_{\text{measured}}$ và Quy đổi $\Delta T_{\text{norm}}$ theo IEC TS 62446-3):**
    * Tấm pin bình thường: `CoA 1` (`current_coa_class = 1`).
    * Tấm pin có lỗi nhiệt: phân vào **`CoA 2` (Thermal abnormality)** hoặc **`CoA 3` (Safety-relevant abnormality)** dựa trên hình thái lỗi (`Bypass`, `ModuleOpenCircuit` hoặc điểm nóng có $\Delta T_{\text{measured}} > 20^\circ\text{C} \rightarrow \text{CoA 3}$; điểm nóng nhẹ $\Delta T_{\text{measured}} \le 20^\circ\text{C} \rightarrow \text{CoA 2}$) đi kèm nhãn độ ưu tiên O&M nội bộ `om_priority IN ('LOW', 'MEDIUM', 'HIGH')`.
    * Tính và lưu song song $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times \left(\frac{1000}{G_{\text{POA}}}\right)^x$ ($x = 1,5$ cho điểm nóng cục bộ `SingleHotSpot` theo Điều 7.4 IEC TS 62446-3; $x = 1,0$ cho bất thường diện rộng `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`).
* **4. Khảo sát như thế nào:**
  * Lập bảng so sánh nhiệt độ đọc ra giữa 3 trường hợp: (1) Dịch byte `APP3` tuyến tính thô, (2) Dùng `DJI Thermal SDK` với `emissivity = 0.95`, và (3) Dùng `DJI Thermal SDK` với đủ 4 tham số chuẩn (`emissivity = 0.85`, `d <= 25.0m`, `humidity`, `reflection`) theo IEC TS 62446-3.

#### Đầu việc 1.6 (Thành viên 3 – Module 3): Hoàn thành Bước 1, 2, 3 của PTTKHT & Khởi tạo CSDL PostGIS 7 Bảng hỗ trợ `ST_AsMVT` (`mvt_id_prop`, `margin` & Trigger Kiểm tra `MAX(flight_date)`)
* **1. Phải làm những gì:**
  * Thiết kế phần mềm Quản lý Bản sao số mới hoàn toàn từ đầu theo Bước 1, Bước 2, Bước 3 của PTTKHT; trong đó mỗi thành viên (TV1, TV2, TV3) tự phác thảo luồng tuần tự của module mình để giảm tải cho TV3.
  * Dựng CSDL PostgreSQL/PostGIS gồm 7 bảng (có khóa `mvt_id BIGSERIAL`, `current_coa_class DEFAULT 1`, đủ 4 cột môi trường IEC 62446-3, `dewarp_applied_in_camera`, `strip_id`, `strip_sequence_idx`, ràng buộc `UNIQUE(campaign_id, module_id, fault_class)`, **PostgreSQL Trigger đồng bộ ngược có kiểm tra `MAX(flight_date)` và ưu tiên lỗi nặng**, cùng hàm truy vấn Vector Tiles động `ST_AsMVT`).
* **2. Dùng những bộ dữ liệu gì:**
  * File mẫu `TONG_QUAN_DU_AN.md`, tệp [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk) và các file `.gpkg` của 3 trang trại `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`.
* **3. Cách thức làm:**
  * **Bước 1:** Viết đặc tả 7 Use Cases, vẽ sơ đồ phân rã chức năng FDD, sơ đồ Use Case và vẽ sơ đồ ERD 7 bảng chuẩn 3NF (`solar_plants`, `solar_blocks`, `solar_strings`, `solar_modules`, `flight_campaigns`, `raw_image_pairs`, `module_inspection_logs`).
  * **Bước 2:** Dựng Docker `postgis/postgis:16-3.4` tự động nạp 4 tệp khởi tạo (`01_schema.sql` $\rightarrow$ `04_seed_and_benchmark.sql`), nạp toàn bộ đa giác tấm pin từ các file `.gpkg` của 4 trang trại qua `ingest_gpkg_to_postgis.py`, tạo chỉ mục không gian R-Tree `GIST (geom)`, tạo Trigger `trg_sync_module_health_after_inspection` bắt đủ `INSERT / UPDATE / DELETE` (kiểm tra `v_camp_date = MAX(flight_date)`, lọc `qc_status <> 'QC_REJECTED'` và chọn `ORDER BY iec_coa_class DESC` khi 1 tấm pin có nhiều lỗi) và viết hàm SQL `get_solar_modules_mvt(z, x, y, plant_id)` dùng `ST_AsMVT(tile, 'solar_modules_layer', 4096, 'geom', 'mvt_id')` (trong đó `SELECT m.mvt_id, m.mvt_id AS mvt_id_prop, m.module_id, ...`) và `ST_TileEnvelope(z, x, y, margin => (64.0 / 4096.0))`.
* **4. Khảo sát như thế nào:**
  * Chạy `EXPLAIN ANALYZE` đo thời gian truy vấn và dung lượng gói tin truyền qua mạng giữa **Xuất GeoJSON thô (`~18 MB`, mất `> 800 ms`)** với **Xuất Vector Tiles động `ST_AsMVT` (`Z19 ≈ 37,97 KB/tile`, chỉ mất `~8,56 ms`)** để đưa vào Chương 2 và Chương 4 báo cáo.

---

### TUẦN 2 (`23/11/2026` – `29/11/2026`): Khảo sát Nhanh 4 Họ Mô hình trên `Stratified Subset`, Huấn luyện Mô hình Mới, Chốt API `spatial_grid_index` & Báo cáo Mốc M1 (20%)

#### Đầu việc 2.1 (Thành viên 1 – Module 1): Khảo sát 4 Họ Kiến trúc trên `Stratified Subset`, Huấn luyện Mô hình AI 1 (Ortho-OBB bắt vùng pin méo) & Chốt cứng API `spatial_grid_index`
* **1. Phải làm những gì:**
  * Tạo bộ Augmentation giả lập biến dạng đường ghép ảnh (`SeamlineShift` + `ElasticTransform`) và huấn luyện mô hình AI 1 nhận diện bản đồ Ortho chính của 4 trang trại.
  * Chạy khảo sát đối sánh 4 họ kiến trúc (`HBB`, `Oriented R-CNN`/`Rotated RetinaNet`, `RT-DETR`, `YOLO-OBB`) và đối chứng 2 chế độ khởi tạo (`Random Init` vs `Pretrained Backbone Init`) trên **Tập con đại diện phân tầng (`Stratified Subset` 25–30% dữ liệu cố định `seed=42`)**, sau đó dồn 100% tài nguyên GPU train full dataset cho kiến trúc chiến thắng (`YOLO-OBB`).
  * **Chốt cứng chữ ký hàm (API signature) của thư viện `spatial_grid_index`** (gồm cả hàm `get_block_string_boundary_landmarks` trả về tọa độ biên lối đi hai đầu dải bay hỗ trợ TV2 neo ảnh 31m) ngay cuối Tuần 2.
* **2. Dùng những bộ dữ liệu gì:**
  * Bộ ảnh cắt Ortho $1024 \times 1024$ sinh từ các file `.gpkg` và `.tif` của 4 trang trại đã chia tập `Train / Valid / Test` ở Đầu việc 1.3.
* **3. Cách thức làm:**
  * **Bước 1:** Áp dụng phép dịch trượt đường ghép mảnh (`SeamlineShift` lệch `5–15 pixel` ngang qua thân tấm pin) và biến dạng lưới đàn hồi (`ElasticTransform`) lên tập Train để dạy AI nhận ra vùng tấm pin bị méo vẫn là tấm pin.
  * **Bước 2:** Chạy bảng khảo sát chọn mô hình trên `Stratified Subset` và huấn luyện full dataset cho `YOLOv8s-OBB / YOLO11s-OBB`.
* **4. Khảo sát như thế nào (Vũ khí trả lời Hội đồng bảo vệ):**
  * Lập bảng số liệu gồm 6 cột trên cùng cấu hình GPU: `Mô hình & Chế độ khởi tạo`, `Tham số (M) & GFLOPs`, `VRAM tiêu thụ (GB)`, `Tốc độ suy luận (ms/ảnh)`, `mAP@50 toàn cục (%)`, và `Recall riêng trên tập các tấm pin bị méo (%)`.

#### Đầu việc 2.2 (Thành viên 2 – Module 2, Nhánh AI 2A): Huấn luyện Mô hình AI 2A (Nhận diện Tấm pin trên Ảnh lẻ RGB đã Khử méo `P=K`)
* **1. Phải làm những gì:**
  * Huấn luyện mới hoàn toàn mô hình AI 2A nhận diện tấm pin trên ảnh lẻ RGB (`_W.JPG`) để định vị chính xác từng tấm pin trên khung hình chụp tầm thấp (`31m`, `35m`, `42m`).
* **2. Dùng những bộ dữ liệu gì:**
  * Bộ dữ liệu ảnh lẻ RGB đã khử méo `DewarpData` (`cv2.undistortPoints(..., P=K)`) và chia theo dải không gian cách ly `15m` ở Đầu việc 1.4 từ [SolarGIS\_Dataset\_1](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_1), [**Roboflow solar-segment-obb**](https://universe.roboflow.com/qu-nguyn-nh-s-workspace/solar-segment-obb) và [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9).
* **3. Cách thức làm:**
  * Khảo sát nhanh các biến thể kích thước mạng (`Nano`, `Small`, `Medium`) và đối chứng `Random Init` vs `Pretrained Backbone Init` trên `Stratified Subset`, sau đó huấn luyện full dataset ở kích thước $1024 \times 1024$ với hàm mất mát `ProbIoU Loss`.
* **4. Khảo sát như thế nào:**
  * Lập bảng so sánh `Precision`, `Recall`, `mAP@50`, `mAP@50:95`, mức ngốn VRAM (GB) và tốc độ suy luận (ms/ảnh) giữa các kiến trúc ở cả 3 tầng độ cao `31m`, `35m`, `42m`.

#### Đầu việc 2.3 (Thành viên 2 – Module 2, Nhánh AI 2B): Huấn luyện Mô hình AI 2B (Phát hiện 4 Lớp Lỗi Nhiệt trên Ảnh Nhiệt)
* **1. Phải làm những gì:**
  * Huấn luyện mới hoàn toàn mô hình AI 2B nhận diện khung xoay OBB cấp tấm pin cho 4 loại lỗi nhiệt (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`) trên ảnh nhiệt `_T.JPG`.
* **2. Dùng những bộ dữ liệu gì:**
  * Bộ dữ liệu ảnh nhiệt và nhãn 4 lớp đã chia theo dải cách ly `15m` ở Đầu việc 1.5 từ [**Dataset SolarGIS - Thermal**](https://drive.google.com/drive/folders/13FbPVPVISPv3EP0hrTF-lqKFfJ2dJ8zl) và [SolarGIS\_Dataset\_2](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_2).
* **3. Cách thức làm:**
  * Áp dụng kỹ thuật nhân bản đối tượng xoay (`OBB Copy-Paste Augmentation`) và `Class-weighted Focal Loss` để tăng mẫu cho 2 lớp hiếm (`Bypass`, `ModuleOpenCircuit`); huấn luyện ở kích thước $640 \times 640$ và đối chứng rõ vì sao việc khởi tạo từ Backbone gốc kết hợp Augmentation giúp tránh overfitting ở lớp ít mẫu tốt hơn khởi tạo ngẫu nhiên thuần túy.
* **4. Khảo sát như thế nào:**
  * Xuất Ma trận nhầm lẫn (`Confusion Matrix`), đường cong `PR-Curve` và bảng `Precision / Recall / F1-score / mAP@50` cho từng lớp trong 4 lớp lỗi nhiệt ở 3 độ cao `31M`, `35M`, `42M`.

#### Đầu việc 2.4 (Thành viên 3 – Module 3): Hoàn thành Bước 4, 5 PTTKHT & Dựng Khung 100% Full-Stack RUST (`Axum` Backend + `Leptos WASM` Frontend + `wasm-bindgen` MapLibre GL JS)
* **1. Phải làm những gì:**
  * Tổng hợp các sơ đồ Sequence/Activity của TV1, TV2 vào bộ bản vẽ PTTKHT hoàn chỉnh (Bước 4 & Bước 5) và dựng xong Workspace **100% Full-Stack Rust** gồm Backend (`crates/solar_backend` — `Axum` + `Tokio` + `SQLx` + `PostGIS ST_AsMVT`), thư viện kiểu dùng chung (`crates/solar_shared`) và tầng Frontend WebAssembly (`crates/solar_frontend` — **`Leptos CSR/WASM + Trunk` + `wasm-bindgen` kết nối `MapLibre GL JS (WebGL)`**) ngay từ đầu Tuần 2 để báo cáo Mốc M1.
* **2. Dùng những bộ dữ liệu gì:**
  * CSDL PostGIS 7 bảng (Đầu việc 1.6) và gói `PMTiles` / cây thư mục `XYZ WebP Raster Tiles` của nhà máy Thuận Nam 19 do TV1 xuất sớm từ ngày thứ 3 của Tuần 1.
* **3. Cách thức làm:**
  * **Bước 1 (Rust Workspace & Backend `Axum`):** Khởi tạo `crates/solar_shared` (chứa toàn bộ Enum `IecCoaClass`, `ThermalFaultClass`, `QcStatus` và DTO dùng chung cho cả `x86_64` lẫn `wasm32-unknown-unknown`) và `crates/solar_backend` (`Axum` + `Tokio` + `SQLx`), mở API `/api/tiles/{plant_id}/{z}/{x}/{y}.mvt` gọi trực tiếp câu lệnh SQL `ST_AsMVT(..., 'mvt_id')` của PostGIS và phục vụ `PMTiles / XYZ WebP Raster Tiles (.webp)`.
  * **Bước 2 (Frontend `Leptos WASM + Trunk` qua Thin JS-Bridge `wasm-bindgen` & Thống nhất khóa nguyên `mvt_id`):**
    * Khởi tạo `crates/solar_frontend` biên dịch bằng `Trunk` ra mục tiêu `wasm32-unknown-unknown`, dùng **Fine-Grained Reactive Signals** của `Leptos` để quản lý trạng thái UI mà không tốn chi phí Virtual DOM.
    * Thiết kế tệp cầu nối mỏng `js/maplibre_bridge.js` gồm đúng 4 hàm FFI bậc cao gắn với Rust qua `#[wasm_bindgen]` (`init_solargis_map`, `apply_campaign_fault_states`, `apply_coa_or_fault_filter`, `upsert_single_module_state`), lưu giữ an toàn `Closure<dyn FnMut(...)>` trong `StoredValue` + `on_cleanup` của Leptos để tuyệt đối không rò rỉ bộ nhớ WASM/JS.
    * Khi khai báo Vector Tile Source trong MapLibre GL JS, **không đặt `promoteId: "module_id"`**; sử dụng trực tiếp top-level Feature ID số nguyên dương `mvt_id` do PostGIS `ST_AsMVT(..., 'mvt_id')` sinh ra để gọi `map.setFeatureState({ source: 'solar_modules', sourceLayer: 'solar_modules_layer', id: mvt_id }, ...)` nhanh và ổn định tuyệt đối. Khi người dùng click vào đa giác, callback truyền `(mvt_id, module_props)` về thẳng Signal của Leptos.
* **4. Khảo sát như thế nào:**
  * Đo kiểm hiệu năng thực tế của kiến trúc 100% Full-Stack Rust: thời gian phản hồi trung bình của `Axum` + `ST_AsMVT` khi chịu tải `100–500 requests/giây` (`< 10 ms`), mức tiêu thụ RAM của Backend Rust (`< 50 MB`), kích thước gói `.wasm` sau tối ưu `wasm-opt -Oz` và tốc độ khung hình WebGL ổn định `60 FPS`.

---

## PHẦN II: CHI TIẾT TỪNG ĐẦU VIỆC GIAI ĐOẠN 2 (TUẦN 3 – TUẦN 6: `30/11/2026` – `27/12/2026`)
*(Mục tiêu kết thúc Giai đoạn 2: Nối thông sớm luồng tích hợp ngay từ cuối Tuần 3, hoàn thiện thư viện không gian `spatial_grid_index`, thuật toán ánh xạ `module_id` có nội suy song phương hai đầu dải bay + khử trùng lặp đa góc nhìn và nghiệm thu **Mốc giữa kỳ M2 – 30% điểm**).*

### TUẦN 3 (`30/11/2026` – `06/12/2026`): Xây dựng Thư viện Không gian `spatial_grid_index` (Kèm Hàm Điểm Neo Hai Đầu Dải bay), Ghép cặp RGB–Nhiệt Đa Độ cao & Tích hợp Sớm Khung Mock End-to-End (TV1 & TV3 Phụ giúp Docker cho TV2)

#### Đầu việc 3.1 (Thành viên 1 – Module 1): Quét Suy luận Bản đồ Ortho & Xây dựng Thư viện Chỉ mục Không gian Dùng chung (`spatial_grid_index` — San tải Đường găng cho TV2)
* **1. Phải làm những gì:**
  * Viết luồng suy luận cửa sổ trượt $1024 \times 1024$ + `Rotational NMS` cho mô hình AI 1 trên ảnh Ortho của 4 trang trại.
  * Xây dựng gói thư viện Python dùng chung tên là **`spatial_grid_index`** chứa cây chỉ mục **R-Tree (`rtree` / `STRtree`)** và **KD-Tree (`scipy.spatial.cKDTree`)** quản lý toàn bộ lưới `.gpkg` của 4 nhà máy, cung cấp sẵn 2 hàm cốt lõi để san tải cho TV2:
    1. `get_candidates_in_radius(plant_code, x_utm, y_utm, radius_m=0.524)` phục vụ ghép cặp Hungarian.
    2. `get_block_string_boundary_landmarks(plant_code, bbox_utm)` trích xuất chính xác tọa độ các góc giàn pin (Table Corners) và đường biên lối đi nội bộ ở hai đầu dải bay để TV2 neo cứng 2 đầu dải ảnh `31m`.
* **2. Dùng những bộ dữ liệu gì:**
  * Trọng số AI 1 (từ Đầu việc 2.1) và bộ file `.gpkg` + ảnh Ortho `.tif` của 4 trang trại trong [SolarGISExport](https://drive.google.com/drive/folders/1AZRTJ8_ywbQ5bM90SK7C_bmgeReL6B9n).
* **3. Cách thức làm:**
  * Nạp toàn bộ đa giác tấm pin và các góc biên giàn pin (Table Corners / Road Edges) của từng trang trại vào cấu trúc `STRtree` và `cKDTree` trong bộ nhớ; viết hàm tra cứu ứng viên lân cận trả về danh sách `module_id`, `mvt_id` và tọa độ 4 đỉnh chỉ trong vài micro-giây ($O(\log N)$).
* **4. Khảo sát như thế nào:**
  * Đo thời gian tra cứu ứng viên cho `5.000` hộp dự đoán bằng thư viện `spatial_grid_index` ($O(M \log N)$, mất `< 0,2 giây`) so với vòng lặp vét cạn $O(M \times N)$ (`> 45 giây`).

#### Đầu việc 3.2 (Thành viên 2 – Module 2): Thuật toán Ghép cặp Nội tại (Intra-pair RGB–Thermal Alignment) Độc lập theo Từng Độ cao (`31m`, `35m`, `42m`)
* **1. Phải làm những gì:**
  * Sau khi ảnh lẻ `_W.JPG` đã được khử méo ống kính bằng `DewarpData` (`P=K` ở Đầu việc 1.4), bạn xây dựng bộ ma trận đồng trục `Dual-sensor Homography` riêng biệt cho 3 độ cao bay (`31m`, `35m`, `42m`) để chiếu hộp lỗi nhiệt trên ảnh `_T.JPG` ($640 \times 512$) sang đúng tấm pin trên ảnh `_W.JPG` mà không bị lệch thị sai (parallax).
* **2. Dùng những bộ dữ liệu gì:**
  * Cặp ảnh đồng bộ `_W.JPG` và `_T.JPG` ở 3 độ cao `31m`, `35m`, `42m` trong [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9) cùng đầu ra của mô hình AI 2A và AI 2B.
* **3. Cách thức làm:**
  * Với mỗi tầng độ cao $h \in \{31\text{m}, 35\text{m}, 42\text{m}\}$, ước lượng ma trận $H_{\text{thermal}\rightarrow\text{rgb}}^{(h)}$ ($3 \times 3$) trên ảnh đã khử méo `DewarpData`; chiếu 4 đỉnh hộp lỗi nhiệt sang khung ảnh RGB, ghép với tấm pin có chỉ số `Skew-IoU` lớn nhất ($\ge 0,50$) và tính khoảng cách từ tâm tấm pin tới tâm quang học của ảnh (`dist_to_image_center_px`) phục vụ bước chọn ảnh nadir nhất ở Tuần 5.
* **4. Khảo sát như thế nào:**
  * Lập bảng so sánh sai số ghép cặp RGB–Nhiệt giữa **Dùng 1 ma trận cố định trên ảnh chưa khử méo** với **Khử méo `DewarpData` ($W/2, H/2, P=K$) + Ma trận hiệu chuẩn theo từng độ cao `31m, 35m, 42m`**.

#### Đầu việc 3.3 (Thành viên 3 & Thành viên 1 phụ giúp Docker cho TV2): Dựng Bản đồ WebGL 60 FPS, Đóng gói Docker `libdirp.so` + `Redis Worker` & Nối thông Khung Mock End-to-End ngay cuối Tuần 3
* **1. Phải làm những gì:**
  * Hoàn thiện hiển thị bản đồ 4 nhà máy bằng `MapLibre GL JS (WebGL)` đạt `60 FPS`.
  * **San tải cho TV2:** TV1 và TV3 phụ trách viết `Dockerfile` đóng gói `libdirp.so`, `libv_*.so`, `libv_list.ini` cùng khung `Redis Queue Worker` cơ sở để TV2 chỉ việc gắn hàm Python của mình vào.
  * **Đẩy sớm mốc tích hợp từ Tuần 6 lên ngay cuối Tuần 3:** Cả 3 thành viên cùng nối thông luồng `Frontend WebGL <-> Backend Rust Axum <-> Redis Queue <-> Python Worker <-> PostGIS (Trigger Sync)` bằng kịch bản chạy thử 10 cặp ảnh mẫu để kiểm tra khớp nối hệ tọa độ (`EPSG:32649` trong DB và `EPSG:3857` trên MVT Web) ngay từ bây giờ.
* **2. Dùng những bộ dữ liệu gì:**
  * CSDL PostGIS 7 bảng, luồng `ST_AsMVT`, gói `PMTiles` / XYZ WebP Tiles (`--xyz --exclude -z 15-21`) và lô 10 cặp ảnh mẫu của nhà máy Thuận Nam 19.
* **3. Cách thức làm:**
  * Khi bấm nút *"Chạy kiểm tra"* trên giao diện Web $\rightarrow$ Axum đẩy job vào Redis $\rightarrow$ Python Worker nhận job, gom cụm khử trùng lặp đa góc nhìn trong bộ nhớ và UPSERT kết quả mẫu vào bảng `module_inspection_logs` (Trigger kiểm tra `MAX(flight_date)` và tự động cập nhật `solar_modules.current_coa_class` lên `2` hoặc `3`) $\rightarrow$ Axum bắn sự kiện `SSE/WebSocket` kèm `mvt_id` báo cho trình duyệt gọi `setFeatureState` đổi màu tấm pin sang màu vàng/đỏ ngay lập tức.
* **4. Khảo sát như thế nào:**
  * Kiểm tra xác nhận 100% lớp ảnh nền XYZ WebP và lớp đa giác Vector Tiles `.mvt` chồng khít tuyệt đối (không bị lật ngược trục $Y$), khi F5 tải lại trang trạng thái lỗi vẫn giữ nguyên nhờ Trigger PostGIS, và đo độ trễ cập nhật trạng thái lên bản đồ Web (`< 100 ms`).

---

### TUẦN 4 (`07/12/2026` – `13/12/2026`): Nắn Lưới Tô-pô + Mạng Lò xo `Mass-Spring` (TV1), Phép chiếu `8-DoF DLT Homography` có Nội suy Song phương Hai đầu Dải bay (TV2) & Quản lý Đợt bay (TV3)

#### Đầu việc 4.1 (Thành viên 1 – Module 1): Xây dựng Thuật toán Nắn Lưới Tô-pô (`Topological Snapping`) & Mạng Lò xo Đàn hồi (`Elastic Mass-Spring` — San tải cho TV2)
* **1. Phải làm những gì:**
  * Để giảm tải toán học cho TV2, TV1 đảm nhận viết cả 2 thuật toán chuẩn hóa cấu trúc lưới trong thư viện `spatial_grid_index`:
    1. **Nắn chỉnh lưới tô-pô (`Topological KD-Tree Grid Snapping`):** Nắn các hộp tấm pin vùng méo trên bản đồ Ortho về đúng hàng/cột theo hệ trục nội tại PCA $(\vec{u}, \vec{v})$ đã khóa hướng theo tương quan từng hàng của từng String và điền khuyết vào bộ file `.gpkg` của cả 4 nhà máy.
    2. **Mạng lưới lò xo đàn hồi (`Elastic Mass-Spring Regularization`):** Hàm `mass_spring_refine()` làm mịn và khử biến dạng cục bộ cho một đám mây tâm các tấm pin sau khi chiếu xuống mặt phẳng UTM.
    3. **Chuẩn hóa nhỏ liên module cho `spatial_grid_index` (`index.py`):** Đồng nhất chữ thường `.lower()` cho `block_code` giữa 2 nguồn nạp `.gpkg` (`'Block1'`) và `PostGIS` (`'block1'`), đồng thời khóa dấu vector PCA theo hiệp phương sai `ID_Pin` khi đặt hậu tố `_START` / `_END` của `BoundaryLandmark` trước khi TV2 tích hợp vào `strip_homography.py`.
* **2. Dùng những bộ dữ liệu gì:**
  * Kết quả dự đoán của AI 1 từ Đầu việc 3.1 và bộ file `.gpkg` của 4 trang trại (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`).
* **3. Cách thức làm:**
  * Dùng cây KD-Tree trong `spatial_grid_index` nối mỗi tấm pin với các láng giềng dọc theo trục $\vec{u}$ (cùng hàng `Row_ID`) và trục $\vec{v}$ (cùng cột `ID_Pin`), giải hệ phương trình lò xo thưa bằng thuật toán lặp `Conjugate Gradient / L-BFGS` ($O(I \cdot M)$) để đưa các tấm pin bị méo về đúng vị trí nút lưới chuẩn và tự động cấp mã `module_id`.
* **4. Khảo sát như thế nào:**
  * Đo độ thẳng hàng (Collinearity RMS cm) và độ đồng đều khoảng cách giữa các tấm pin trên cả 4 trang trại trước và sau khi nắn lưới; kết hợp kết quả **`task3_1` đã hoàn thành trên `feature/module_1`** (`cKDTree` `5.000` truy vấn `median 5 lượt` đạt `0,0555–0,0685s`, nhanh gấp `3,1×–11,4×` vét cạn NumPy C / `676×–1.437×` vòng `for` Python $O(M \times N)$) và chạy bổ sung 1 script nhỏ (`~5 phút`) đối chứng **`Sparse CG` vs `Dense np.linalg.solve`** ($O(I \cdot M)$ vs $O(M^3)$) cho `mass_spring_refine`.
  * **Đồng bộ kết quả `task2_1` đã hoàn thành (`feature/module_1`) & Vá nhẹ Lỗ hổng Phương pháp luận (`KHÔNG train lại Full AI 1`):**
    1. **Vá Lỗ hổng 3 (Bộ cắt mảnh Ortho V3 `927` mảnh gốc):** Đã nâng cấp `03_tile_slicer.py` lên chuẩn V3 trích độc lập **`BIM2 Val = 7` ảnh (`585` hộp)** và `TNDL Val = 2` ảnh (`1.076` train có `SeamAug`), bảo đảm chọn kiến trúc AI 1 không mù cảm biến `DJI_P1` (và `task3_1` đạt độ phủ khớp **`99,89%`** trên `21.418` tấm `BIM2`).
    2. **Đồng bộ số lượng lưới chuẩn V3 (`145.979` tấm pin):** Hợp nhất nhánh `feature/module_1` (sau bản vá khử trùng lặp đa giác `8188b70`: `TN19: 36.739`, `TNDL: 50.825`, `TT12: 36.997`, `BIM2: 21.418`) để Module 3 nạp lại đồng nhất vào PostGIS.
    3. **Vá Lỗ hổng 4 (Khảo sát 2 tầng — 0 train thêm mô hình):** Lập bảng số liệu công bố ngoài mạng trên `DOTAv1` (`YOLOv8/YOLO11-OBB`, `Oriented R-CNN`, `Rotated RetinaNet`) kèm chú thích biên giới học thuật cho Chương 2; ghi thêm dung lượng 4 tệp `.tif` gốc đối chiếu `77,82 MB` `.pmtiles` và ghi nhận cố định `seed=42` (kiểm định đa hạt giống đặt ở mục Hạn chế/Hướng mở Chương 7).

#### Đầu việc 4.2 (Thành viên 2 – Module 2): Thuật toán Chiếu Tọa độ Không gian `8-DoF DLT Homography` (Quy trình 3 Bước: Neo Hai đầu Dải bay `Bidirectional Strip Anchoring` + Biến đổi `4-DoF/6-DoF` Liên khung + Chuẩn hóa Hartley)
* **1. Phải làm những gì:**
  * Chiếu tọa độ các tấm pin và lỗi nhiệt từ đợt bay tầm thấp (`31m`, `35m`, `42m`) xuống mặt phẳng UTM `EPSG:32649` mà không bị trượt 1 cột tuần hoàn ($\approx 1,13\text{ m}$) và **không bị suy biến trôi dạt tỷ lệ phối cảnh (`Perspective Scale Drift`)** khi đi qua 15–25 bức ảnh liên tiếp ở giữa khu giàn pin.
* **2. Dùng những bộ dữ liệu gì:**
  * Cặp ảnh bay tầm thấp trong [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9), các bản đồ vùng trong [SolarPanel\_ExportOrtho](https://www.google.com/search?q=https://drive.google.com/drive/folders/1r9IpvEDOiUttqkTFHFfX1D4kgsqZk2y0) và hàm `get_block_string_boundary_landmarks` trong thư viện `spatial_grid_index` của TV1.
* **3. Cách thức làm (Quy trình 3 bước chống trượt cột và chống trôi dạt tỷ lệ ở độ cao 31m):**
  * **Bước 1 (Khóa cứng Hai đầu Dải bay – `Bidirectional Boundary-Anchored Ends`):** Dùng tọa độ tâm chụp RTK `camera_center_geom` (`gps_x_utm, gps_y_utm`), độ cao `recorded_agl_m` (hoặc `lrf_target_distance_m`) và góc quay `gimbal_yaw / gimbal_pitch` chiếu thô khung nhìn camera xuống `spatial_grid_index`. Với ảnh đầu dải bay ($t_{\text{start}}$) và ảnh cuối dải bay ($t_{\text{end}}$) nhìn thấy biên lối đi nội bộ / góc giàn ở hai phía (`get_block_string_boundary_landmarks`), khớp trực tiếp góc biên giàn pin / lối đi để khóa cứng chỉ số cột tuyệt đối ở cả hai đầu dải bay.
  * **Bước 2 (Nội suy Song phương Hai đầu Dải bay với `Visual SIFT 4-DoF Similarity / 6-DoF Affine` Liên khung – `Bidirectional Strip Interpolation`):** Vì mặt giàn pin là mặt phẳng nghiêng cố định và drone bay giữ độ cao ổn định trên từng dải (`strip_id`), giữa 2 ảnh `_W.JPG` liên tiếp ($t-1$ và $t$, chồng lấn 70–80%) ưu tiên ước lượng phép biến đổi cứng **`Visual SIFT 4-DoF Similarity`** (`SIFT + Lowe Ratio 0,78 + T0 Spatial Gating + RANSAC`, khóa cửa sổ chặt `< 0,48 × px_step` khi có RTK Fix và cửa sổ rộng `≥ 20 inliers` khi non-RTK, dự phòng khớp OBB khi thiếu ảnh gốc) thay vì nhân chuỗi `8-DoF Homography` tự do (giúp khóa cứng tỷ lệ scale, không bao giờ bị phình to hay méo thang). Sau đó thực hiện nội suy song phương từ cả hai đầu $t_{\text{start}}$ và $t_{\text{end}}$ (với trọng số tỷ lệ nghịch khoảng cách tới từng đầu: $w_t = \frac{a_R - t}{a_R - a_L}$) kết hợp kẹp tâm RTK (chặt `±10 cm` khi `UNIDIRECTIONAL_RTK_CLAMPED`, hàng rào an toàn `±45 cm` khi `BIDIRECTIONAL`) để gán chính xác số thứ tự cột cho từng bức ảnh nằm giữa giàn.
  * **Bước 3 (Hậu xử lý sạch OBB + Khóa lưới Không gian Âm `Negative-Space Occupancy` + Giải `8-DoF DLT Homography` Chuẩn hóa Hartley & Làm mịn `Mass-Spring`):**
    * Lọc sạch nhiễu đầu vào AI 2A (`filter_clean_panel_obbs`: lọc diện tích `[0,58×–1,55×]` trung vị, đồng thuận góc định hướng `±15°` và khử hộp trùng `Center-Distance NMS`).
    * Chạy **Khóa lưới Không gian Âm (`Negative-Space / Aisle-Gap Occupancy Search`)**: tự động tách trục vuông góc hướng bay (`Cross-Track` — có lối đi hành lang phân tách) và trục dọc hướng bay (`Along-Track` — cột lặp tuần hoàn) từ vector hành trình bay; căn pha nội ô bất đẳng hướng theo đúng hình chữ nhật tấm pin `(du, dv)` và duyệt bước dịch nguyên tối thiểu hóa tổng `Aisle-Intrusion Rate + GPKG Hole Rate` nhằm triệt tiêu 100% lỗi trượt hàng ngang (đặc biệt trên nhà máy bước hàng hẹp `0,96 m` như `TN19`) mà không ghi đè chỉ số cột tuần hoàn của Bước 1–2.
    * Áp dụng **Hartley Isotropic Scaling** đưa tọa độ các cặp điểm tương ứng (2D pixel $\leftrightarrow$ 2D UTM) về gốc $(0,0)$ khoảng cách trung bình $\sqrt{2}$ (giảm số điều kiện ma trận $\kappa_8(A)$ hơn $10^{11}$ lần từ $\sim 10^{11}$ xuống $\sim 3,0–4,5$), giải SVD + RANSAC + LM tìm ma trận phối cảnh $H_t$ ($3 \times 3$) cục bộ, chiếu toàn bộ hộp tấm pin/lỗi nhiệt xuống hệ `EPSG:32649` rồi dịch gốc cục bộ trước khi gọi `mass_spring_refine()` của TV1 (tránh thoát sớm Conjugate Gradient khi Northing $\sim 1,26 \times 10^6$).
    * Áp dụng **03 Cổng Kiểm định Không cần Nhãn (`Label-Free Production QC Gates`)**: nếu `Aisle-Intrusion Rate > 8%` tự động gắn cờ `qc_flag_pending = True` (`PENDING_QC`), đồng thời theo dõi `GPKG Interior Hole Rate` và `Cross-Frame Module-ID Agreement` trên các khung chồng lấp.
* **4. Khảo sát như thế nào:**
  * Chạy kiểm định trên tập điểm kiểm tra độc lập (30% Independent Check Points) ở từng trang trại, lập bảng so sánh 5 phương pháp: `GPS/RTK thô` vs `6-DoF Affine` vs `8-DoF Homography nối chuỗi đơn hướng (Unidirectional 8-DoF Chaining)` vs `8-DoF Homography + Bidirectional Strip Anchoring (4-DoF/6-DoF)` vs `Bidirectional Strip Homography + Mass-Spring` theo 7 chỉ số sai số thống kê ($\text{RMSE}_X, \text{RMSE}_Y, \text{RMSE}_{2D}, \text{MAE}_{2D}, \text{Median}, \text{P95}, e_{\max}$ và $\text{Mean IoU}$).
  * **Kiểm toán chống "ảo giác khớp nhầm hàng/cột" (Anti-Aliasing & Label-Free QC Audit) theo ngưỡng chuẩn ĐATN (`CLO1–CLO4`):** Vì chấm điểm bằng ghép gần nhất tự động có thể bị mù trước lỗi trượt nguyên $\pm 1$ hàng/cột, bắt buộc báo cáo kèm bộ chỉ số không thể gian lận bởi trượt hàng: `Aisle-Intrusion Rate (%)` (mục tiêu `< 3–5%` trên vùng `.gpkg` chuẩn), `GPKG Hole Rate (%)`, `Cross-Frame Module-ID Agreement (%)` (đo thực tế đạt `78,31%` trên `TN19_31M_STRIDE1` và `72,28%` trên `TNDL_34M_STRIDE1`, tăng `+16,77%` so với `stride = 3`), `Strip Closure Error (m)`, số khung được `Negative-Space` hiệu chỉnh và số khung đẩy `PENDING_QC` (kết hợp kiểm chứng chồng lớp trực quan UTM tại vùng lõi giữa dải bay của cả 4 nhà máy). Ngưỡng mục tiêu hoàn thành Đầu việc 4.2 chuẩn ĐATN: `Median 2D < 12–15 cm`, `P95 < 45–50 cm`, `Mean IoU ≥ 0,70–0,75`.
  * **Bổ sung vá Lỗ hổng Phương pháp luận (`Lỗ hổng 1, 2, 4` — TUYỆT ĐỐI KHÔNG train thêm mô hình nào) cho `task2_2` & `task2_3`:**
    1. **Vá Lỗ hổng 1 (`Val -> Strict Test` — Chỉ chạy inference `~5–10 phút`, 0 train lại):** Dùng các trọng số `.pt`/`.pth` đã lưu sẵn trong `data/artifacts/training_runs/module2_week2/` để chấm lại bảng khảo sát 9–10 mô hình trên **`Valid`**; đồng thời tách báo cáo minh bạch thêm dòng **`Strict Untouched Test`** (`171` ảnh AI 2A và `329` ảnh AI 2B chưa từng tham gia Subset 30%) bên cạnh `Overall_Test_15m`.
    2. **Vá Lỗ hổng 2 (`Valid AI 2B` có `0` hộp `ModuleOpenCircuit` — Chỉ chạy eval `~2 phút`, 0 train lại):** Giải trình giới hạn vật lý thực địa (cụm lỗi duy nhất dài `43,6m` không thể cắt 2 đệm `15m`) và chạy đánh giá trên **`Synthetic Val OBB`** (dán cụm `ModuleOpenCircuit` lên nền lành `Valid` bằng hàm `Ironbow ΔY Copy-Paste` đã có) để kiểm chứng chiến lược trị lớp hiếm trước khi nhìn `Test`.
    3. **Vá Lỗ hổng 4 (Khảo sát 2 tầng — 0 train thêm):** Tổng hợp sẵn bảng số liệu công bố ngoài mạng (`COCO / DOTA`, `IEC TS 62446-3`, `IEA PVPS Task 13`) kèm chú thích biên giới học thuật cho Chương 2, tách bạch với bảng tự đo ở Chương 5; giữ nguyên toàn bộ kết quả cố định `seed=42` đã huấn luyện và nêu rõ kiểm định đa hạt giống ở mục Hạn chế/Hướng mở Chương 7.
  * **Chuẩn bị gói phụ thuộc `WORKER_MODE=REAL_AI` & Đồng bộ trọng số:** Bổ sung nhóm dependency tùy chọn `[ai]` (`ultralytics`, `onnxruntime`, `pyproj`) vào `modules/module2_uav_thermal_ai/pyproject.toml` (phục vụ `Dockerfile.worker`) và bổ sung kiểm tra 3 tệp trọng số `.pt` (`AI 1`, `AI 2A`, `AI 2B`) vào `infra/check_sync_artifacts.py`.

#### Đầu việc 4.3 (Thành viên 3 – Module 3): Xây dựng API Quản lý Chiến dịch Bay (Đủ 4 Tham số Môi trường IEC 62446-3) & Luồng Upload Đa luồng trong Rust `Axum`
* **1. Phải làm những gì:**
  * Hoàn thiện chức năng tạo chiến dịch bay mới trên Web (nhập thông số bức xạ $G_{\text{POA}}$ `irradiance_wm2`, tốc độ gió `wind_speed_ms`, độ ẩm `relative_humidity_pct`, nhiệt độ phản xạ nền trời `reflected_temp_c`, hệ số phát xạ kính `emissivity` mặc định `0.85`, độ cao bay) và luồng tải lên hàng trăm cặp ảnh `_W.JPG` & `_T.JPG` đẩy vào hàng đợi `Redis` để chạy AI thật.
* **2. Dùng những bộ dữ liệu gì:**
  * Các lô ảnh khảo sát thực tế của 4 trang trại trong [1. Khảo sát điện mặt trời Ninh Thuận -4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9).
* **3. Cách thức làm:**
  * Trong Backend Rust `Axum`, kiểm tra điều kiện môi trường: nếu $G_{\text{POA}} < 600\text{ W/m}^2$ thì tự động hiển thị cảnh báo *"Bức xạ dưới ngưỡng chuẩn IEC TS 62446-3 ($600\text{ W/m}^2$)"* trên giao diện; tự động đọc `DewarpFlag`, mã dải bay `strip_id` và thứ tự ảnh `strip_sequence_idx` lưu vào bảng `raw_image_pairs` và phát tiến độ xử lý qua `SSE/WebSocket`.
  * **Vá Edge Case "Bóng ma cấp CSDL" khi hoàn tất Đợt bay Mới nhất tiếp theo (`02_triggers.sql` / hàm hoàn tất đợt bay):** Do Trigger `trg_sync_module_health_after_inspection` chỉ kích hoạt `FOR EACH ROW` trên các tấm pin có log trong `module_inspection_logs`, nên các tấm pin từng lỗi ở đợt bay cũ nhưng đã lành (không còn log lỗi) ở đợt bay mới hơn có `flight_date = MAX(flight_date)` sẽ vẫn giữ `current_coa_class = 2/3` cũ trong `solar_modules`. Bổ sung bước đối soát khi một đợt bay toàn trạm có `flight_date = MAX(flight_date)` chuyển sang `COMPLETED`: chạy câu lệnh `UPDATE solar_modules SET current_health_status = 'NORMAL', current_coa_class = 1` cho các tấm thuộc `plant_id` không có bản ghi lỗi hợp lệ (`qc_status <> 'QC_REJECTED'`) trong đợt bay mới nhất đó.
* **4. Khảo sát như thế nào:**
  * Đo tốc độ upload và trích xuất metadata bất đồng bộ bằng `Tokio` trong Rust cho lô `500` cặp ảnh; đồng thời chạy `trunk build --release` (đã bật `data-wasm-opt="z"`) để đo và ghi bổ sung **kích thước gói `.wasm` sau tối ưu `wasm-opt -Oz`** (`KB` raw / `gzip`) vào báo cáo hiệu năng Module 3 (hoàn tất nốt chỉ tiêu của Đầu việc 2.4).
  * **Bổ sung chuẩn hóa Bước 3 PTTKHT, Đối chứng CSDL/Backend & Vá Lỗ hổng 4 (Khảo sát 2 tầng):** Bổ sung **Bảng Phân tích Mối quan hệ Thực thể (`1-N`, `1-1`)** và **Từ điển Dữ liệu 7 Bảng** vào `docs/pttkht/PTTKHT_Buoc1_2_3_UseCase_ERD.md`; gom sẵn số liệu công bố ngoài mạng (`TechEmpower Benchmarks`, `OGC / Mapbox MVT v2.1`, `Typst TU Berlin`) cho Chương 2; đồng thời chạy thêm 2 phép đo thực nghiệm đối chứng ngắn: **`PostGIS ST_AsMVT` vs `MongoDB 2dsphere`** trên `36.739` tấm `TN19` và **`Rust Axum` vs `Python FastAPI`** ở mức `500 req/s` để chứng minh lựa chọn công nghệ hoàn toàn bằng con số.

---

### TUẦN 5 (`14/12/2026` – `20/12/2026`): Thuật toán Hungarian Gán mã `module_id`, Khử Trùng lặp Đa Góc nhìn (`Multi-View Deduplication`), Trigger An toàn Thời gian & Giao diện Lịch sử Đợt bay Không Bị "Bóng ma Trạng thái"

#### Đầu việc 5.1 (Thành viên 1 – Module 1): Tối ưu hóa Mô hình AI 1 sang `ONNX Runtime` & Đóng gói Pipeline Hoàn thiện `.gpkg` Tự động
* **1. Phải làm những gì:**
  * Xuất mô hình AI 1 sang chuẩn `.onnx` (FP16/FP32) và đóng gói luồng tự động: khi nạp bản đồ Ortho `.tif` và file `.gpkg` lên hệ thống, tự động phát hiện và điền khuyết toàn bộ vùng tấm pin bị méo, cập nhật vào bảng `solar_modules` của PostGIS.
* **2. Dùng những bộ dữ liệu gì:**
  * Trọng số AI 1 của TV1 cùng bộ file `.gpkg` và `.tif` của 4 trang trại.
* **3. Cách thức làm:**
  * Chuyển đổi `.pt` sang `.onnx`, tích hợp thẳng với thư viện `spatial_grid_index` để đánh dấu `is_distorted_recovered = TRUE` cho các tấm pin vùng méo được khôi phục.
* **4. Khảo sát như thế nào:**
  * Lập bảng so sánh dung lượng tệp (`MB`), tốc độ suy luận (`FPS / ms/ảnh`), mức chiếm dụng `VRAM / RAM` và độ lệch $\Delta\text{mAP@50}$ giữa `PyTorch FP32` với **`ONNX Runtime` trên CPU Laptop trạm mặt đất (không cần phần cứng nhúng) và GPU (`FP16 / INT8`)**.

#### Đầu việc 5.2 (Thành viên 2 – Module 2): Thuật toán Ghép cặp Tối ưu Hungarian Hai Ngưỡng, Hợp nhất Khử Trùng lặp Đa Góc nhìn (`Multi-View Observation Aggregation`) & Đồng bộ An toàn Thời gian về `solar_modules`
* **1. Phải làm những gì:**
  * Gọi hàm `get_candidates_in_radius(plant_code, x, y, radius=0.524)` từ thư viện `spatial_grid_index` của TV1 để lấy danh sách ứng viên, giải thuật toán **Hungarian (Kuhn-Munkres)** hai ngưỡng để xác định từng lỗi nhiệt rơi vào mã `module_id` nào, **hợp nhất các phát hiện trùng lặp từ nhiều ảnh bay chồng lấn 70–80% trên cùng một `module_id`** và kích hoạt Trigger đồng bộ an toàn thời gian về bảng `solar_modules`.
* **2. Dùng những bộ dữ liệu gì:**
  * Tọa độ các tấm pin và lỗi nhiệt sau khi chiếu ở Đầu việc 4.2 cùng thư viện `spatial_grid_index` của TV1 trên dữ liệu 4 trang trại.
* **3. Cách thức làm:**
  * **Bước 1 (Hungarian Matching trên từng khung ảnh):** Lập ma trận chi phí $C_{ij} = \alpha(1 - \text{IoU}_{ij}) + (1 - \alpha)(d_{ij}/d_{\max})$ trên tập ứng viên lân cận do R-Tree/KD-Tree của TV1 trả về và giải bài toán phân công một-đối-một bằng `scipy.optimize.linear_sum_assignment`.
  * **Bước 2 (Dual-Threshold Gating + Liên kết Cổng QC Không gian Âm & Đồng thuận Đa khung):** Chỉ tự động chốt `module_id` (`qc_status = 'AUTO_VERIFIED'`) khi đồng thời thỏa mãn $\text{IoU} \ge 0,50$, $\Delta d < 52,4\text{ cm}$, `Decision Margin` $\ge 0,15$, khung ảnh vượt cổng `Aisle-Intrusion Rate ≤ 8%` từ Đầu việc 4.2, và kiểm tra đồng thuận mã khi cùng 1 điểm lỗi nhiệt nhìn thấy trên $\ge 2$ khung liên tiếp (mặc định vận hành đặt `MIN_OBS_AUTO_VERIFY=1` để giữ tải duyệt O&M hợp lý trên dữ liệu thực địa, còn `MIN_OBS_AUTO_VERIFY=2` là chế độ siết chặt tùy chọn qua biến môi trường — đo thực tế khi đổi `1 → 2`: `TN19` `94 → 61` AUTO, `BIM2` `6 → 3` AUTO, `TNDL` giữ `4 → 4`); nếu vi phạm bất kỳ cổng nào (biên quyết định $< 0,15$ hoặc xung đột mã `ID_CONFLICT` giữa các khung liên tiếp) thì lập tức gắn cờ `PENDING_QC`.
  * **Bước 3 (Hợp nhất Khử trùng lặp Đa góc nhìn & Trigger Kiểm tra `MAX(flight_date)`):** Gom nhóm toàn bộ các phát hiện trong cùng đợt bay theo bộ khóa `(campaign_id, module_id, fault_class)`:
    * Chọn bức ảnh có góc nhìn gần tâm quang học nhất (**nadir nhất** — tức có `MIN(dist_to_image_center_px)`) làm cặp ảnh minh chứng đại diện (`best_image_pair_id`, cắt `RGB Crop` & `Thermal Crop`).
    * Lấy giá trị `MAX(temp_delta_measured_c)` và đếm số lần quan sát `observation_count` để ghi 1 bản ghi duy nhất vào bảng `module_inspection_logs` (`ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE`, chỉ gán `iec_coa_class IN (2, 3)` kèm `om_priority`). Trigger `trg_sync_module_health_after_inspection` kiểm tra nếu `flight_date` của đợt bay bằng `MAX(flight_date)` của nhà máy thì tự động chọn lỗi có mức độ nghiêm trọng cao nhất cập nhật vào `solar_modules`.
* **4. Khảo sát như thế nào:**
  * Lập bảng so sánh giữa **Gán tham lam (Greedy Nearest Neighbor)** với **Thuật toán Hungarian Hai Ngưỡng + Multi-View Deduplication**: đo `Top-1 Module ID Accuracy (%)` trên **tập kiểm định độc lập không tự gán nhãn** (Bộ Hạt giống Vàng `Golden Audit Set` `N = 40` tấm đối sánh thị giác `UAV ↔ Orthomosaic .pmtiles z=21`, nhằm tránh hoàn toàn ảo giác khớp nhầm hàng/cột): triệt tiêu `100%` xung đột gán trùng (`5,706% → 0,000%`), nâng `AUTO_VERIFIED` đơn khung khắc nghiệt khác mùa/non-RTK lên **`81,48%`** (`+16,62%` so với Greedy; đạt đồng thuận đa khung `CF-ID Agreement = 92,90%` trên `TN19_31M_STRIDE1` ở Tuần 6) với tỷ lệ chủ động đẩy `PENDING_QC` ở mức hợp lý **`~15%`** trên dải chuẩn `stride = 1` (`TN19_31M_STRIDE1`: `15,1%`), khảo sát độ nhạy `Decision Margin` (`0,05 / 0,10 / 0,15 / 0,20 / 0,30 / 0,40` trên `49.945` tấm), tỷ lệ nhảy nhầm sang tấm bên cạnh (`Aliasing Rate %`), `Cross-Frame ID Agreement (%)` (chạy dải đầy đủ `stride = 1`, overlap `80%`) và số lượng bản ghi trùng lặp được lọc bỏ nhờ `Multi-View Aggregation`.
  * **Bổ sung Tối ưu Không Phần cứng & Khắc phục AGC (`Đầu việc 5.2B`):**
    1. Xuất `AI 2A` & `AI 2B` sang **`ONNX Runtime (CPU Laptop / CUDA FP16 / INT8)`**, đo đối sánh dung lượng, độ trễ và $\Delta\text{mAP@50}$.
    2. Triển khai **Đường ống Producer–Consumer 3 giai đoạn** (`ThreadPool libdirp` $\rightarrow$ `GPU Batch AI 2A+2B` $\rightarrow$ `Homography + Hungarian + Bulk UPSERT`) trong `redis_consumer.py` và đo thông lượng (`cặp ảnh/giây`, tổng phút xử lý `1.000` cặp ảnh) so với chạy tuần tự 1 luồng.
    3. Thử nghiệm tái tạo ảnh `Ironbow` động từ ma trận nhiệt độ `16-bit libdirp` trên `56` ảnh `HardAGC_39M_TT12` để đánh giá mức cải thiện trên tầng ảnh bị bão hòa `AGC`.

#### Đầu việc 5.3 (Thành viên 3 – Module 3): Xây dựng Giao diện Chẩn đoán Chi tiết từng `module_id` & Chuyển đổi Lịch sử các Lần bay bằng `removeFeatureState` + Bộ lọc `['in', ['id'], ...]` (Không Bị "Bóng ma Trạng thái")
* **1. Phải làm những gì:**
  * Hoàn thiện bảng điều khiển (Inspector Drawer) trên giao diện Web: cho phép chọn 1 trong 4 trang trại, chuyển đổi xem lại bất kỳ đợt bay nào trong lịch sử mà không bị dính "bóng ma trạng thái" của đợt bay mới nhất, lọc tấm pin theo 4 loại lỗi nhiệt hoặc cấp độ `CoA 1 (Normal) / CoA 2 / CoA 3`, bấm vào từng tấm pin trên bản đồ để xem chi tiết.
* **2. Dùng những bộ dữ liệu gì:**
  * Dữ liệu thực tế từ 7 bảng PostGIS của cả 4 nhà máy.
* **3. Cách thức làm (Đã vá kín Bug "Bóng ma trạng thái" & Giới hạn `setFilter` theo [MapLibre Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213)):**
  * **Bước 1 (Chuyển đổi đợt bay lịch sử sạch 100%):** Khi người dùng chọn xem một `campaign_id` cũ trong lịch sử (`isHistoricalView = true`), giao diện thực hiện đúng 3 bước:
    1. Gọi [map.removeFeatureState](https://maplibre.org/maplibre-gl-js/docs/API/classes/Map/) `({ source: 'solar_modules', sourceLayer: 'solar_modules_layer' })` để xóa sạch mọi trạng thái cũ.
    2. Gọi API `GET /api/campaigns/{campaign_id}/fault_states` lấy gói JSON siêu nhẹ (`~20 KB`) chỉ gồm `{ mvt_id, fault_class, iec_coa_class, om_priority }` của các tấm bị lỗi trong đợt bay đó và áp `map.setFeatureState` hàng loạt.
    3. Cập nhật biểu thức `fill-color` sang `["coalesce", ["feature-state", "coa_class"], 1]` (để các tấm pin khỏe mạnh ở đợt bay cũ mặc định nhận giá trị `1 = CoA 1 Normal` thay vì đọc cột `["get", "current_coa_class"]` của đợt bay mới nhất).
  * **Bước 2 (Bộ lọc lỗi tương thích kiến trúc MapLibre):** Khi người dùng chọn bộ lọc *"Chỉ hiện tấm pin lỗi CoA 3 / Loại lỗi X"*, không dùng `["feature-state", ...]` trong `setFilter`, mà lấy danh sách `faultMvtIds` từ mảng JSON trong bộ nhớ và gọi `map.setFilter('solar-modules-fill', ['in', ['id'], ['literal', faultMvtIds]])` (hoặc đặt `fill-opacity: 0` trong `paint` cho các tấm có `coa_class == 1`).
  * **Bước 3 (Đồng bộ `active_faults` khi lọc `COA2 / COA3` sau sự kiện SSE trong `solar_frontend/src/main.rs`):** Khi vừa khởi tải nhà máy / đợt bay mới nhất hiện hành, gọi luôn `GET /api/campaigns/{latest_id}/fault_states` để nạp đầy đủ danh sách lỗi hiện có vào Signal `active_faults`, giúp luồng SSE sau đó chỉ việc `upsert` nối thêm vào danh sách đầy đủ — tránh trường hợp bật `has_feature_overlay = true` sau 1 gói SSE lẻ làm bộ lọc `COA2 / COA3` (`FEATURE_STATE_IDS`) ẩn mất các tấm lỗi đã có sẵn trong DB trước đó của cùng đợt bay.
* **4. Khảo sát như thế nào:**
  * Đo độ trễ phản hồi giao diện (`< 16 ms`) và kiểm chứng thực nghiệm: tấm pin bị lỗi ở đợt bay tháng 10 nhưng khỏe mạnh ở đợt bay tháng 4 khi chuyển về tháng 4 sẽ hiển thị màu xanh bình thường (`CoA 1`) 100%, không bao giờ bị tô đỏ nhầm.

---

### TUẦN 6 (`21/12/2026` – `27/12/2026`): Gia cố Đúng đắn Dữ liệu/Hiệu năng (`Pre-M2 Hardening`), Kiểm nghiệm Chéo Đa Độ cao ($5 \times 5\text{ px/cell}$ Phụ lục A.1 IEC 62446-3), Xuất PDF `Typst` Thật & Báo cáo Giữa kỳ Mốc M2 (30%)

#### Đầu việc 6.0 (Cả nhóm — 2 ngày đầu Tuần 6): Gia cố Tính Đúng đắn Dữ liệu, Hiệu năng & An toàn Runtime trước khi Chạy Thực nghiệm M2 (`Contract-Preserving Hardening`)
* **1. Phải làm những gì (Bảo toàn 100% `ERD 7 bảng chuẩn 3NF` & `DATA_CONTRACT.md`):**
  * Trước khi chạy thực nghiệm toàn trình 4 nhà máy và demo trước GVHD + GV Phản biện tại **Mốc M2 (`30%` điểm)**, cả 3 thành viên rà soát và vá dứt điểm các điểm nghẽn làm sai lệch số liệu hiển thị, lỗi biên toán học/vật lý và nguy cơ tràn RAM khi tải lô lớn:
    * **TV3 (`solar_backend`, `PostGIS` & `solar_frontend`):**
      1. Tách truy vấn `get_blocks_summary` thành 2 CTE độc lập (`string_stats` và `module_stats`) để triệt tiêu hoàn toàn bẫy **Tích Đề-các SQL** làm nhân sai số lượng tấm pin và lỗi `CoA 2 / CoA 3` trên cây phân khu; đồng bộ công suất `capacity_mwp` của 4 nhà máy động từ `GET /api/plants` thay cho hằng số tĩnh trên UI.
      2. Gia cố Trigger PostGIS (`02_triggers.sql`): bỏ qua các đợt bay `PENDING` rỗng chưa có kết quả khi xét `MAX(flight_date)` và bổ sung đối soát sau khi xóa chiến dịch (`AFTER DELETE`) để triệt tiêu lỗi *Ghost State* cấp CSDL; bổ sung chỉ mục tìm kiếm `pg_trgm` GIN (và cột chiếu sẵn `geom_3857 GEOMETRY(Polygon, 3857)` tối ưu cắt tile ở mức zoom toàn trạm).
      3. Chuyển luồng Multipart upload sang ghi stream từng chunk ra đĩa + kiểm tra chữ ký nhị phân JPEG (`0xFF 0xD8 0xFF`) chống tràn bộ nhớ OOM + chia lô upload trên UI theo đợt nhỏ (`5–8 cặp ảnh/request`, `< 50 MB`); đổi `tile_cache` sang vô hiệu hóa chọn lọc theo `plant_id` kèm `ETag` (thay cho `clear()` toàn cục); chuẩn hóa `AppError` ẩn chuỗi lỗi SQLx thô khỏi HTTP `500`; trên `maplibre_bridge.js` thêm hàng đợi chờ `map.isStyleLoaded()`, gộp `mousemove` qua `requestAnimationFrame`, gắn `request_epoch` chống đè phản hồi cũ và debounce ô tìm kiếm `250 ms`.
    * **TV1 (`spatial_grid_index` & Module 1):** Tách rõ nhánh `if fallback_u is not None:` khỏi `elif u[0] < 0.0:` trong `index.py` (tránh đảo ngược vector trục PCA hướng Tây); cắt tỉa sớm các cửa sổ trượt ngoài `aoi_union`, bỏ `iterrows()` và lọc chồng lấn bằng `STRtree` + lưới băm không gian $O(\log N)$ trong `ortho_gpkg_pipeline.py`; sửa lỗi cú pháp nhỏ trong script tiện ích QGIS (`aoi_boundary_TN19.py`).
    * **TV2 (Module 2 & AI Worker):** Kiểm tra `math.isfinite(...)` chặn giá trị `NaN/Inf` nhiệt độ lọt xuống `CoA 2` trong `iec_62446_3_classifier.py` và sửa giá trị khởi tạo `best_mean_iou` khi không có điểm khớp trong `dual_sensor_align.py`; cô lập bộ trích xuất & cache đặc trưng SIFT theo từng phiên xử lý dải bay (an toàn đa luồng, bỏ biến toàn cục không khóa); dùng `psycopg_pool`, đọc tệp ảnh thô 1 lần trên RAM phục vụ cắt ảnh lỗi Nadir, tách `requirements-worker.txt` gọn nhẹ (chỉ nạp `onnxruntime`, bỏ `torch` khỏi container runtime) và kiểm tra `Path Jail` (`Path.is_relative_to`) cho mọi đường dẫn tệp nhận từ Redis.
* **2. Khảo sát & Kiểm chứng như thế nào:**
  * Chạy bộ unit test (`cargo test`, `cargo check -p solar_frontend --target wasm32-unknown-unknown`, `pytest`) và đối chiếu trực tiếp tổng `SUM(module_count)` trên API `/blocks_summary` khớp chính xác 100% với `145.979` tấm pin trong PostGIS (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`), mức ngốn RAM của `solar_backend` giữ phẳng khi upload liên tiếp nhiều dải bay.

#### Đầu việc 6.1 (Cả nhóm): Chạy Thực nghiệm Toàn trình `REAL_AI` trên Cả 4 Trang trại & Nghiệm thu Mốc Giữa kỳ M2 (30% điểm)
* **1. Phải làm những gì:**
  * Trên nền mã nguồn đã gia cố sạch lỗi ở `Đầu việc 6.0`, cả nhóm chạy toàn bộ dữ liệu thật của cả 4 trang trại qua chế độ `WORKER_MODE=REAL` (bật đầy đủ cổng đồng thuận đa khung `stride = 1`) để chốt số liệu hoàn chỉnh và trình diễn tại buổi chấm giữa kỳ (**Mốc M2 – 30% điểm**).
* **2. Dùng những bộ dữ liệu gì:**
  * Toàn bộ bộ file `.gpkg`, ảnh Ortho `.tif` và cặp ảnh lẻ `_W.JPG` & `_T.JPG` của 4 trang trại (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`).
* **3. Cách thức làm:**
  * Chạy trọn vẹn Pipeline 1 và Pipeline 2 cho cả 4 nhà máy, nạp đầy đủ vào PostGIS và kiểm tra trực tiếp trên giao diện Web Quản trị Bản sao số (bao gồm cả thao tác tạo/xóa đợt bay nháp, đổi lịch sử đợt bay và lọc `CoA 2 / CoA 3`).
* **4. Khảo sát như thế nào:**
  * Đo tổng thời gian xử lý toàn trình (End-to-End Throughput), độ trễ cập nhật `Worker -> Trigger -> Pub/Sub -> SSE -> WebGL` (`< 100 ms`), độ chính xác gán mã khi bật đồng thuận đa khung `stride = 1` và xuất bộ bảng tổng hợp kết quả thực nghiệm giữa kỳ.

#### Đầu việc 6.2 (Thành viên 1 & Thành viên 2): Khảo sát Độ nhạy Đa Độ cao (`31m`, `35m`, `42m`, `87m` — Giải trình Ngưỡng $5 \times 5\text{ px/cell}$ Phụ lục A.1 IEC 62446-3), Kiểm nghiệm Chéo Đa Cảm biến & Phân tích Ca lỗi (`Failure Cases`)
* **1. Phải làm những gì:**
  * Thực hiện bài kiểm nghiệm chéo giữa các độ cao bay (Cross-Altitude) gắn liền với **phân tích quang học ngưỡng $5 \times 5\text{ pixels/cell}$ theo Phụ lục A.1 của [IEC TS 62446-3:2017](https://datatec.es/wp-content/uploads/2019/09/Normativa-IEC-TS-62446-3.pdf)**, kiểm nghiệm chéo giữa các trang trại có camera khác nhau (`ZH20T`, `M2EA`, `Zenmuse P1`), và tổng hợp bộ **Phân tích định tính + định lượng các ca lỗi điển hình (`Failure Cases`)** chuẩn bị cho Chương 5.
* **2. Dùng những bộ dữ liệu gì:**
  * Dữ liệu 4 tầng độ cao tại [ThuanNam19\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1nKL1GspOozQI_p4wT0ag-9gmeWVX7pD-) và dữ liệu của [BIM2\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1CDPEBNRe62Ww0FEpxhtZ5eI15oRB2Ynx), [ThuanNamDucLong\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/1VOOgETSe7tz01MwSoQH8UEZUsJ4FYsZ4), [ThienTan\_Export](https://www.google.com/search?q=https://drive.google.com/drive/folders/15PpXKcDpTmQzyksb6AUqgixrLBb6Oy3O).
* **3. Cách thức làm:**
  * Tính toán và đối chiếu GSD nhiệt thực tế của Zenmuse H20T ($f = 13,5\text{ mm}, p = 12\ \mu\text{m}$): ở `31m` ($\text{GSD}_{\text{thermal}} \approx 2,75\text{ cm/px} \rightarrow 5,7 \times 5,7\text{ px/cell}$, đạt chuẩn cấp cell), ở `35m` ($\approx 3,11\text{ cm/px} \rightarrow 5,0 \times 5,0\text{ px/cell}$, chạm biên chuẩn), và ở `42m` ($\approx 3,73\text{ cm/px} \rightarrow 4,2 \times 4,2\text{ px/cell}$).
  * Đo mức suy giảm hiệu năng $\Delta\text{mAP}$ và mức suy giảm nhiệt độ cực đại $\Delta T_{\text{measured}}$ do hiệu ứng trung bình hóa diện tích điểm ảnh (*Spot-Size Effect*) ở `42m` so với `31m–35m`.
* **4. Khảo sát như thế nào:**
  * Lập bảng phân tích mối tương quan giữa độ cao bay, $\text{GSD}_{\text{thermal}}$ (cm/px), số pixel trên mỗi tế bào quang điện ($15,6\text{ cm}$), tốc độ bay khảo sát (ha/giờ) và độ chính xác chẩn đoán lỗi để chứng minh khuyến nghị bay ở **`31m – 35m`** là hoàn toàn có cơ sở vật lý quang học; đồng thời trích xuất bộ minh họa *Worst-case Failure Cases* (bóng mây/bụi bẩn phản xạ, mép ghép mất phổ ảnh, bão hòa AGC `39m`).

#### Đầu việc 6.3 (Thành viên 3 – Module 3): Hoàn thiện Giao diện Kiểm duyệt QC (`CLO2`) & Kết xuất Biên bản Bảo trì PDF Thật Chuẩn IEC TS 62446-3 bằng `Typst` (`tokio::task::spawn_blocking` + Tải Blob PDF trên WASM)
* **1. Phải làm những gì:**
  * Hoàn thiện màn hình duyệt nhanh trên Web cho các bản ghi `PENDING_QC` (trả đầy đủ `affected_modules` gồm cả tấm cũ và tấm mới khi gán lại `corrected_module_id`).
  * Thay thế hoàn toàn hàm stub tạm bằng luồng **biên dịch và tải xuống tệp PDF biên bản kiểm định nhiệt thật (`> 0 bytes`, mở đọc in ấn chuẩn xác)** theo tiêu chuẩn IEC TS 62446-3.
* **2. Dùng những bộ dữ liệu gì:**
  * Bảng `module_inspection_logs`, `flight_campaigns`, `solar_modules` trong PostGIS và mẫu `templates/iec_62446_3_report.typ`.
* **3. Cách thức làm (Bọc `Typst` trong `tokio::task::spawn_blocking` & Tải Blob ở `solar_frontend`):**
  * Trong handler của `solar_backend`, bọc lệnh biên dịch `Typst` bên trong **`tokio::task::spawn_blocking(move || render_iec_report_pdf(...))`** để không bao giờ làm nghẽn các luồng async đang phục vụ Vector Tiles `.mvt`, trả mảng byte PDF thật kèm header `Content-Disposition: attachment; filename="IEC_62446_3_Report_<campaign>.pdf"`.
  * Trên `crates/solar_frontend`, nhận dữ liệu nhị phân PDF, khởi tạo `web_sys::Blob` (`application/pdf`) + `Url::create_object_url_with_blob` để trình duyệt tự động tải tệp `.pdf` hoàn chỉnh về máy người dùng ngay khi bấm nút `Xuất PDF IEC`.
  * Mẫu biên bản `.typ` in song song cả $\Delta T_{\text{measured}}$ (kèm phân hạng `CoA 2 / CoA 3` và độ ưu tiên O&M `LOW / MEDIUM / HIGH`) và $\Delta T_{\text{norm}}$ (quy về $1000\text{ W/m}^2$), thông số môi trường ($G_{\text{POA}}, \varepsilon = 0,85$, độ ẩm, nhiệt độ phản xạ), danh sách `module_id` bị lỗi và cặp ảnh RGB – Nhiệt minh chứng.
* **4. Khảo sát như thế nào:**
  * Đo thời gian kết xuất báo cáo PDF thật (`50 / 200 / 500` tấm lỗi) bằng **`Typst v0.12.0` CLI trong `spawn_blocking` (thực đo `227–513 ms`, mục tiêu CLI `< 550 ms`; mốc `< 150 ms` áp dụng cho crate nhúng nội tiến trình)** đối chứng với `Headless Chrome / LaTeX` (kiểm chứng không làm tăng độ trễ luồng `.mvt` đang chạy song song), và thống kê tỷ lệ các ca cần con người kiểm duyệt làm minh chứng trực tiếp cho `CLO2`.

---

## PHẦN III: CHI TIẾT TỪNG ĐẦU VIỆC GIAI ĐOẠN 3 (TUẦN 7 – TUẦN 9: `28/12/2026` – `17/01/2027`)
*(Mục tiêu kết thúc Giai đoạn 3: Đóng gói triển khai thực tế 2 tầng **`Field GCS Docker` + `Cloud VPS (.id.vn + Cloudflare R2 + NGINX + CI/CD ghcr.io)`**; hoàn thành **03 quyển Báo cáo ĐATN viết riêng theo cấu trúc 7 chương chuẩn Bộ môn KHMT** $\le 150$ trang/quyển + **01 bộ Slide bảo vệ chung** theo đúng quy tắc Mở đầu không nêu thuật toán và nộp đúng hạn `17/01/2027` hướng tới **Mốc bảo vệ M3 – 50% điểm**).*

### TUẦN 7 (`28/12/2026` – `03/01/2027`): Chốt `Hình 1.1` Ranh giới Cá nhân, Đóng gói `docker-compose.yml` 1 Lệnh, Triển khai Hybrid Cloud (`.id.vn` + `Cloudflare R2` + `CI/CD`) & Viết Song song Chương 1 $\rightarrow$ Chương 5 của 03 Quyển Riêng

#### Đầu việc 7.0 (Cả nhóm — 2 ngày đầu Tuần 7; TV3 chủ trì hạ tầng, TV1 & TV2 phối hợp): Thống nhất Tài sản Học thuật Chung & Triển khai Thực tế Mô hình Lai 2 Tầng (`Field GCS Local` + `VPS .id.vn / Cloudflare R2 / CI-CD`)
* **1. Chốt Tài sản Học thuật Nền tảng cho 03 Quyển Riêng:**
  * Vẽ chung sơ đồ khối tổng thể hệ thống (`Hình 1.1`), trong đó mỗi thành viên dùng khung nét đứt đỏ khoanh đúng phân hệ của mình (*"Phạm vi đồ án cá nhân"*) trên quyển riêng; thống nhất danh mục chữ viết tắt, bảng ký hiệu toán học và bộ số liệu chuẩn V3 đã nghiệm thu ở Mốc M2 (`145.979` tấm pin trên 4 nhà máy).
* **2. Hoàn thiện Topology `docker-compose.yml` Chạy 1 Lệnh (`CLO2` & `CLO5`):**
  * Bổ sung `.dockerignore` ở thư mục gốc (loại trừ `data/`, `runs/`, `propotypes/`, `graphify-out/`, `.git`).
  * Xây dựng `infra/Dockerfile.frontend` multi-stage (`trunk build --release` biên dịch `solar_frontend` sang `wasm32-unknown-unknown` $\rightarrow$ đóng gói vào `nginx:alpine`) làm **Web Server kiêm Cổng Reverse Proxy Single-Origin**:
    * `location /`: phục vụ tĩnh gói `Leptos WASM` (`try_files $uri $uri/ /index.html;`, bật nén `gzip`/`brotli` cho `.wasm` & `.js`).
    * `location /api/`: chuyển tiếp về `http://backend:8080` (nhờ chạy cùng một origin nên xóa bỏ hoàn toàn `CorsLayer::permissive()`); riêng `location /api/events/stream` tắt bộ đệm (`proxy_buffering off; proxy_cache off; proxy_read_timeout 3600s;`) đảm bảo luồng `SSE` đẩy màu lỗi thời gian thực `< 100 ms`; đặt `client_max_body_size 100M;` khớp với cơ chế chia lô upload `< 50 MB/request` từ Tuần 6.
  * Gia cố vận hành container chuẩn Linux: giữ nguyên quyền hạn tối thiểu non-root (`USER appuser`, `USER worker`), đóng cổng nội bộ `PostGIS (5432)` và `Redis (6379 + requirepass)` khỏi Internet (chỉ bind `127.0.0.1` khi debug local), cấu hình xoay vòng log (`max-size: "10m"`, `max-file: "3"`), giới hạn bộ nhớ `mem_limit` và tách tệp `.env` thật đặt riêng trên máy chủ (tuyệt đối không đưa secret vào Git).
* **3. Phân tầng Lưu trữ Lai (`Local Hot Volume` + `Cloudflare R2 Object Storage`) & Xuất bản Tên miền `.id.vn` qua `CI/CD ghcr.io`:**
  * **Tầng dữ liệu nóng cục bộ (`Local Docker Volume`):** Giữ cặp ảnh bay thô `_W.JPG` & `_T.JPG` trên volume chia sẻ trực tiếp giữa `solar_backend` và `ai_worker` để thư viện C FFI `libdirp.so` giải mã bức xạ tốc độ đĩa mà không tốn băng thông tải vòng qua mạng.
  * **Tầng dữ liệu bản đồ đám mây (`Cloudflare R2 Free 10GB` — Chuẩn S3 API, `0đ` phí băng thông Egress):** Đẩy 04 gói bản đồ trực giao `.pmtiles` (`77,82 MB`) lên bucket R2 gắn tên miền phụ `https://cdn.<ten-mien>.id.vn` (cấu hình CORS mở `Range` & `Content-Range` cho giao thức `PMTiles HTTP 206 Partial Content` đã tích hợp sẵn trong `maplibre_bridge.js`), giảm `> 90%` tải băng thông và dung lượng đĩa cho VPS.
  * **Tên miền `.id.vn` + Cloudflare Full (Strict) SSL + Pipeline CI/CD Tinh gọn (`GitHub Actions` $\rightarrow$ `ghcr.io` $\rightarrow$ `VPS`):**
    * Chuyển Nameserver tên miền `.id.vn` sang **Cloudflare DNS**, bật mã hóa đầu-cuối **`Full (Strict)`** (Trình duyệt $\leftrightarrow$ Chứng chỉ Edge Cloudflare $\leftrightarrow$ Chứng chỉ **Cloudflare Origin CA 15 năm** cài trên NGINX của VPS Ubuntu `x86_64` `>= 4GB RAM + 4GB Swap`).
    * Mở rộng `.github/workflows/ci.yml` theo quy trình **Build Once, Deploy Anywhere**: chạy cổng kiểm thử tự động (`cargo test` + `cargo check wasm32` + `pytest` — nếu test lỗi dừng ngay pipeline) $\rightarrow$ đóng gói Docker image gắn nhãn `git SHA` đẩy lên **GitHub Container Registry (`ghcr.io`)** $\rightarrow$ gọi SSH/Webhook sang VPS thực thi `docker compose pull && docker compose up -d` (không biên dịch Rust/WASM trên VPS, hỗ trợ rollback tức thì theo tag SHA cũ).
* **4. Nhánh Mở rộng Theo Yêu cầu GVHD (`7.0B` — Kịch bản B: Additive PoC `PFL + QC-Driven Active Learning` trên nền $\theta^{(0)}$ & Kiểm chứng Trực quan Ánh xạ, Timebox 4–5 ngày, KHÔNG train lại baseline Tuần 1–6 & KHÔNG phá ERD 7 bảng):**
  * **Nguyên tắc khóa phạm vi:** Giữ nguyên **100% trọng số Production & toàn bộ số liệu Tuần 1–6 (`QUY_CHUAN_V3`)** làm **Vòng 0 ($\theta^{(0)}$)**. Tích hợp PFL + AL như một nhánh học thích nghi sau triển khai (*Post-Deployment Continual Adaptation*) độc lập nhằm bảo vệ tiến độ viết 03 quyển thuyết minh.
  * **TV2 (`7.0B-AI` — Mô phỏng Cross-Silo `FedPer / FedBN + QC-Driven AL` trên `AI 2B`):**
    * Khởi tạo từ trọng số `ai2b_thermal_4class_yolo11s_obb_best.pt` ($\theta^{(0)}$), chia `4` Client tương ứng `4` nhà máy Non-IID (`TN19`, `BIM2`, `TNDL`, `TT12`), giữ nguyên tập `Strict Test` độc lập.
    * Định nghĩa chiến lược chọn mẫu **Hybrid QC-Driven AL** kết hợp độ bất định mô hình (`1 - max_conf` / Entropy) và cờ bất định vật lý từ 5 cổng QC (`PENDING_QC`: `Hungarian margin < 0,15`, `ID_CONFLICT`, `Aisle-Intrusion > 8%`, `HardAGC`).
    * Phân tách tham số $\theta_k = (\theta_{\text{shared}}, \phi_k)$: đồng bộ lớp chia sẻ (Backbone/Neck) qua `FedAvg` giữa 4 trạm, **giữ cục bộ tầng cá nhân hóa $\phi_k$** (Detection Head theo `FedPer` hoặc các lớp `BatchNorm` theo `FedBN`) cho từng nhà máy (`R = 3–5` vòng, `E = 3–5` local epochs trên Colab GPU).
    * Xuất bảng thực nghiệm đối chứng 4 cấu hình: *(1) Global Baseline ($\theta^{(0)}$)*, *(2) Local-Only Fine-tune*, *(3) Standard FedAvg + Random Sampling*, và *(4) SolarGIS PFL (`FedPer/FedBN`) + QC-Driven AL* — đo `mAP@50` theo từng trạm, hiệu quả tiết kiệm ngân sách gán nhãn (`%`) và chi phí truyền thông (`MB/vòng` thay vì ảnh UAV gốc, minh chứng **Privacy-by-Design** cho `CLO2` & `CLO3`).
  * **TV3 (`7.0B-Web` — Điểm nối API Active Learning & Cảnh báo QC Dải bay không phá ERD 7 bảng):**
    * Bổ sung endpoint read-only **`GET /api/campaigns/{id}/al_dataset_export`** xuất các bản ghi đã được kỹ sư O&M thẩm định (`HUMAN_CONFIRMED`, `HUMAN_CORRECTED`) từ bảng `module_inspection_logs` kèm đường dẫn crop/tọa độ hộp thành gói JSON/YOLO sẵn sàng nạp vào vòng AL cục bộ của từng trạm (giữ nguyên 100% lược đồ PostGIS 7 bảng).
    * Đồng bộ hoàn chỉnh cơ chế cảnh báo QC dải bay (`unmatched_observations_count`, `mean_aisle_intrusion_rate`, `aisle_intrusion_warning > 8%`, `strip_qc_warning`) từ Redis Pub/Sub $\rightarrow$ `GET /api/campaigns/{id}/fault_states` $\rightarrow$ HUD cảnh báo trên WebGL để ngăn các dải có `0` log ghép được như `TT12_39M` biến mất im lặng.
  * **TV1 (`7.0B-Geo` — Phân tích Non-IID Không gian, Kiểm toán `TT12` & Kiểm chứng Trực quan Ánh xạ `Warped UAV over Ortho Z21`):**
    * Tổng hợp phân bố Non-IID hình học/độ cao/nền đất giữa 4 nhà máy phục vụ thiết kế 4 Client PFL; cập nhật số liệu kiểm toán mẫu phân tầng độc lập `TT12` (`79/80 = 98,75%` Visual Precision cho PCA V3 vs `16/20 = 80,0%` cho ứng viên ONNX-only dư).
    * Xây dựng script xuất bộ ảnh kiểm chứng trực quan **Tầng 1 (`Warped UAV RGB` phủ bán trong suốt `alpha = 50%` / dạng bàn cờ *Checkerboard* đè trực tiếp lên nền `Ortho Z21` từ `.pmtiles` + khoanh đa giác `module_id` đích)** cho `6–8` ca lỗi thật Tuần 6 (`TN19`, `BIM2`, `TNDL`), giúp mắt thường của Hội đồng tự xác nhận độ khớp mép bàn pin & lối đi mà không cần đọc tọa độ GPS thô.

#### Đầu việc 7.1 (Thành viên 1 – Quyển riêng 7 chương): Viết Chương 1 $\rightarrow$ Chương 5 (Phát hiện Tấm pin Xoay hướng & Tái cấu trúc Tô-pô Lưới Bản sao số Vùng Méo Ortho)
* **Nội dung trọng tâm:** Chương 1 (`MT`, `RQ`, `H`, `Hình 1.1`, phương pháp luận `Design Science + Thực nghiệm có kiểm soát`) $\rightarrow$ Chương 2 (Lý thuyết OBB `ProbIoU`, SVD/PCA, `DBSCAN`, `STRtree`/`KD-Tree`, `Sparse CG`, `PMTiles` HTTP Range Requests trên Object Storage + **Bảng khảo sát số liệu công bố ngoài mạng có chú thích biên giới** + Khoảng trống `K1..K4`) $\rightarrow$ Chương 3 (Giải thuật + **Bảng Kế thừa – Thích nghi – Đóng góp mới** + chứng minh độ phức tạp $O(M \log N)$ & $O(I \cdot M)$) $\rightarrow$ Chương 4 (Tập `145.979` tấm & `927` mảnh Ortho V3 chia theo `Block` gồm `BIM2 Val = 7`, quy tắc chọn trên `Val`) $\rightarrow$ Chương 5 (Kết quả khôi phục `+5.955` tấm kèm kiểm toán mẫu phân tầng độc lập `TT12` `79/80 = 98,75%` Visual Precision, `640 vs 1024`, khảo sát 4 họ AI 1, tốc độ `spatial_grid_index`, `PMTiles -80,01%` tổng số ô vs `z14-22` / `-22,01%` ô viền rỗng `z15-21` trên cùng phạm vi raster, bộ ảnh đối chiếu `Warped UAV over Ortho Z21` và phân tích ca lỗi).

#### Đầu việc 7.2 (Thành viên 2 – Quyển riêng 7 chương): Viết Chương 1 $\rightarrow$ Chương 5 (Chẩn đoán Khuyết tật Nhiệt Chuẩn IEC TS 62446-3 & Định vị Cấp Tấm pin từ Cặp Ảnh UAV Đa Cảm biến)
* **Nội dung trọng tâm:** Chương 1 (`MT`, `RQ`, `H`, `Hình 1.1`, phạm vi bay chuẩn `30–35m`, $G_{\text{POA}} \ge 600\text{ W/m}^2$) $\rightarrow$ Chương 2 (Bức xạ Planck & `IEC TS 62446-3`, Brown–Conrady `P=K`, 4 họ Object Detection + **Bảng benchmark công bố COCO/DOTA có chú thích biên giới**, `8-DoF Hartley DLT`, `Hungarian`, cơ sở lý thuyết **Cross-Silo PFL (`FedPer/FedBN`) & Active Learning** + Khoảng trống `K1..K4`) $\rightarrow$ Chương 3 (Giải thuật + **Bảng Kế thừa – Thích nghi – Đóng góp mới** + độ phức tạp `Pruned Hungarian` $O(M \cdot k^2)$ + kiến trúc vòng lặp thích nghi `PFL + QC-Driven AL` trên nền $\theta^{(0)}$) $\rightarrow$ Chương 4 (Dữ liệu RGB `966` ảnh & Thermal `2.306` ảnh cách ly `15m`, chia `4` Client Non-IID theo 4 nhà máy, quy tắc chọn trên `Val` + `Strict Test`) $\rightarrow$ Chương 5 (3 phương pháp giải mã `libdirp`, khảo sát 4 họ + `Pure Scratch vs Pretrained` cho AI 2A/2B, đánh giá 5 tầng độ cao/AGC, bảng 7 chỉ số sai số `Strip Homography` + `Negative-Space QC` + kiểm chứng 4 tầng ánh xạ tọa độ, `Hungarian + Multi-View` trên `Golden Audit Set`, **Tiểu mục thực nghiệm độc lập đối chứng 4 cấu hình `PFL + QC-Driven AL`** và phân tích ca lỗi).

#### Đầu việc 7.3 (Thành viên 3 – Quyển riêng 7 chương): Viết Chương 1 $\rightarrow$ Chương 5 (Phân tích Thiết kế & Xây dựng Nền tảng Bản sao số Hiệu năng cao Quản lý Khuyết tật Nhà máy ĐMT)
* **Nội dung trọng tâm:** Chương 1 (`MT`, `RQ`, `H`, `Hình 1.1`) $\rightarrow$ Chương 2 (PTTKHT, kiến trúc `Polyglot Hybrid` vs `Monolith / Microservices`, giao tiếp Đồng bộ vs Bất đồng bộ, PostGIS R-Tree `GIST`, chuẩn `MVT Protobuf`, `Rust/Tokio`, `WebAssembly`, `Typst`, lưu trữ đối tượng S3/R2 + **Bảng benchmark công bố TechEmpower/OGC có chú thích biên giới** + Khoảng trống `K1..K4`) $\rightarrow$ Chương 3 (**Trọn bộ 6 Bước PTTKHT `B1 -> B5`**, bảng phân tích quan hệ thực thể, từ điển dữ liệu 7 bảng, luồng dữ liệu AI qua 7 bảng + điểm nối read-only `GET /api/campaigns/{id}/al_dataset_export` phục vụ vòng lặp Human-in-the-Loop Active Learning & cảnh báo QC dải bay không phá ERD 7 bảng + lý giải vì sao chọn `PostGIS + JSONB + Redis` thay vì `MongoDB/Qdrant` và vì sao tách rời `Python AI Worker` qua hàng đợi bất đồng bộ thay vì nhét chung 1 tiến trình + độ phức tạp $O(\log N + K_{\text{tile}})$ và $O(1)$ khóa `mvt_id`) $\rightarrow$ Chương 4 (Thiết kế thực nghiệm tải `100–500 req/s`, dữ liệu `145.979` đa giác) $\rightarrow$ Chương 5 (`EXPLAIN ANALYZE` `ST_AsMVT` vs GeoJSON & MongoDB, `mvt_id` vs `promoteId`, `Rust Axum` vs `FastAPI`, `Typst` vs `Headless Chrome`, độ trễ SSE `< 100 ms`).

---

### TUẦN 8 (`04/01/2027` – `10/01/2027`): Hoàn thiện Chương 6, Chương 7, Phụ lục C & D của 03 Quyển Riêng, Kiểm thử Chéo & Luyện tập Phản biện

#### Đầu việc 8.1 (Cả nhóm — Mỗi thành viên hoàn thiện quyển riêng $\le 150$ trang): Viết Chương 6, Chương 7, Phụ lục Bắt buộc, Kiểm thử Chéo Liên Module & Trình GVHD Duyệt
* **Chương 6 (Triển khai hệ thống ứng dụng, Tối ưu thực thi & Vận hành thực tế):**
  * Trình bày kiến trúc tích hợp hệ thống Bản sao số chung của nhóm (luồng dữ liệu AI qua 7 bảng PostGIS) và mô hình triển khai thực tế 2 tầng: **(1) Trạm mặt đất hiện trường (`Field GCS Laptop Docker Compose`)** xử lý lô lớn không phụ thuộc Internet hiện trường, và **(2) Cổng WebGIS Trực tuyến trên VPS (`https://solargis.<ten-mien>.id.vn`)** tích hợp `Cloudflare DNS + Full (Strict) Origin CA SSL + NGINX Reverse Proxy + Cloudflare R2 PMTiles + CI/CD GitHub Actions -> ghcr.io`.
  * Đi sâu vào phần đóng góp triển khai runtime của từng cá nhân:
    * *TV1:* Đóng gói `spatial_grid_index`, suy luận `ONNX` cắt tỉa theo `AOI` và phân phối 4 gói `.pmtiles` (`77,82 MB`) qua `Cloudflare R2` HTTP Range Requests.
    * *TV2:* Đóng gói `Dockerfile.worker` (`linux/amd64`, non-root `worker`, `libdirp.so`), tối ưu `ONNX FP16/INT8`, đường ống 3 giai đoạn đa luồng + `psycopg_pool` + `Path Jail`.
    * *TV3:* Chi tiết cài đặt `solar_shared/backend/frontend` chống *Ghost State* & lách Issue #6213, cấu hình `NGINX Single-Origin` (nén WASM, `SSE proxy_buffering off`), quy trình `CI/CD` có cổng Unit Test & kịch bản kiểm thử nghiệm thu `UC01–UC07`.
* **Chương 7 & Phụ lục bắt buộc:**
  * *Kết luận:* Khớp trực tiếp từng `MT/RQ` bằng con số định lượng.
  * *Hạn chế trung thực học thuật & Hướng phát triển:* Ghi nhận minh bạch các giới hạn hiện tại và lộ trình nâng cấp lên quy mô thương mại đa trạm (nâng cấp hàng đợi `BLPOP` sang **Transactional Outbox + Redis Streams `XREADGROUP/XACK`** chống mất job khi worker OOM; chuyển `tile_cache` sang bộ đệm phân tán khi mở rộng nhiều node `solar_backend` sau `NGINX upstream`; bổ sung phân quyền **OIDC/RBAC**; kiểm định lặp đa hạt giống `multi-seed`; mở rộng **3D Ray-Casting DSM** và **Qdrant Vector DB** tra cứu tương đồng ảnh cắt lỗi nhiệt hỗ trợ duyệt `PENDING_QC`).
  * *Hồ sơ liêm chính & quá trình:* **Lời cam đoan** tách bạch tài sản chung nhóm vs đóng góp cá nhân; **`Phụ lục C` (Bảng khai báo mức độ sử dụng AI thang 0–4)** và **`Phụ lục D` (`Mẫu ĐATN-02` Nhật ký ĐATN hàng tuần)**.
* **Kiểm thử chéo liên module (`Cross-Module Peer Testing` — Minh chứng `CLO5`) & Kiểm duyệt Trùng lặp:** Ba thành viên thực hiện kiểm thử chéo sản phẩm/giao diện của nhau trên môi trường VPS `.id.vn` và Local Docker, ghi nhận biên bản phát hiện/khắc phục lỗi vào `Mẫu ĐATN-02`, đồng thời rà soát chéo 3 bản thảo đảm bảo **0% sao chép trùng lặp văn bản** trước khi nộp GVHD duyệt.

#### Đầu việc 8.2 (Cả nhóm): Luyện tập Bộ Câu hỏi & Câu trả lời Phản biện Cá nhân trước Hội đồng
* Tập dượt trả lời ngắn gọn, trọng tâm bằng **con số thực nghiệm & ràng buộc phần cứng/hạ tầng (`CPU, GPU, VRAM, RAM, Băng thông`)**:
  * *TV1:* Lý giải chọn `YOLO11s-OBB` dựa trên `VRAM/ảnh` và mật độ tấm pin; vì sao các mô hình cũ (`HBB`, `Faster R-CNN`, `RetinaNet`, `RT-DETR`, `YOLOv8s-OBB`) không phù hợp; cách `Row-Wise Covariance PCA + DBSCAN` khôi phục `+5.955` tấm vùng méo và độ phức tạp $O(M \log N)$, $O(I \cdot M)$ của `spatial_grid_index`; hiệu quả nén `ONNX` và cơ chế đọc byte-range `PMTiles` trực tiếp từ `Cloudflare R2`.
  * *TV2:* Giải thích `Pure Scratch` vs `Pretrained`, lý giải chọn `YOLO11s-OBB` theo `VRAM/GFLOPs` so với `Nano/Medium/YOLOv8s-OBB/Faster R-CNN/RetinaNet/RT-DETR` trên mật độ `400–634` tấm/ảnh; đủ 4 tham số `DJI Thermal SDK` ($\varepsilon = 0,85$, `<= 25m`, triệt tiêu `> 86%` sai số `T_refl`), chuẩn `CoA 1/2/3` & ngưỡng $5 \times 5\text{ px/cell}$ (giải trình `31M` `84,33%` vs `HardAGC_39M_TT12`); `DewarpData P=K`; `Bidirectional Strip Anchoring + Visual SIFT + Negative-Space Occupancy + Hartley DLT + Pruned Hungarian + Multi-View Deduplication`, **cơ chế 4 tầng kiểm chứng ánh xạ tọa độ (kể cả khi mắt thường không đọc được GPS)**, **thực nghiệm mở rộng `PFL (FedPer/FedBN) + QC-Driven AL` trên nền $\theta^{(0)}$ (Privacy-by-Design, tiết kiệm gán nhãn & truyền thông)** và đường ống `ONNX` đa luồng không cần phần cứng nhúng.
  * *TV3:* Trình bày 6 bước PTTKHT; chỉ rõ luồng dữ liệu AI qua 7 bảng PostGIS & Trigger `MAX(flight_date)` bắt đủ `INSERT/UPDATE/DELETE`; lý giải bằng con số vì sao chọn `PostGIS + JSONB + Redis` thay vì `MongoDB` và vì sao không dùng `Vector DB (Qdrant)` để định vị tấm pin giống hệt nhau; vì sao chọn kiến trúc **`Polyglot Hybrid`** (giao tiếp Đồng bộ `REST/MVT` cho bản đồ `< 10 ms` kết hợp Bất đồng bộ `Redis Queue/PubSub` cho AI Worker và lưu trữ lai `Local Volume + Cloudflare R2`) thay vì Monolith đơn tiến trình hay tách vụn Microservices; `ST_AsMVT` khóa nguyên `mvt_id`, `removeFeatureState`, lọc WASM lách Issue #6213, `Typst` trong `spawn_blocking` và quy trình `CI/CD GitHub Actions -> ghcr.io -> NGINX/VPS (.id.vn)`.

---

### TUẦN 9 (`11/01/2027` – `17/01/2027`): Thiết kế Bộ Slide Bảo vệ Chung (40–45 Slides), Diễn tập Demo 3 Lớp Dự phòng & Nộp Hồ sơ Chính thức (`17/01/2027`)

#### Đầu việc 9.1 (Từ 11/01 đến 14/01/2027): Thiết kế Bộ Slide Bảo vệ Chung tách bạch nghiêm ngặt "Đầu vào / Đầu ra" và "Thực thi"
* **Slide 1–6 (Phần Mở đầu — KIỂM DUYỆT ĐỎ):** Chỉ trình bày Bài toán thực tế trên 4 nhà máy Ninh Thuận, **Đầu vào** và **Đầu ra** (**TUYỆT ĐỐI 0% tên thuật toán, mô hình hay công nghệ** như `YOLO`, `PCA`, `Homography`, `Hungarian`, `PostGIS`, `Rust`, `WASM`, `Docker`, `Cloudflare` ở các slide mở đầu; dùng chế độ `Alt + P` trên giao diện để chụp ảnh minh họa sạch thuật ngữ).
* **Slide 7–14 (Phần Thiết kế PTTKHT):** Đủ 6 bước `B1 -> B5`: Actors, FDD, Use Case, Phân tích thực thể & ERD 7 bảng (kèm luồng dữ liệu AI đi qua 7 bảng), Activity, Sequence và Clean Architecture 4 tầng + Mô hình triển khai thực tế (`Field GCS` & `Cloud VPS .id.vn + R2`).
* **Slide 15–30 (Phần Thực thi / Triển khai):** Trình bày giải thuật Module 1, Module 2, Module 3, **Bảng khảo sát chọn mô hình theo `CPU/GPU/VRAM`** (lý giải vì sao loại mô hình cũ), **Bảng Độ phức tạp thuật toán $O(\cdot)$**, và **03 hướng tối ưu thực thi không cần phần cứng nhúng** (`ONNX`, đa luồng 3 giai đoạn, `WASM WebGL 60 FPS` + `PMTiles R2`).
* **Slide 31–42 (Phần Thực nghiệm, Demo Kép Có Mã QR & Đóng góp):**
  * Quy mô dữ liệu & thiết kế thực nghiệm (`Val / Strict Test`), kết quả 4 nhà máy, **bộ ảnh chồng lớp `Warped UAV over Ortho Z21` chứng minh trực quan ánh xạ tọa độ**, và **bảng đối chứng nhánh mở rộng `PFL (FedPer/FedBN) + QC-Driven AL`**.
  * **Chiến lược Demo 3 Lớp Dự phòng (`Zero-Failure Demo Backup Plan` trên Slide 39–40):**
    1. *Lớp 1 (Tương tác Hội đồng):* Đặt **Mã QR truy cập trực tiếp `https://solargis.<ten-mien>.id.vn`** ngay trên Slide để các thầy cô trong Hội đồng quét bằng điện thoại/laptop cá nhân, tự tay xoay bản đồ `145.979` tấm pin 60 FPS, chuyển đổi lịch sử đợt bay và tải biên bản PDF `Typst`.
    2. *Lớp 2 (Trình chiếu Chính tốc độ cao):* Chạy **Local Docker Compose trên Laptop trạm mặt đất** tại bục giảng (độ trễ mạng `0 ms`, miễn nhiễm hoàn toàn nếu Wi-Fi phòng bảo vệ nghẽn, demo trực tiếp upload lô ảnh & suy luận AI thật).
    3. *Lớp 3 (Dự phòng tuyệt đối):* Video quay sẵn màn hình `60 FPS` toàn trình End-to-End 4 nhà máy + bản in sẵn Biên bản PDF `Typst` chuẩn IEC TS 62446-3 phát tận tay Hội đồng.
  * **Bảng Phân định Đóng góp Định lượng của 3 Thành viên** (Slide 41), Kết luận, Hạn chế & Hướng phát triển (Slide 42).

#### Đầu việc 9.2 (Từ 15/01 đến 17/01/2027): Hoàn thiện Hồ sơ & Nộp 03 Quyển Báo cáo Riêng + Slide Chung + Mã nguồn Lưu chiểu đúng hạn `17/01/2027`
* Dọn sạch kho mã nguồn lưu chiểu (`Mẫu ĐATN-08`: không chứa `.env` thật, không lẫn thư mục nháp/cache sinh tự động, CI xanh 100%).
* Xuất **03 tệp PDF thuyết minh cá nhân** (kèm `Phụ lục C` & `Phụ lục D`), **01 bộ Slide bảo vệ chung**, đóng gói mã nguồn 3 Module + bộ trọng số (`.pt`, `.onnx`) + bộ file `.gpkg`/`.pmtiles` của 4 nhà máy và nộp đúng hạn ngày **`17/01/2027`** theo đúng quy tắc đặt tên tệp của QĐ `483/QĐ-ĐHXDHN`: `[Đợt]_[Khoa/Nhóm]_[Ngành]_[MãSV]_[HọTên]_[LoạiTàiLiệu]_[YYYYMMDD]_v1`.