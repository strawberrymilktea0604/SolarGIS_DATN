# ĐẶC TẢ TỔNG QUAN ĐỀ TÀI ĐỒ ÁN TỐT NGHIỆP (ĐATN) — BẢN HOÀN THIỆN V6.3 (ĐỒNG BỘ CHUẨN 7 CHƯƠNG, PHƯƠNG PHÁP LUẬN & TRIỂN KHAI HYBRID CLOUD `.id.vn` / R2)
## HỆ THỐNG BẢN SAO SỐ (DIGITAL TWIN) VÀ TRÍ TUỆ NHÂN TẠO ĐA LUỒNG TRONG GIÁM SÁT, ĐỊNH VỊ KHUYẾT TẬT NHÀ MÁY ĐIỆN MẶT TRỜI TỪ DỮ LIỆU UAV

- **Trường:** Trường Đại học Xây dựng Hà Nội (HUCE)
- **Khoa / Bộ môn:** Khoa Công nghệ Thông tin – Bộ môn Khoa học Máy tính
- **Học phần:** Đồ án tốt nghiệp Khoa học Máy tính (Mã học phần: `7724162` – `14` tín chỉ)
- **Quy mô nhóm:** `03` sinh viên (Phân bổ tải trọng cân bằng `33% – 33% – 34%`, mỗi sinh viên phụ trách độc lập `01` Module cốt lõi theo Điều 7 – Quyết định số `483/QĐ-ĐHXDHN` ngày `20/03/2026`)
- **Thời gian thực hiện kế hoạch:** `16/11/2026` – `17/01/2027` (`09` tuần làm việc tập trung đến hạn nộp báo cáo tổng kết)

---

## 1. TỔNG QUAN ĐỀ TÀI, CÁC NGUYÊN TẮC CỐT LÕI & BÀI TOÁN THỰC TẾ (ĐẦU VÀO – XỬ LÝ – ĐẦU RA)

### 1.1. Bối cảnh thực tế và 05 Nguyên tắc kỹ thuật cốt lõi đã chuẩn hóa của Đồ án
Các nhà máy điện mặt trời quy mô công nghiệp tại Ninh Thuận gồm **04 trang trại khảo sát thực tế** trong đợt [1. Khảo sát điện mặt trời Ninh Thuận - 4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9):
1. **[Nhà máy Thuận Nam 19](https://www.google.com/search?q=https://drive.google.com/drive/folders/1WPPAEHEcZEhZ1ULd4_TZQ1ATtIHrIgS3)** (Khu vực khảo sát có **36.544 tấm pin** chia thành `6` Block, `148` chuỗi String trong tệp [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk), chụp bằng UAV gắn cảm biến kép `DJI Zenmuse H20T`).
2. **[Nhà máy BIM 2](https://www.google.com/search?q=https://drive.google.com/drive/folders/1oXIHbyJ_v_xHeJkR81LJpibSoQRzs9Pa)** (Chụp bằng `DJI Mavic 2 Enterprise Advanced` & `Zenmuse P1`, bản đồ trực giao [SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/19k_ia4llf9KCkB4fFUKR3GyV2AQadmxu/view?usp=drivesdk) trong [1. Nhà máy BIM 2 - 10.4](https://www.google.com/search?q=https://drive.google.com/drive/folders/1WTOCRZBoMsuxe5vDS0Rzmpc8R9JJM73b)).
3. **[Nhà máy Thuận Nam Đức Long](https://www.google.com/search?q=https://drive.google.com/drive/folders/1xclyH3rnpCbCuroNabF8wbUbHAm_L3o6)** (Chụp bằng `DJI Zenmuse H20T`, bản đồ trực giao [SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/1WrAFbh_WOvAMbpFP5e0eNgodggf2d1ZR/view?usp=drivesdk) trong [3. Nhà máy Thuận Nam Đức Long - 11.4](https://www.google.com/search?q=https://drive.google.com/drive/folders/1XW-7dqv9eY4zyisO54M3ynrzFFfTy3r3)).
4. **[Điện mặt trời Thiên Tân 1.2](https://www.google.com/search?q=https://drive.google.com/drive/folders/1DJdRk5LAD30srVknErJ57DWZuP5ebFPE)** (Chụp bằng `DJI Zenmuse H20T`, bản đồ trực giao [SonarPanelOrthoGeoTIFF.tif](https://drive.google.com/file/d/1fpnqBPQdIcpw2t9ZezBEkOzJlTu3e1hn/view?usp=drivesdk) và [Thien Tan 12.tif](https://drive.google.com/file/d/1BjYr4Y6dzG9JuYvb8vnt1Ep4IqQVR5gF/view?usp=drivesdk) trong [4. Điện mặt trời Thiên Tân 1.2](https://www.google.com/search?q=https://drive.google.com/drive/folders/1DZBOKkgHn8xfMliNeHWyKJgSSHCuktCW)).

**06 Nguyên tắc Kỹ thuật & Phương pháp luận Cốt lõi (Đã hiệu chỉnh toàn diện theo QĐ `483/QĐ-ĐHXDHN`, 4 tài liệu mẫu Bộ môn KHMT, tài liệu gốc của DJI, OpenCV, GDAL, PostGIS, MapLibre & chuẩn quốc tế IEC TS 62446-3:2017):**
1. **Huấn luyện mới hoàn toàn trên bộ dữ liệu tiền sơ khai & Kỷ luật Phương pháp luận Thực nghiệm Có Kiểm soát (`Design Science Research + Controlled Quantitative Experiments`):**
   - Toàn bộ các file trọng số `.pt` (`best.pt`, `fault_obb_4class.pt`) và các file `.csv` cũ vốn chỉ phục vụ viết bài báo công bố dữ liệu (Data Descriptor) được loại bỏ hoàn toàn; tuyệt đối không so sánh với `best.pt` cũ. Bộ `Fine-Tuning -> Solar_Model_Test` thuộc tập dữ liệu khác cũng được tách khỏi đồ án.
   - Áp dụng nghiêm quy trình **Khảo sát 2 tầng** cho mọi quyết định kỹ thuật: (i) *Tầng 1 (Chương 2):* Tổng hợp số liệu công bố từ bài báo/benchmark quốc tế (COCO, DOTA, IEC, TechEmpower) kèm chú thích biên giới học thuật; (ii) *Tầng 2 (Chương 4–5):* Khảo sát thực nghiệm định lượng có kiểm soát trên dữ liệu 4 nhà máy, thay đổi từng nhân tố độc lập (`ablation`), cố định `seed=42` để đảm bảo khả năng tái lập, và chốt quy tắc chọn mô hình/siêu tham số **100% trên tập `Valid`** trước khi mở khóa tập `Test` độc lập (`Strict Untouched Test`).
   - Để đáp ứng chặt chẽ yêu cầu của Hội đồng về **"Tự huấn luyện mô hình từ đầu (không gọi API ngoài) và có khảo sát trước khi chọn model"**, nhóm khảo sát rộng 4 họ kiến trúc (`HBB`, `Faster R-CNN / RetinaNet`, `RT-DETR`, `YOLO-OBB` gồm `YOLOv8` và `YOLO11`) cùng **02 chế độ khởi tạo trên tập dữ liệu tự xây dựng**:
     - *Chế độ 1 (Khởi tạo ngẫu nhiên 100% – `weights=None` / Pure Scratch):* Huấn luyện `300 epochs` với `Cosine Annealing LR` + `Linear Warm-up` và `Mosaic/OBB Copy-Paste`.
     - *Chế độ 2 (Khởi tạo từ Backbone gốc công khai – `Pre-trained Backbone Initialization` của Ultralytics, không dùng trọng số `.pt` cũ của dự án):* Giúp hội tụ nhanh và tránh overfitting ở các lớp lỗi hiếm (`Bypass`, `ModuleOpenCircuit`).
2. **Khai thác trọn bộ các tệp `.gpkg` đã vẽ bằng QGIS của cả 4 Trang trại bằng Hệ trục Nội tại PCA Khóa Hướng theo Tương quan Từng Hàng & Xuất Bản đồ `gdal2tiles --xyz --exclude -z 15-21`:**
   - Cả 4 trang trại (`Thuận Nam 19`, `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`) đều đã được kẻ lưới tấm pin chuẩn trên QGIS và xuất ra các tệp `.gpkg`, nhưng những vùng tấm pin bị méo nặng do đường ghép ảnh Ortho (seamline) đã bị bỏ trống.
   - Thuật toán `Grid Gap Interpolation` của Module 1 chiếu tọa độ tâm tấm pin lên **Hệ trục tọa độ nội tại của từng String (dùng PCA tìm vector chỉ phương $\vec{u}$ dọc dãy pin và vector pháp tuyến $\vec{v}$ vuông góc dãy pin)**. Để loại bỏ hoàn toàn độ bất định dấu $\pm 180^\circ$ của PCA và miễn nhiễm 100% với trường hợp String bị khuyết mất cột đầu/cuối hoặc đánh số zíc-zắc giữa các hàng `Row_ID` $\in \{1, 2, 3, 4\}$, thuật toán **tính hiệp phương sai dọc theo từng hàng `Row_ID` riêng biệt**:
     $$\text{Cov}_r(u, \text{ID\_Pin}) = \sum_{i \in \text{Row } r} (u_i - \bar{u}_r)(\text{ID\_Pin}_i - \overline{\text{ID\_Pin}}_r) > 0$$
     Nếu tổng hiệp phương sai âm thì đảo dấu $\vec{u} \leftarrow -\vec{u}$ (đồng thời tự động phát hiện nếu có hàng đánh số ngược chiều zíc-zắc) và cố định $\vec{v} = (-u_y, u_x)$ theo quy tắc bàn tay phải trước khi nội suy theo bước lưới thích nghi của từng nhà máy (`TN19` lắp ngang *Landscape*: $\Delta u \approx 1,904\text{ m}, \Delta v \approx 0,960\text{ m}$; `TNDL`, `TT12`, `BIM2` lắp đứng *Portrait*: $\Delta u \approx 1,03\text{–}1,05\text{ m}, \Delta v \approx 1,98\text{–}2,05\text{ m}$).
   - Khi xuất cây thư mục Raster Tiles từ ảnh Ortho `.tif` hàng GB bằng [gdal2tiles.py](https://opengxt.mangosystem.com/gdal/programs/gdal2tiles.html), bắt buộc truyền cờ **`--xyz --exclude -z 15-21 --tiledriver=WEBP --webp-quality=85`** (cờ `--exclude` bỏ qua toàn bộ các ô rỗng ở viền đen/trong suốt quanh nhà máy, và dừng ở mức zoom `21` tương ứng độ phân giải gốc $1\text{ cm/px}$ 1:1, tránh sinh hàng trăm nghìn file rỗng ở mức zoom 22).
3. **Chuẩn hóa Quốc tế IEC TS 62446-3:2017 (`CoA 1 = Normal`, `CoA 2/3 = Abnormality`, `emissivity = 0.85`, Ngưỡng $5 \times 5\text{ px/cell}$) & Giải mã Đủ 4 Trường Vật lý trong `DJI Thermal SDK (dirp)` (`sdk_distance <= 25.0m`):**
   - Định nghĩa rõ 4 lớp lỗi nhiệt (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`) là **nhãn hình thái nhiệt quan sát thị giác cấp tấm pin (Module-level visual thermal-pattern labels)** tham chiếu theo tiêu chuẩn [IEC TS 62446-3:2017](https://www.abovesurveying.com/blog/understanding-iec-62446-32017-outdoor-infrared-thermography) và [IEA PVPS Task 13](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) (yêu cầu bức xạ mặt phẳng giàn pin $G_{\text{POA}} \ge 600\text{ W/m}^2$).
   - **Giải trình vật lý quang học về độ phân giải $5 \times 5\text{ pixels/cell}$ theo Phụ lục A.1 của [IEC TS 62446-3:2017](https://datatec.es/wp-content/uploads/2019/09/Normativa-IEC-TS-62446-3.pdf) và [QopterVision Guide](https://qoptervision.at/en/ratgeber/thermography-report-iec-ts-62446-3-contents):** Kiểm định chi tiết cấp tế bào quang điện (cell-level, kích thước cell chuẩn $15,6 \times 15,6\text{ cm}$) yêu cầu tối thiểu $5 \times 5\text{ pixels/cell}$ (tức $\text{GSD}_{\text{thermal}} \le 3,12\text{ cm/px}$). Với cảm biến nhiệt Zenmuse H20T ($640 \times 512$, tiêu cự $f = 13,5\text{ mm}$, kích thước điểm ảnh $p = 12\ \mu\text{m}$):
     - Ở độ cao **`31m`**: $\text{GSD}_{\text{thermal}} = \frac{31 \times 12\ \mu\text{m}}{13,5\text{ mm}} \approx 2,75\text{ cm/px}$ ($\approx 5,7 \times 5,7\text{ px/cell}$ — **Đạt chuẩn kiểm định cấp cell**).
     - Ở độ cao **`35m`**: $\text{GSD}_{\text{thermal}} \approx 3,11\text{ cm/px}$ ($\approx 5,0 \times 5,0\text{ px/cell}$ — **Xấp xỉ biên chuẩn cấp cell**).
     - Ở độ cao **`42m`**: $\text{GSD}_{\text{thermal}} \approx 3,73\text{ cm/px}$ ($\approx 4,2 \times 4,2\text{ px/cell}$ — Đạt chuẩn kiểm định cấp tấm pin/chuỗi nhưng chịu **hiệu ứng trung bình hóa diện tích điểm ảnh – *Spot-Size Effect*** làm suy giảm nhẹ $\Delta T_{\text{measured}}$ của lỗi `SingleHotSpot`, qua đó chứng minh cơ sở khoa học vì sao đồ án khuyến nghị bay ở dải `31m–35m`).
   - **Định nghĩa chuẩn 3 Lớp Bất thường (`Classes of Abnormality - CoA`) theo [IEC 62446 Standards](https://solarthermography.com/blog/iec-62446-standards/):**
     - **`CoA 1` (Không có bất thường nhiệt – *No thermal abnormality / OK*):** Trạng thái mặc định của tấm pin khỏe mạnh (`solar_modules.current_coa_class DEFAULT 1`) — Không cần hành động bảo trì.
     - **`CoA 2` (Có bất thường nhiệt – *Thermal abnormality*):** Có điểm nóng hoặc chênh lệch nhiệt độ cần theo dõi và lên kế hoạch bảo trì trong thời gian hợp lý.
     - **`CoA 3` (Bất thường nhiệt ảnh hưởng an toàn – *Safety-relevant abnormality*):** Điểm nóng nghiêm trọng, quá nhiệt diode bypass hoặc hở mạch toàn module — Cần can thiệp/ngắt vận hành sớm.
      - Bảng `module_inspection_logs` chỉ ghi nhận các phát hiện lỗi thuộc **`iec_coa_class IN (2, 3)`** đi kèm thang độ ưu tiên O&M nội bộ **`om_priority IN ('LOW', 'MEDIUM', 'HIGH')`**, đồng thời lưu song song $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times \left(\frac{1000}{G_{\text{POA}}}\right)^x$ ($x = 1,5$ cho điểm nóng cục bộ `SingleHotSpot` theo Điều 7.4 IEC TS 62446-3; $x = 1,0$ cho bất thường diện rộng `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`).
   - **Đặt đầy đủ 4 tham số trong `dirp_measurement_params_t` và đóng gói `libv_list.ini`:** Gọi `dirp_get_measurement_params` (theo [dirp_api.h](https://github.com/Mendru/DJI_thermal_SDK/blob/main/tsdk-core/api/dirp_api.h)) trước, sau đó cập nhật đủ 4 trường vật lý bắt buộc của `dirp_set_measurement_params`:
     1. `emissivity = 0.85` (hệ số phát xạ chuẩn của mặt kính cường lực phía trước ở góc chụp nadir theo [IEA PVPS Task 13](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) và [HIKMICRO PV Guide](https://www.hikmicrotech.com/it/explore/industrial-blog/Inspection_of_Photovoltaic_Panels_with_Thermal_Imaging_Camera/), thay vì `0.95` của tấm đáy polymer backsheet).
     2. `distance = min(recorded_agl_m, 25.0)` (kẹp trần ở `25.0m` theo giới hạn cứng `[1.0m – 25.0m]` của `tsdk-core/api/dirp_api.h`).
     3. `humidity = relative_humidity_pct` (mặc định `70.0%`).
     4. `reflection = reflected_temp_c` (giữ giá trị cấu hình hiện trường đọc từ `dirp_get_measurement_params` hoặc lấy từ bảng `flight_campaigns`). Khi thiếu phép đo tấm phản xạ nhôm nhăn ASTM E1862 tại hiện trường, sai số dịch chuyển hệ thống nhỏ lên $T_{\max}$ tuyệt đối bị **triệt tiêu bậc nhất** khi tính hiệu số vi sai $\Delta T_{\text{measured}} = T_{\max} - T_{\text{median\_string}}$ trên cùng mặt phẳng kính đồng nhất.
4. **Khử méo ống kính (`DewarpData` + `cv2.undistortPoints(..., P=K)`), Nội suy Song phương Hai đầu Dải bay (`Bidirectional Strip Anchoring` với `4-DoF/6-DoF` liên khung) & Hợp nhất Đa Góc nhìn (`Multi-View Deduplication`):**
   - **Khử méo ống kính và truyền `P=K` trong [cv2.undistortPoints](https://docs.pupil-labs.com/alpha-lab/undistort/):** Kiểm tra cờ `DewarpFlag` trong XMP; nếu `DewarpFlag == 0`, đọc `drone-dji:DewarpData`, chuyển đổi gốc tâm quang học sang góc trên bên trái của OpenCV (`cx_opencv = W / 2.0 + cx_dewarp`, `cy_opencv = H / 2.0 + cy_dewarp`), và **bắt buộc truyền `P=K`** (`cv2.undistortPoints(pts, K, distCoeffs, P=K)`) trước khi chia cho $(W, H)$ để chuẩn hóa về $[0, 1]$.
   - **Chống trượt cột/hàng tuần hoàn (`Periodic Column/Row Aliasing`) và chống trôi dạt tỷ lệ (`Perspective Scale Drift`) ở độ cao 31m bằng Quy trình 3 Bước + Khóa lưới Không gian Âm (`Negative-Space Occupancy`) & Cổng QC Không cần Nhãn:** Thay vì nhân chuỗi ma trận phối cảnh 8 bậc tự do qua 15–25 ảnh liên tiếp (dễ gây suy biến tỷ lệ phối cảnh ở giữa dãy) hay khớp điểm dương gần nhất thuần túy (dễ trượt nguyên $\pm 1$ hàng trên nhà máy bước hẹp như `TN19` `dv = 0,96m`), hệ thống thực hiện:
     1. Dùng hàm `get_block_string_boundary_landmarks` (do TV1 cung cấp) để **neo cứng cả 2 đầu dải bay** ($t_{\text{start}}$ và $t_{\text{end}}$ nơi nhìn thấy biên lối đi nội bộ / góc giàn ở hai phía) cùng các khe hành lang giữa dải (`AISLE_GAP_EDGE`).
     2. Giữa 2 khung hình liên tiếp $t-1$ và $t$ trên mặt phẳng giàn pin cố định, ước lượng phép biến đổi cứng **`Visual SIFT 4-DoF Similarity` (hoặc `6-DoF Affine`)** trực tiếp trên ảnh `_W.JPG` (`SIFT + Lowe Ratio 0,78 + T0 Spatial Gating`, khóa cửa sổ chặt `< 0,48 × px_step` khi có RTK Fix và cửa sổ rộng `≥ 20 inliers` khi non-RTK, dự phòng OBB khi thiếu ảnh gốc), kết hợp nội suy song phương hai đầu dải bay và kẹp tâm RTK (chặt `±10 cm` khi `UNIDIRECTIONAL_RTK_CLAMPED` và hàng rào an toàn `±45 cm` khi `BIDIRECTIONAL`); tự động chuyển `UNIDIRECTIONAL_RTK_CLAMPED` + cờ `PENDING_QC` khi đứt dải RTH.
     3. **Hậu xử lý sạch OBB AI 2A (`Area [0,58×–1,55×] + Orientation Consensus ±15° + Center-Distance NMS`)** kết hợp **Khóa lưới Không gian Âm (`Negative-Space / Aisle-Gap Occupancy Search`)** ngay đầu Bước 3: tự động phân định trục vuông góc hướng bay (**Cross-Track**, nơi có lối đi trống phân tách các bàn pin) và trục dọc hướng bay (**Along-Track**, cột lặp tuần hoàn) từ vector hành trình bay, phạt đồng thời `Aisle-Intrusion Rate` (tấm chiếu rơi vào lối đi trống) và `GPKG Hole Rate` (hàng `.gpkg` trong lõi FOV bị bỏ trống) để diệt triệt để lỗi trượt hàng ngang mà không ghi đè chỉ số cột tuần hoàn của Bước 1–2; sau đó mới giải `8-DoF DLT Homography (Hartley)` cục bộ + làm mịn `Mass-Spring` (dịch gốc tọa độ cục bộ trước Conjugate Gradient).
     4. **03 Cổng Kiểm định Không cần Nhãn (`Label-Free Production QC Gates`) khi tấm pin chưa có mã đối chiếu:** (i) `Aisle-Intrusion Rate > 8%` $\rightarrow$ tự động ép `PENDING_QC`; (ii) `GPKG Interior Hole Rate`; và (iii) `Cross-Frame Module-ID Consensus` (cùng 1 tấm pin vật lý trên 2 khung chồng lấp 70–80% phải chiếu về cùng 1 `module_id`, xung đột tự động đẩy `PENDING_QC`). Kiểm định học thuật độc lập chống "ảo giác nearest-neighbor" kết hợp thêm đối sánh đặc trưng thị giác `UAV ↔ Orthomosaic` hoặc Bộ Hạt giống Vàng (`Golden Audit Set` 30–50 tấm có dấu hiệu nhận diện duy nhất).
   - **Hợp nhất quan sát trùng lặp đa góc nhìn (`Multi-View Observation Aggregation`) & Trigger đồng bộ an toàn thời gian (`MAX(flight_date)`):** Sau bước ghép cặp Hungarian, gom nhóm theo `UNIQUE(campaign_id, module_id, fault_class)`, chọn bức ảnh gần tâm quang học nhất (`MIN(dist_to_image_center_px)`) và giữ `MAX(temp_delta_measured_c)` ghi vào `module_inspection_logs`. Trigger PL/pgSQL trên PostGIS **chỉ cập nhật `solar_modules` khi đợt bay đó có `flight_date = MAX(flight_date)` của nhà máy** (chống lỗi ghi đè khi re-upload đợt bay cũ) và tự động chọn `fault_class` có mức độ nghiêm trọng cao nhất nếu 1 tấm pin mắc đồng thời nhiều lỗi.
5. **Viết mới hoàn toàn Module 3 theo kiến trúc 100% Full-Stack RUST (`Axum` Backend + `Leptos CSR/WASM` Frontend + `wasm-bindgen` kết nối `MapLibre GL JS` 60 FPS + `Typst PDF` trong `spawn_blocking`):**
   - Toàn bộ Module 3 được tổ chức thành một **Rust Workspace 3 Crates thống nhất** (`solar_shared`, `solar_backend`, `solar_frontend`), đảm bảo **an toàn kiểu dữ liệu xuyên suốt từ CSDL đến trình duyệt (`End-to-End Compile-Time Type Safety`)** mà không phải khai báo lặp lại bất kỳ struct/enum nào:
     - **Backend (`solar_backend` — `Axum + Tokio + SQLx`):** Sử dụng câu lệnh SQL [ST_AsMVT](https://postgis.net/docs/ST_AsMVT.html) truyền `'mvt_id'` làm tham số thứ 5 (`feature_id_name`) kèm `SELECT m.mvt_id, m.mvt_id AS mvt_id_prop, m.module_id, ...`, vùng đệm cắt ô [ST_TileEnvelope](https://postgis.net/docs/ST_TileEnvelope.html) `margin => (64.0 / 4096.0)`, và kết xuất PDF bằng `Typst` trên `tokio::task::spawn_blocking`.
     - **Frontend (`solar_frontend` — `Leptos CSR/WASM + Trunk` + Cầu nối mỏng `#[wasm_bindgen]` sang `MapLibre GL JS`):** Biên dịch trực tiếp sang mã nhị phân WebAssembly (`wasm32-unknown-unknown`) sử dụng cơ chế **Fine-Grained Reactive Signals** (không tốn chi phí diffing Virtual DOM khi nhận luồng SSE hàng trăm tấm pin cập nhật cùng lúc). Thay vì bọc dàn trải toàn bộ API DOM của MapLibre, hệ thống thiết kế một **Thin JS-Bridge (`maplibre_bridge.js`) gồm đúng 4 hàm FFI bậc cao** qua `#[wasm_bindgen]` và quản lý an toàn vòng đời callback bằng `StoredValue` + `on_cleanup` của Leptos (tránh rò rỉ bộ nhớ `Closure`).
     - **Cơ chế xóa "Bóng ma trạng thái" (`removeFeatureState`) và lọc mảng ID trên bộ nhớ tuyến tính WASM (`["in", ["id"], ...]`):** Khi người dùng chuyển sang xem một đợt bay cũ trong lịch sử (`is_latest == false`), `solar_frontend` giải tuần tự gói JSON lỗi siêu nhẹ (`~20 KB`) thẳng vào `CampaignFaultStatesResponse` của `solar_shared` rồi gọi qua cầu nối `wasm-bindgen` để thực thi nguyên tử [map.removeFeatureState](https://maplibre.org/maplibre-gl-js/docs/API/classes/Map/) `({ source: 'solar_modules', sourceLayer: 'solar_modules_layer' })`, áp `setFeatureState` theo khóa nguyên `mvt_id` và đổi biểu thức tô màu sang `["coalesce", ["feature-state", "coa_class"], 1]` (tuyệt đối không đọc lại `["get", "current_coa_class"]` của đợt bay mới nhất). Khi lọc theo loại lỗi / CoA, do [MapLibre Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213) không hỗ trợ `["feature-state", ...]` trong `setFilter`, crate `solar_frontend` lọc trực tiếp danh sách `Vec<i64>` trên bộ nhớ tuyến tính WASM với tốc độ native và đẩy sang `map.setFilter('solar-modules-fill', ['in', ['id'], ['literal', faultMvtIds]])`.
6. **Tối ưu Thực thi Không Lệ thuộc Phần cứng Nhúng (Zero Extra Hardware), Mô hình Triển khai Lai 2 Tầng (`Field GCS` + `Cloud VPS .id.vn / R2 / CI-CD`) & Quy chuẩn 03 Quyển Báo cáo 7 Chương Riêng + 01 Bộ Slide Chung:**
   - Thay vì phụ thuộc thiết bị nhúng đắt tiền trên lưng drone (vốn không phù hợp với thuật toán cần ngữ cảnh toàn dải bay `Bidirectional Strip Anchoring` & `Multi-View Deduplication`), đồ án triển khai **03 hướng tối ưu hóa thực thi phần mềm thực tế**: (1) Nén & tăng tốc suy luận `ONNX Runtime` (Module 1 xuất đủ `FP32 / GPU FP16 / CPU INT8 QDQ`; Module 2 xuất `CPU FP32 / INT8` cho trạm mặt đất, chưa xuất `FP16`); (2) Đường ống bất đồng bộ **Producer–Consumer 3 giai đoạn** (`ThreadPool libdirp` $\rightarrow$ `GPU/CPU Batch AI 2A+2B` $\rightarrow$ `Homography + Hungarian + Bulk UPSERT / psycopg_pool`); và (3) Tối ưu phía máy khách **Client-Side Edge (`Rust WASM + WebGL 60 FPS`)**.
   - **Kiến trúc triển khai thực tế 2 tầng (`Hybrid Deployment`):** Hệ thống vừa đóng gói trọn vẹn trong `docker-compose.yml` chạy độc lập 1 lệnh tại **Trạm mặt đất hiện trường (`Field GCS Laptop`)** khi không có Internet công trường, vừa triển khai trực tuyến trên **VPS Ubuntu `x86_64`** qua tên miền **`.id.vn`** kết nối **Cloudflare DNS + SSL/TLS `Full (Strict)` (Origin CA Certificate trên cổng `NGINX Single-Origin Reverse Proxy`)**, tách riêng 04 gói bản đồ trực giao `.pmtiles` (`77,82 MB`) lên dịch vụ lưu trữ đối tượng **Cloudflare R2 (`Free 10GB`, HTTP `206 Range Requests`, `0đ` phí băng thông)** và tự động hóa kiểm thử/phát hành qua **GitHub Actions CI/CD $\rightarrow$ GitHub Container Registry (`ghcr.io`)**.
   - **Hình thức báo cáo:** Làm chung 01 hệ thống tích hợp nhưng **mỗi thành viên viết độc lập 01 quyển thuyết minh 7 chương** ($\le 150$ trang A4, có `Hình 1.1` khoanh khung nét đứt phạm vi cá nhân, `Bảng Kế thừa – Thích nghi – Đóng góp mới`, `Phụ lục C` Khai báo mức độ sử dụng AI thang 0–4 và `Phụ lục D` `Mẫu ĐATN-02`), kết hợp **01 bộ Slide bảo vệ chung** (Slide 1–6 phần Mở đầu chỉ nêu Bài toán, Đầu vào và Đầu ra — tuyệt đối `0%` tên thuật toán/mô hình).

---

### 1.2. Xác định rõ: ĐẦU VÀO $\rightarrow$ XỬ LÝ $\rightarrow$ ĐẦU RA
*(Lưu ý bắt buộc khi làm Slide bảo vệ: Slide phần Mở đầu chỉ trình bày **Đầu vào** và **Đầu ra** nghiệp vụ dưới đây, tuyệt đối **không** nêu tên thuật toán/mô hình. Các thuật toán chỉ được trình bày ở Slide phần Thực thi/Triển khai).*

#### A. ĐẦU VÀO (Inputs)
1. **Bản đồ trực giao tổng thể (Main Orthomosaic `.tif`) & Bộ tệp lưới chuẩn QGIS (`.gpkg`) của 4 Trang trại:**
   - Ảnh trực giao bay cao độ `85m–125m` (GSD $\approx 0,92–3,04\text{ cm/pixel}$, hệ quy chiếu `EPSG:32649`) tại [SolarGISExport](https://drive.google.com/drive/folders/1AZRTJ8_ywbQ5bM90SK7C_bmgeReL6B9n) và [SolarPanel\_ExportOrtho](https://www.google.com/search?q=https://drive.google.com/drive/folders/1r9IpvEDOiUttqkTFHFfX1D4kgsqZk2y0).
   - Bộ tệp `.gpkg` đã vẽ bằng QGIS của cả 4 nhà máy (tiêu biểu là [thuannam19_master.gpkg](https://drive.google.com/file/d/1ytHofNRDcg9pFgoFGIhPRunAOChdTycN/view?usp=drivesdk) gồm `36.544` tấm pin cùng các file `.gpkg` của `BIM 2`, `Thuận Nam Đức Long`, `Thiên Tân 1.2`), trong đó các tấm pin thẳng đã được đánh thứ tự `module_id` còn các vùng pin bị méo do ghép ảnh đang để trống.
2. **Cặp ảnh lẻ RGB (`_W.JPG`) và Ảnh nhiệt bức xạ 16-bit (`_T.JPG`) đồng bộ từ các đợt bay tầm thấp (`31m`, `35m`, `42m`):**
   - Cặp ảnh chụp đồng thời từ UAV trong [1. Khảo sát điện mặt trời Ninh Thuận - 4/2026](https://www.google.com/search?q=https://drive.google.com/drive/folders/1pNG8IsaklZ65U-JpmXnPZmDTCVDmwlu9), kèm dữ liệu nhãn gốc tại [SolarGIS\_Dataset\_1](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_1), [Roboflow solar-segment-obb](https://universe.roboflow.com/qu-nguyn-nh-s-workspace/solar-segment-obb), [SolarGIS\_Dataset\_2](https://www.google.com/search?q=https://github.com/strawberrymilktea0604/SolarGIS_Dataset_2) và [Dataset SolarGIS - Thermal](https://drive.google.com/drive/folders/13FbPVPVISPv3EP0hrTF-lqKFfJ2dJ8zl) cùng thông số môi trường ($G_{\text{POA}} \ge 600\text{ W/m}^2$, tốc độ gió, độ ẩm tương đối, nhiệt độ phản xạ nền trời).

#### B. ĐẦU RA (Outputs)
1. **Bản đồ số Digital Twin hoàn chỉnh 100% vị trí tấm pin (Bao gồm cả vùng pin bị méo):**
   - Phát hiện đầy đủ các tấm pin trên bản đồ Ortho chính (lấp đầy cả các vùng tấm pin bị méo đường ghép mảnh mà bản vẽ QGIS bỏ trống), chuẩn hóa lưới và gán mã định danh duy nhất `module_id` theo đúng thứ tự `Plant -> Block -> String -> Row -> ID_Pin`.
2. **Báo cáo chẩn đoán khuyết tật nhiệt gắn chính xác vào từng mã `module_id` (Đã khử trùng lặp đa góc nhìn):**
   - Trả lời tự động và chính xác 3 câu hỏi nghiệp vụ cho mỗi chiến dịch bay:
     1. **Nhận diện các lỗi gì?** (`SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit` kèm nhiệt độ giải mã qua SDK $T_{\max}, \Delta T_{\text{measured}}, \Delta T_{\text{norm}}$, phân hạng bất thường `CoA 2 / CoA 3` theo IEC TS 62446-3 và độ ưu tiên O&M `LOW / MEDIUM / HIGH`).
     2. **Rơi vào tấm pin nào trên ảnh chụp và trên bản đồ số?** (Tọa độ tâm $(X, Y)$ trên hệ `EPSG:32649`, mục tiêu thực tế chuẩn ĐATN: `Median 2D < 12–15 cm`, `P95 < 45–50 cm` dưới nửa bước tấm `52,4 cm`, `Mean IoU ≥ 0,70–0,75`, `Aisle-Intrusion < 3–5%` trên vùng `.gpkg` chuẩn).
     3. **Mã `module_id` của tấm pin đó là gì?** (Thuộc trang trại nào, `Block` nào, `String` nào, `Row` nào, thứ tự tấm `ID_Pin` số mấy, kèm cặp ảnh cắt RGB – Nhiệt gần tâm quang học nadir nhất; triệt tiêu `100%` xung đột gán trùng trên `49.945` tấm, đạt **`81,48%` (`22/27` nhóm `AUTO_VERIFIED` trên `N = 40` mẫu)** ở kiểm định chéo đơn khung khắc nghiệt `UAV ↔ Orthomosaic` khác mùa/non-RTK — tăng `+16,62%` so với Greedy — và trong thực nghiệm toàn trình 4 nhà máy Tuần 6 (`stride = 1`) chủ động đẩy **`PENDING_QC = 31/135` bản ghi lỗi (`22,96%`, tính trên tổng bản ghi lỗi, không phải toàn bộ tấm pin)** sang hàng đợi có kỹ sư duyệt theo tinh thần `Human-in-the-Loop` của `CLO2`).
3. **Phần mềm Web Quản trị Bản sao số Đa Trang trại (Rust Digital Twin Portal):**
   - Giao diện WebGIS 60 FPS quản lý tập trung cả 4 trang trại và nhiều lần bay khảo sát, lọc lỗi theo cấp độ CoA 1/2/3, kiểm duyệt QC các ca vùng biên và xuất biên bản bảo trì PDF chuẩn in ấn bằng `Typst`.

---

## 2. KIẾN TRÚC PHÂN CHIA 03 MODULE CÂN BẰNG TẢI TRỌNG (`33% – 33% – 34%`)

| Thành viên & Tỷ trọng | Tên Module Độc lập (Chấm điểm cá nhân) | Các hạng mục kỹ thuật phụ trách (Sau khi đã san tải đường găng) | Đầu ra bàn giao (Deliverables) |
| :--- | :--- | :--- | :--- |
| **Thành viên 1 (TV1)**<br>**Tải trọng: ~33%**<br>*(Phụ trách Module 1)* | **Module 1: Pipeline AI 1 Nhận diện Bản đồ Ortho chính (Bắt vùng pin méo), Quản trị Chỉ mục Lưới Không gian Đa Trang trại & Xuất Bản đồ XYZ WebP / PMTiles** | 1. **Khai thác bộ `.gpkg` 4 trang trại & Nội suy vùng pin méo bằng Hệ trục Nội tại PCA Khóa Hướng theo Từng Hàng (`Row-Wise Covariance`):** Quét toàn bộ các file `.gpkg` đã vẽ bằng QGIS của 4 nhà máy, chiếu lên trục nội tại $(\vec{u}, \vec{v})$ (khóa dấu bằng hiệp phương sai từng hàng $\sum_{i \in \text{Row}} (u_i - \bar{u})(\text{ID\_Pin}_i - \overline{\text{ID\_Pin}}) > 0$) để phát hiện lỗ khuyết ở vùng méo đường ghép ảnh và nội suy đa giác bù (`Grid Gap Interpolation`).<br>2. **Huấn luyện mô hình AI 1 (Ortho-OBB Detector):** Cắt ảnh Ortho $1024 \times 1024$, tạo Augmentation biến dạng đường ghép mảnh (`SeamlineShift` + `ElasticTransform`) và huấn luyện mới hoàn toàn mô hình AI 1.<br>3. **Thư viện Chỉ mục Không gian, Điểm neo Biên Hai Đầu Dải bay & Nắn lưới dùng chung (`spatial_grid_index`):** Xây dựng cây **R-Tree / KD-Tree**, hàm trích xuất tọa độ biên lối đi / góc giàn ở hai đầu dải bay (`get_block_string_boundary_landmarks` hỗ trợ TV2 neo 2 đầu dải ảnh 31m), thuật toán **Nắn lưới Tô-pô (`Topological Snapping`)**, thuật toán **Mạng lò xo đàn hồi (`Elastic Mass-Spring`)** và phụ giúp đóng gói Docker cho `libdirp.so` ở Tuần 3.<br>4. **Kịch bản Chuyển đổi Raster Tiles (`gdal2tiles.py --xyz --exclude -z 15-21 --tiledriver=WEBP` + đóng gói `PMTiles/MBTiles`):** Xuất trước nhà máy Thuận Nam 19 ngay ngày thứ 3 của Tuần 1 để TV3 dựng Web sớm, 3 nhà máy còn lại xuất chạy nền trong Tuần 2. | - Trọng số AI 1 (`.pt`, `.onnx`) + Bảng khảo sát chọn mô hình theo VRAM.<br>- Thư viện Python `spatial_grid_index` (KD-Tree, R-Tree, Boundary Landmarks, Topological Snapping, Mass-Spring) + Bộ file `.gpkg` hoàn chỉnh 100% vùng méo.<br>- Gói `PMTiles/MBTiles` & XYZ WebP Tiles (`--exclude -z 15-21`) của 4 nhà máy.<br>- Sơ đồ Sequence/Activity của Module 1 + **Quyển thuyết minh cá nhân 7 chương của SV1** (`Phụ lục C` & `D`). |
| **Thành viên 2 (TV2)**<br>**Tải trọng: ~33%**<br>*(Nhóm trưởng – Module 2)* | **Module 2: Pipeline AI 2 Nhận diện Ảnh lẻ RGB + Phát hiện Lỗi Ảnh nhiệt (Chuẩn IEC 62446-3) & Ánh xạ Phối cảnh Gán mã `module_id`** | 1. **Chia tập Ảnh lẻ RGB & Ảnh nhiệt cách ly `15m` + Giải mã Đủ 4 Trường `DJI Thermal SDK`:** Chia tập dữ liệu tiền sơ khai theo dải không gian cách ly `15m`; bọc thư viện **DJI Thermal SDK (`dirp`)** kèm `libv_list.ini` với đủ 4 tham số (`emissivity = 0.85`, `distance = min(agl, 25.0)`, `humidity`, `reflection`) để giải mã nhiệt độ chuẩn từ `_T.JPG`, phân hạng bất thường `CoA 2 / CoA 3` (với `CoA 1 = Normal`), tính GSD nhiệt chứng minh ngưỡng $5 \times 5\text{ px/cell}$ và quy đổi $\Delta T_{\text{norm}}$ theo chuẩn IEC TS 62446-3.<br>2. **Huấn luyện mới 2 mô hình AI 2A & AI 2B:** Huấn luyện mới mô hình AI 2A (nhận diện tấm pin trên ảnh lẻ RGB) và AI 2B (nhận diện 4 lớp lỗi nhiệt `SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`).<br>3. **Khử méo ống kính (`DewarpData` + `cv2.undistortPoints(..., P=K)`) & Ghép cặp Nội tại RGB–Nhiệt theo Độ cao:** Kiểm tra `DewarpFlag`, quy đổi `cx_opencv = W/2 + cx_dewarp`, `cy_opencv = H/2 + cy_dewarp`, truyền `P=K` khi khử méo 4 đỉnh nhãn OBB và tính ma trận đồng trục `Dual-sensor Homography` riêng cho từng tầng độ cao (`31m`, `35m`, `42m`).<br>4. **Phép chiếu 8-DoF DLT Homography (`Bidirectional Strip Anchoring` + `Negative-Space Occupancy` + `Label-Free QC`), Ghép cặp Hungarian & Khử trùng lặp Đa góc nhìn:** Khóa cứng 2 ảnh đầu/cuối dải bay thấy biên lối đi, nội suy song phương bằng biến đổi `4-DoF Similarity / 6-DoF Affine` liên khung kết hợp hàng rào an toàn RTK ($\pm 45\text{ cm}$ khi `BIDIRECTIONAL`, kẹp chặt $\pm 10\text{ cm}$ khi `UNIDIRECTIONAL_RTK_CLAMPED`), hậu xử lý sạch OBB AI 2A (`Area + Orientation ±15° + NMS`), áp dụng **Khóa lưới Không gian Âm (`Aisle-Gap Occupancy`)** phân định trục `Cross-Track`/`Along-Track` để diệt lỗi trượt hàng ngang trước khi giải `8-DoF DLT Homography (Hartley)` + `Mass-Spring`, gắn **3 cổng QC không cần nhãn (`Aisle-Intrusion`, `GPKG Hole`, `Cross-Frame ID Consensus`)**, **Hungarian Hai Ngưỡng** và gom cụm khử trùng lặp đa ảnh. | - Trọng số AI 2A & AI 2B (`.pt`, `.onnx`) + Bảng khảo sát mô hình & Confusion Matrix.<br>- Module giải mã `DJI Thermal SDK` (4 tham số + `libv_list.ini`) + Khử méo `DewarpData` (`P=K`) + Ghép cặp RGB–Nhiệt.<br>- Module chiếu `8-DoF DLT Homography` (Bidirectional Strip Anchoring) + `Hungarian Matching` + `Multi-View Deduplication`.<br>- Sơ đồ Sequence/Activity của Module 2 + **Quyển thuyết minh cá nhân 7 chương của SV2** (`Phụ lục C` & `D`). |
| **Thành viên 3 (TV3)**<br>**Tải trọng: ~34%**<br>*(Phụ trách Module 3)* | **Module 3: Thiết kế PTTKHT 6 Bước, CSDL PostGIS (`ST_AsMVT` + Trigger An toàn Thời gian) & Phần mềm Web Quản trị Bản sao số 100% Full-Stack Rust (`Axum` + `Leptos WASM` + `MapLibre WebGL` + `Typst PDF`)** | 1. **Chuẩn hóa Hồ sơ 6 bước PTTKHT & CSDL PostGIS 7 bảng:** Thiết kế Use Case, ERD 7 bảng (có khóa `mvt_id BIGSERIAL`, `current_coa_class DEFAULT 1`, các cột môi trường chuẩn IEC 62446-3, `dewarp_applied_in_camera`, ràng buộc `UNIQUE(campaign_id, module_id, fault_class)` và **PostgreSQL Trigger bắt đủ `INSERT/UPDATE/DELETE` kiểm tra `MAX(flight_date)` + ưu tiên độ nghiêm trọng lỗi**).<br>2. **Backend 100% Rust (`solar_backend` — `Axum` + `SQLx` + `PostGIS Dynamic MVT` + `Typst PDF`):** Viết mới hoàn toàn Backend bằng Rust; dùng hàm nội tại **`ST_AsMVT(..., 'mvt_id')` (SELECT kèm `mvt_id AS mvt_id_prop`) và `ST_TileEnvelope(..., margin => 64.0/4096.0)`** phát luồng Vector Tiles (`.mvt` `< 30 KB/tile`), cung cấp API JSON trạng thái lỗi lịch sử (`GET /api/campaigns/{id}/fault_states`), dựng khung `Redis Worker` phụ giúp TV2, và xuất biên bản bảo trì PDF bằng **`Typst`** trong `tokio::task::spawn_blocking`.<br>3. **Giao diện WebAssembly 60 FPS 100% Rust (`solar_frontend` — `Leptos CSR/WASM + Trunk` + `wasm-bindgen` MapLibre GL JS):** Xây dựng crate `solar_frontend` dùng chung trực tiếp `solar_shared` với Backend (`End-to-End Type Safety`); điều khiển `MapLibre GL JS (WebGL)` qua cầu nối mỏng `#[wasm_bindgen]` gồm 4 hàm FFI bậc cao, dùng khóa nguyên `mvt_id` cho `setFeatureState`, gọi `removeFeatureState` + đổi fallback style khi xem lịch sử đợt bay (chống bug "bóng ma trạng thái") và lọc `Vec<i64>` tốc độ native trên WASM truyền vào `['in', ['id'], ['literal', faultMvtIds]]`. | - Bộ bản vẽ 6 bước PTTKHT hoàn chỉnh.<br>- Docker PostGIS 7 bảng + Redis + Workspace 3 Crates 100% Rust (`solar_shared`, `solar_backend`, `solar_frontend`).<br>- Giao diện WebAssembly (`Leptos` + `MapLibre WebGL`) chạy mượt 60 FPS.<br>- **Quyển thuyết minh cá nhân 7 chương của SV3** (`Phụ lục C` & `D`) & Kịch bản Demo trực tiếp. |

---

## 3. THIẾT KẾ HỆ THỐNG THEO 6 BƯỚC PTTKHT, CSDL POSTGIS 7 BẢNG & LUỒNG VECTOR TILES ĐỘNG (`ST_AsMVT`)

### 3.1. Tóm tắt 6 Bước PTTKHT Chuẩn Kỹ nghệ Phần mềm
1. **Bước 1 (Phân tích nghiệp vụ, Phân rã chức năng FDD & Đặc tả Use Case):** Hệ thống phục vụ 3 tác nhân (`System Admin`, `UAV/AI Engineer`, `O&M Technician`) với 7 Use Cases cốt lõi (`UC01` Khởi tạo trang trại & nạp `.gpkg` / XYZ WebP Tiles; `UC02` Chạy Pipeline AI 1 bắt vùng pin méo trên Ortho; `UC03` Tạo đợt bay khảo sát kèm thông số môi trường IEC 62446-3 & tải cặp ảnh lẻ RGB/Nhiệt; `UC04` Chạy Pipeline AI 2 bắt lỗi nhiệt, ánh xạ `module_id` & khử trùng lặp đa góc nhìn; `UC05` Kiểm duyệt QC các ca biên; `UC06` Tương tác Bản đồ số 60 FPS & chuyển đổi xem lịch sử các đợt bay qua JSON Delta; `UC07` Kết xuất biên bản bảo trì PDF chuẩn IEC TS 62446-3 bằng `Typst`).
2. **Bước 2 (Sơ đồ Use Case tổng thể):** Phân quyền rõ ràng giữa Quản trị viên, Kỹ sư AI và Kỹ sư O&M.
3. **Bước 3 (Thiết kế Cơ sở dữ liệu Không gian PostGIS – ERD 7 Bảng + Trigger Đồng bộ An toàn Thời gian):** Chi tiết tại Mục 3.2 bên dưới.
4. **Bước 4 (Sơ đồ Hoạt động Activity & Sơ đồ Tuần tự Sequence):** Mô tả chi tiết luồng bất đồng bộ qua `Rust Axum <-> Redis Queue <-> Python AI Worker <-> PostGIS (Trigger Sync) <-> SSE/WebSocket`.
5. **Bước 5 (Sơ đồ Kiến trúc Clean Architecture & Triển khai Lai `Polyglot Hybrid`):** Tách biệt 4 tầng (Presentation WebGL 60 FPS qua cổng `NGINX Single-Origin` + `Cloudflare Full Strict SSL .id.vn` $\rightarrow$ Application Rust Axum + Typst `spawn_blocking` $\rightarrow$ Domain Spatial & AI Engine bất đồng bộ không đặc quyền `non-root` $\rightarrow$ Infrastructure PostGIS R-Tree, Redis Queue/PubSub & Lưu trữ lai `Local Hot Volume` cho ảnh R-JPEG + `Cloudflare R2 Object Storage` cho `.pmtiles`).
6. **Bước 6 (Hiện thực hóa, Kiểm thử Tích hợp Sớm & Pipeline CI/CD Tự động):** Nối thông Mock Pipeline ngay cuối Tuần 3, nạp trọng số AI thật ở Tuần 4–6, và vận hành quy trình `GitHub Actions CI/CD` (cổng Unit Test `cargo test`/`pytest` $\rightarrow$ đóng gói image gắn tag `git SHA` đẩy lên `ghcr.io` $\rightarrow$ cập nhật VPS).

### 3.2. Sơ đồ Thực thể Liên kết (ERD 7 Bảng Cốt lõi Chuẩn 3NF — Đã chuẩn hóa `CoA 1 = Normal`, `mvt_id_prop` & Trigger An toàn `INSERT / UPDATE / DELETE`)
*(Ghi chú kiến trúc dữ liệu V6.1: Các phát hiện thô trên từng khung hình trước bước khử trùng lặp đa góc nhìn được gom cụm trực tiếp trong bộ nhớ / tệp Parquet trung gian của Python Worker và chỉ UPSERT bản ghi tinh gọn cuối cùng vào `module_inspection_logs`, giúp CSDL PostGIS giữ đúng 7 bảng chuẩn 3NF và tối ưu tốc độ truy vấn).*

1. `solar_plants` *(Nhà máy điện mặt trời)*:
   - `id` (PK, SERIAL), `plant_code` (VARCHAR(16) UNIQUE CHECK IN `('TN19', 'BIM2', 'TNDL', 'TT12')`), `plant_name` (VARCHAR(128)), `capacity_mwp` (DOUBLE PRECISION), `crs_epsg` (INT DEFAULT 32649), `pmtiles_url` (TEXT NOT NULL), `raster_tile_url_template` (TEXT), `boundary_geom` (GEOMETRY(MultiPolygon, 32649) — chỉ mục `GIST`), `created_at` (TIMESTAMPTZ DEFAULT NOW()).
2. `solar_blocks` *(Khu vực / Block Inverter)*:
   - `id` (PK, SERIAL), `plant_id` (FK $\rightarrow$ `solar_plants.id` ON DELETE CASCADE), `block_code` (VARCHAR(32)), `geom` (GEOMETRY(MultiPolygon, 32649) — chỉ mục `GIST`), ràng buộc `UNIQUE (plant_id, block_code)`.
3. `solar_strings` *(Dãy bàn pin & Hệ trục Nội tại PCA)*:
   - `id` (PK, SERIAL), `block_id` (FK $\rightarrow$ `solar_blocks.id` ON DELETE CASCADE), `string_code` (VARCHAR(32)), `tilt_deg` (DOUBLE PRECISION DEFAULT 12.0), `azimuth_deg` (DOUBLE PRECISION DEFAULT 180.0), `pca_axis_u_x` (DOUBLE PRECISION), `pca_axis_u_y` (DOUBLE PRECISION — vector chỉ phương $\vec{u}$ đã khóa dấu theo tương quan từng hàng `Row_ID`), `row_count` (SMALLINT DEFAULT 4), `expected_modules` (INT), `geom` (GEOMETRY(Polygon, 32649) — chỉ mục `GIST`), ràng buộc `UNIQUE (block_id, string_code)`.
4. `solar_modules` *(Bảng định danh gốc Digital Twin của cả 4 nhà máy — Chuẩn hóa `current_coa_class DEFAULT 1` theo IEC TS 62446-3)*:
   - `module_id` (PK, VARCHAR(64), ví dụ `tn19_block1_string4_00458`), **`mvt_id`** (BIGSERIAL UNIQUE NOT NULL — ID số nguyên dương duy nhất dùng làm top-level Feature ID cho Vector Tiles `.mvt` và `setFeatureState`), `plant_id` (FK), `block_id` (FK), `string_id` (FK), `row_id` (SMALLINT CHECK `row_id BETWEEN 1 AND 6`), `pin_index` (INT CHECK `pin_index > 0`).
   - `is_distorted_recovered` (BOOLEAN DEFAULT FALSE — đánh dấu tấm pin vùng méo đường ghép ảnh được AI 1 + Topological Snapping khôi phục).
   - `current_health_status` (VARCHAR(32) DEFAULT `'NORMAL'` CHECK IN `('NORMAL', 'SingleHotSpot', 'MultiHotSpot', 'Bypass', 'ModuleOpenCircuit')`), **`current_coa_class`** (SMALLINT **DEFAULT `1`** CHECK (`current_coa_class IN (1, 2, 3)`) — trong đó `1 = CoA 1 (Normal / No abnormality)`, `2 = CoA 2 (Thermal abnormality)`, `3 = CoA 3 (Safety-relevant abnormality)` theo đúng chuẩn IEC TS 62446-3).
   - `centroid_geom` (GEOMETRY(Point, 32649) — chỉ mục `GIST`), `geom` (GEOMETRY(Polygon, 32649) — chỉ mục `idx_solar_modules_geom USING GIST (geom)` và `idx_solar_modules_plant_mvt (plant_id, mvt_id)`).
5. `flight_campaigns` *(Quản lý các lần bay khảo sát — Đủ 4 tham số môi trường cho `DJI Thermal SDK` & IEC TS 62446-3)*:
   - `id` (PK, UUID), `plant_id` (FK), `campaign_name` (VARCHAR(128)), `flight_date` (TIMESTAMPTZ NOT NULL), `uav_camera_model` (VARCHAR(32) CHECK IN `('DJI_ZH20T', 'DJI_M2EA', 'DJI_P1')`), `planned_altitude_m` (DOUBLE PRECISION), `recorded_altitude_m` (DOUBLE PRECISION), `gsd_rgb_cm` (DOUBLE PRECISION), `gsd_thermal_cm` (DOUBLE PRECISION).
   - **`irradiance_wm2`** (DOUBLE PRECISION DEFAULT 850.0 — Cường độ bức xạ mặt phẳng giàn pin $G_{\text{POA}} \ge 600\text{ W/m}^2$), **`ambient_temp_c`** (DOUBLE PRECISION DEFAULT 32.0), **`wind_speed_ms`** (DOUBLE PRECISION DEFAULT 2.5), **`relative_humidity_pct`** (DOUBLE PRECISION **DEFAULT 70.0**), **`reflected_temp_c`** (DOUBLE PRECISION **DEFAULT 5.0** — Nhiệt độ bức xạ biểu kiến nền trời quang/môi trường hoặc đọc trực tiếp từ R-JPEG qua `dirp_get_measurement_params`), **`emissivity`** (DOUBLE PRECISION **DEFAULT 0.85** — Hệ số phát xạ kính cường lực mặt trước theo IEC TS 62446-3).
   - `status` (VARCHAR(32) DEFAULT `'PROCESSING'` CHECK IN `('PENDING', 'UPLOADED', 'PROCESSING', 'PROCESSING_AI', 'COMPLETED', 'FAILED')`), `created_at` (TIMESTAMPTZ DEFAULT NOW()).
6. `raw_image_pairs` *(Cặp ảnh thô RGB + Nhiệt theo dải bay — Lưu khoảng cách Laser LRF, cờ `DewarpFlag` và thứ tự `Bidirectional Strip Anchoring`)*:
   - `id` (PK, UUID), `campaign_id` (FK), `strip_id` (VARCHAR(64)), `strip_sequence_idx` (INT — thứ tự ảnh liên tiếp trong dải bay phục vụ nội suy song phương hai đầu dải bay), `rgb_path` (TEXT NOT NULL — `_W.JPG`), `thermal_path` (TEXT — `_T.JPG`), `recorded_agl_m` (DOUBLE PRECISION), `lrf_target_distance_m` (DOUBLE PRECISION — khoảng cách đo xa Laser trên `ZH20T`), `gimbal_yaw` (DOUBLE PRECISION), `gimbal_pitch` (DOUBLE PRECISION), `rtk_fix_flag` (SMALLINT DEFAULT 50).
   - **`dewarp_applied_in_camera`** (BOOLEAN **DEFAULT TRUE** — 100% ảnh khảo sát `ZH20T` & `M2EA` đã khử méo sẵn trong camera; chỉ kích hoạt nhánh dự phòng `cv2.undistortPoints(..., P=K)` khi `DewarpFlag == 0`), `dewarp_params` (JSONB — lưu $f_x, f_y, c_{x,\text{opencv}}, c_{y,\text{opencv}}, k_1..k_3, p_1, p_2$), `camera_center_geom` (GEOMETRY(Point, 32649) — chỉ mục `GIST`).
7. `module_inspection_logs` *(Bảng kết quả chẩn đoán chính thức sau khi đã gom cụm khử trùng lặp đa góc nhìn & Hậu kiểm QC — Chỉ nhận `iec_coa_class IN (2, 3)` kèm `om_priority`)*:
   - `id` (PK, UUID), `campaign_id` (FK), `module_id` (FK $\rightarrow$ `solar_modules.module_id`), `best_image_pair_id` (FK $\rightarrow$ `raw_image_pairs.id` ON DELETE SET NULL — ảnh có góc nhìn gần tâm quang học nadir nhất), `observation_count` (SMALLINT DEFAULT 1 — số ảnh liên tiếp cùng nhìn thấy lỗi này).
   - `fault_class` (VARCHAR(32) CHECK IN `('SingleHotSpot', 'MultiHotSpot', 'Bypass', 'ModuleOpenCircuit')`), **`iec_coa_class`** (SMALLINT CHECK (`iec_coa_class IN (2, 3)`)), **`om_priority`** (VARCHAR(16) CHECK (`om_priority IN ('LOW', 'MEDIUM', 'HIGH')`)), `confidence` (DOUBLE PRECISION), `temp_max_c` (DOUBLE PRECISION), `temp_median_ref_c` (DOUBLE PRECISION), `temp_delta_measured_c` (DOUBLE PRECISION), `temp_delta_norm_1000wm2_c` (DOUBLE PRECISION).
   - `spatial_iou` (DOUBLE PRECISION), `centroid_error_cm` (DOUBLE PRECISION), `hungarian_margin` (DOUBLE PRECISION), `anchoring_mode` (VARCHAR(32) DEFAULT `'BIDIRECTIONAL'` CHECK IN `('BIDIRECTIONAL', 'UNIDIRECTIONAL_RTK_CLAMPED')`).
   - `qc_status` (VARCHAR(32) DEFAULT `'AUTO_VERIFIED'` CHECK IN `('AUTO_VERIFIED', 'PENDING_QC', 'HUMAN_CONFIRMED', 'HUMAN_CORRECTED', 'QC_REJECTED')`), `reviewer_note` (TEXT), `crop_rgb_url` (TEXT), `crop_thermal_url` (TEXT), `bbox_thermal_px` (JSONB NOT NULL), `hotspot_geom` (GEOMETRY(Polygon, 32649)), `updated_at` (TIMESTAMPTZ DEFAULT NOW()).
   - **Ràng buộc duy nhất:** `CONSTRAINT uq_campaign_module_fault UNIQUE (campaign_id, module_id, fault_class)`.
   - **Cơ chế Đồng bộ Ngược An toàn Thời gian (`INSERT / UPDATE / DELETE`) & Xử lý Đa lỗi (`02_triggers.sql`):**
     ```sql
     CREATE OR REPLACE FUNCTION fn_recompute_single_module_health(
         p_campaign_id UUID,
         p_module_id VARCHAR
     ) RETURNS VOID AS $$
     DECLARE
         v_plant_id INT;
         v_camp_date TIMESTAMPTZ;
         v_max_date TIMESTAMPTZ;
         v_top_fault VARCHAR;
         v_top_coa SMALLINT;
     BEGIN
         IF p_module_id IS NULL THEN
             RETURN;
         END IF;

         SELECT plant_id, flight_date INTO v_plant_id, v_camp_date
         FROM flight_campaigns WHERE id = p_campaign_id;

         SELECT MAX(flight_date) INTO v_max_date
         FROM flight_campaigns WHERE plant_id = v_plant_id;

         -- Chỉ cập nhật bảng gốc solar_modules nếu sự kiện thuộc đợt bay mới nhất của nhà máy
         IF v_camp_date = v_max_date THEN
             SELECT fault_class, iec_coa_class INTO v_top_fault, v_top_coa
             FROM module_inspection_logs
             WHERE campaign_id = p_campaign_id
               AND module_id = p_module_id
               AND qc_status <> 'QC_REJECTED'
             ORDER BY iec_coa_class DESC,
                      CASE fault_class
                          WHEN 'ModuleOpenCircuit' THEN 4
                          WHEN 'Bypass' THEN 3
                          WHEN 'MultiHotSpot' THEN 2
                          ELSE 1
                      END DESC,
                      temp_delta_measured_c DESC
             LIMIT 1;

             -- Nếu không còn lỗi hợp lệ nào (do DELETE hoặc QC_REJECTED), tự động trả về NORMAL & CoA 1
             UPDATE solar_modules
             SET current_health_status = COALESCE(v_top_fault, 'NORMAL'),
                 current_coa_class = COALESCE(v_top_coa, 1)
             WHERE module_id = p_module_id;
         END IF;
     END;
     $$ LANGUAGE plpgsql;

     CREATE OR REPLACE FUNCTION fn_sync_module_health_after_inspection()
     RETURNS TRIGGER AS $$
     BEGIN
         IF TG_OP = 'DELETE' THEN
             PERFORM fn_recompute_single_module_health(OLD.campaign_id, OLD.module_id);
             RETURN OLD;
         ELSIF TG_OP = 'UPDATE' THEN
             IF OLD.module_id IS DISTINCT FROM NEW.module_id THEN
                 PERFORM fn_recompute_single_module_health(OLD.campaign_id, OLD.module_id);
             END IF;
             PERFORM fn_recompute_single_module_health(NEW.campaign_id, NEW.module_id);
             RETURN NEW;
         ELSE -- INSERT
             PERFORM fn_recompute_single_module_health(NEW.campaign_id, NEW.module_id);
             RETURN NEW;
         END IF;
     END;
     $$ LANGUAGE plpgsql;

     DROP TRIGGER IF EXISTS trg_sync_module_health_after_inspection ON module_inspection_logs;
     CREATE TRIGGER trg_sync_module_health_after_inspection
     AFTER INSERT OR UPDATE OR DELETE ON module_inspection_logs
     FOR EACH ROW EXECUTE FUNCTION fn_sync_module_health_after_inspection();
     ```

### 3.3. Hàm SQL Vector Tiles Động (`03_mvt_funcs.sql` — `ST_AsMVT`) & Logic Chuyển đổi Đợt bay Lịch sử Không Bị "Bóng ma Trạng thái" trên MapLibre GL JS
```sql
CREATE OR REPLACE FUNCTION get_solar_modules_mvt(
    p_z INT,
    p_x INT,
    p_y INT,
    p_plant_id INT
) RETURNS BYTEA AS $$
DECLARE
    v_mvt BYTEA;
BEGIN
    SELECT ST_AsMVT(tile, 'solar_modules_layer', 4096, 'geom', 'mvt_id') INTO v_mvt
    FROM (
        SELECT
            m.mvt_id,
            m.mvt_id AS mvt_id_prop,
            m.module_id,
            m.row_id,
            m.pin_index,
            m.is_distorted_recovered,
            m.current_health_status,
            m.current_coa_class,
            ST_AsMVTGeom(
                ST_Transform(m.geom, 3857),
                ST_TileEnvelope(p_z, p_x, p_y),
                4096,
                64,
                true
            ) AS geom
        FROM solar_modules m
        WHERE m.plant_id = p_plant_id
          AND m.geom && ST_Transform(
              ST_TileEnvelope(p_z, p_x, p_y, margin => (64.0 / 4096.0)),
              32649
          )
    ) AS tile
    WHERE geom IS NOT NULL;

    RETURN COALESCE(v_mvt, ''::BYTEA);
END;
$$ LANGUAGE plpgsql STABLE PARALLEL SAFE;
```
- **Giải pháp triệt tiêu hoàn toàn Bug "Bóng ma trạng thái" (`Ghost State`) & Giới hạn `setFilter` qua cầu nối `Leptos WASM <-> wasm-bindgen <-> MapLibre GL JS`:**
  1. Khi người dùng chuyển sang xem một đợt bay cũ trong lịch sử (`!resp.is_latest`), `solar_frontend` (`Leptos`) nhận gói JSON lỗi siêu nhẹ (`~20 KB`) đã deserialize chuẩn kiểu `CampaignFaultStatesResponse` từ `solar_shared` và gọi hàm cầu nối `#[wasm_bindgen] apply_campaign_fault_states(resp.is_latest, faults_js)`: bên phía WebGL xóa sạch trạng thái cũ bằng `map.removeFeatureState({ source: 'solar_modules', sourceLayer: 'solar_modules_layer' })`, nạp loạt `map.setFeatureState` theo khóa nguyên `mvt_id`, và cập nhật biểu thức tô màu dùng fallback `1` (Normal) thay vì đọc cột `current_coa_class` của đợt bay mới nhất:
     ```rust
     // Trong crates/solar_frontend (Leptos Reactive Effect)
     let faults_js = serde_wasm_bindgen::to_value(&resp.faults).unwrap();
     apply_campaign_fault_states(resp.is_latest, faults_js);
     // Bên trong maplibre_bridge.js:
     // const activeCoaExpr = isLatest
     //   ? ["coalesce", ["feature-state", "coa_class"], ["get", "current_coa_class"]]
     //   : ["coalesce", ["feature-state", "coa_class"], 1];
     ```
  2. Khi người dùng bật bộ lọc *"Chỉ hiện tấm pin lỗi CoA 3 / Loại lỗi X"*, vì MapLibre GL JS không cho phép dùng `["feature-state", ...]` bên trong `map.setFilter` ([MapLibre Issue #6213](https://github.com/maplibre/maplibre-gl-js/issues/6213)), `solar_frontend` lọc trực tiếp mảng `mvt_id` ngay trong bộ nhớ tuyến tính WASM của Rust rồi truyền qua FFI sang `map.setFilter`:
     ```rust
     let filtered_ids: Vec<f64> = current_faults.get()
         .iter()
         .filter(|f| active_filter.matches(f))
         .map(|f| f.mvt_id as f64) // An toàn trong miền số nguyên chính xác 53-bit của JS Number
         .collect();
     apply_coa_or_fault_filter(&filtered_ids, false);
     // Bên trong maplibre_bridge.js:
     // map.setFilter('solar-modules-fill', ['in', ['id'], ['literal', Array.from(filteredIds)]]);
     ```

---

## 4. ĐÁNH GIÁ ĐỘ PHỨC TẠP THUẬT TOÁN & BỘ CÂU TRẢ LỜI PHẢN BIỆN AI TRƯỚC HỘI ĐỒNG

### 4.1. Bảng Đánh giá Độ phức tạp Thuật toán ($O(\cdot)$)
| Bài toán con trong Pipeline | Giải thuật ngây thơ (Naive Approach) | Giải thuật đề xuất trong ĐATN | Độ phức tạp Thời gian & Không gian | Hiệu quả thực tế |
| :--- | :--- | :--- | :--- | :--- |
| **1. Tìm tấm pin ứng viên trên Bản đồ số (`spatial_grid_index`)** | Quét vét cạn tính IoU giữa $M$ hộp dự đoán với $N$ tấm pin trong CSDL: **$O(M \times N)$** ($\approx 1,86 \times 10^8$ phép tính). | Truy vấn vùng bao **R-Tree (`GIST` / `STRtree`)** kết hợp **KD-Tree** 2D trong bán kính $r = 52,4\text{ cm}$: **$O(M \log N)$**. | Thời gian: **$O((N + M) \log N)$**<br>Không gian: **$O(N)$** | Giảm số phép tính IoU hình học hơn **4.500 lần**, chạy xong trong **$< 0,2\text{ giây}$**. |
| **2. Nắn chỉnh lưới đàn hồi (`Elastic Mass-Spring Regularization`)** | Giải hệ phương trình ma trận đặc $(2M \times 2M)$ bằng khử Gauss: **$O(M^3)$**. | Biểu diễn đồ thị lò xo thưa (bậc trung bình $d \le 4$) và giải tối ưu lặp `Conjugate Gradient / L-BFGS`: **$O(I \cdot |E|) = O(I \cdot M)$**. | Thời gian: **$O(I \cdot M)$**<br>Không gian: **$O(M + |E|)$** | Xử lý hàng nghìn tấm pin trong **$< 0,8\text{ giây}$**, kéo sai số RMSE xuống **`< 12 cm`**. |
| **3. Ghép cặp tối ưu Một-đối-Một (`Hungarian Optimal Assignment`)** | Chạy thuật toán Kuhn-Munkres trên toàn ma trận đặc $(M \times N)$: **$O(M^2 \cdot N)$**. | **Phân rã cụm không gian theo `Block/String` + Cắt tỉa ma trận thưa ($\Delta d < 52,4\text{ cm}$):** Chia thành $C$ thành phần liên thông độc lập, mỗi cụm $m_c \le 2..35$ tấm: **$O(\sum_{c=1}^{C} m_c^3) \approx O(M \cdot \bar{m}^2)$**. | Thời gian: **$O(M \cdot \bar{m}^2)$** ($\bar{m} \ll M$)<br>Không gian: **$O(M \cdot k)$** | Ghép khung lỗi thực tế (`M=10`) chỉ mất **`2,38 ms`** (nhanh gấp `2,10×–4,12×` Dense `5.000` cột), triệt tiêu **`100%` xung đột gán trùng** (`5,706% → 0,000%`), nâng `AUTO_VERIFIED Top-1` lên **`81,48%`** (`+16,62%` vs Greedy) trên kiểm định chéo đơn khung khác mùa `UAV ↔ Ortho`. |
| **4. Ước lượng Phối cảnh `8-DoF DLT Homography` + Nội suy Song phương Dải bay** | Giải SVD trực tiếp trên tọa độ UTM thô ($\kappa_8(A) \sim 3,6\text{–}8,2 \times 10^{11}$) hoặc nhân chuỗi 8-DoF Homography đơn hướng gây suy biến tỷ lệ ở giữa dãy (`RMSE = 3.478,7 cm`). | **Neo Hai đầu Dải bay (`Bidirectional Strip Anchoring` với `Visual SIFT 4-DoF` liên khung) + Khóa Không gian Âm + Chuẩn hóa Hartley** đưa tọa độ về gốc $(0,0)$ khoảng cách trung bình $\sqrt{2}$ trước khi giải SVD + RANSAC: **$O(R_{\text{iter}} + K)$**. | Thời gian: **$O(K)$**<br>Không gian: **$O(K)$** | Giảm số điều kiện ma trận $\kappa_8(A)$ xuống **`2,95–3,95`** (cải thiện **`> 10^{11}` lần**), giảm `93,3%` `RMSE_2D` vs GPS thô (`Median = 10,30 cm`, `P95 = 30,83 cm`, `Mean IoU = 0,7473`) và triệt tiêu trôi dạt tỷ lệ ở độ cao 31m. |
| **5. Truy vấn Vector Tiles (`ST_AsMVT`) & Cập nhật Trạng thái WebGL (`mvt_id`)** | Quét tuần tự xuất GeoJSON $O(N)$ (`842,6 ms`, `18,4 MB`) và băm chuỗi `promoteId: "module_id"` $O(V \cdot L_{\text{str}})$ (`9,8–14,5 ms`). | Chỉ mục R-Tree `GIST (geom_3857)` + `ST_AsMVT(..., 'mvt_id')` + RAM Tile Cache (`Arc<RwLock<HashMap>>`) + GPU Feature Table số nguyên `uint64` & lọc mảng tuyến tính WASM `Vec<f64>`. | SQL MISS: **$O(\log N + K_{\text{tile}})$**<br>Cache HIT & Đổi màu 1 tấm: **$O(1)$** | Trên 10 ô `Z19` thực tế (`37,97 KB/tile`): SQL trực tiếp **`8,56 ms`**, `Cache HIT` **`2,77–5,26 ms`** ở tải **`498,3 req/s`**, RAM **`15,11 MB`**; cập nhật `120` tấm trong **`0,42–1,15 ms`**, giữ cứng **`60 FPS`**. |

### 4.2. Bảng Khảo sát & Lý giải Chọn Mô hình theo Phần cứng (`CPU, GPU, VRAM`) & Lựa chọn Hạ tầng Lưu trữ (`PostGIS` vs `NoSQL/Vector DB`)
- **Trả lời câu hỏi 1 (*"Tại sao chọn `YOLO11s-OBB` dựa trên phần cứng thực tế đang có?"*):**
  - **Ràng buộc phần cứng thực tế:** Huấn luyện trên `NVIDIA L4 (24GB VRAM)` ở kích thước `1024×1024` với mật độ cực đặc **`385–634` tấm pin/ảnh** (khi ghép Mosaic lên tới `~1.800` hộp/ảnh), và triển khai thực tế nạp **đồng thời 2 mô hình `AI 2A + AI 2B`** trên Laptop/Worker trạm mặt đất (`4–8 GB VRAM`).
  - **Số liệu đo thực tế (`task2_2`, `task2_3` & kiểm toán chọn mô hình 100% trên `Subset30 Valid` tại `task4_2b` theo tiêu chí Pareto `Accuracy – VRAM – GFLOPs – Tốc độ hội tụ`):** **`YOLO11s-OBB`** (`9,71M` tham số, **`57,69 GFLOPs @1024`** / `22,66 GFLOPs @640`, trọng số FP16 chỉ `~18,9 MB`) tiêu tốn **`1,28 GB VRAM/ảnh`** (**`10,20 GB`** ở `batch=8` bản Full; `9,91 GB` trên Subset 30%) trên `AI 2A` với độ trễ **`8,64 ms/ảnh`** (Full Test: `mAP@50 = 98,98%`, `mAP@50:95 = 96,85%`; trên `Subset30 Valid` đạt **`Val Recall = 99,56%`** cao nhất toàn bảng, `Val mAP@50:95 = 95,39%`, hội tụ nhanh gấp `4×` Pure Scratch) và **`4,00 ms/ảnh`** trên `AI 2B` (Full Test `31M`: `mAP@50 = 84,33%`; trên `Subset30 Valid + Synthetic Val OBB` đã lọc sạch 100% donor `*_cpaug`/`*_agcaug` đạt **`Syn-Val ModuleOC AP@50 = 59,21%`**, **`Val 4-Class Composite mAP@50 = 72,24%`** — vượt `YOLOv8s-OBB` `71,14%` và `YOLO11n-OBB` `71,04%` — cùng **`Oriented Skew-IoU@50 Recall = 80,31%`** vượt cả 3 họ HBB). Trong khi đó, trên `Subset30 Valid` AI 2B, bản `Nano` tụt `Skew-IoU Recall` xuống **`68,40%`** (`-11,91%`), còn bản `Medium` nặng gấp **`3,18–3,19 lần` GFLOPs** (`184,02` vs `57,69` trên AI 2A; `72,01` vs `22,66` trên AI 2B), chậm hơn `2,4×` và vượt ngân sách VRAM khi nạp đồng thời `AI 2A + AI 2B` trên trạm mặt đất `4–8 GB VRAM`.
- **Trả lời câu hỏi 2 (*"Tại sao các mô hình cũ hơn / họ kiến trúc khác không phù hợp?" — Chứng minh bằng số liệu `Subset30 Valid` & phần cứng đo thật):**
  1. **Họ 2-Stage & 1-Stage Anchor (`Faster R-CNN R50-FPN v2`, `RetinaNet R50-FPN v2`):** Trên `AI 2A (1024×1024)`, tầng RPN (`2.000` proposals) và Anchor đặc ngốn **`205–280 GFLOPs`**, chiếm **`4,17–5,23 GB VRAM ngay ở `batch=1`** (cao gấp **`3,3–4,1 lần`** VRAM/ảnh của `YOLO11s-OBB`, tràn `24 GB VRAM` nếu chạy `batch=8`), chậm hơn **`3,3–6,3 lần`** (`30,30–57,77 ms/ảnh`), `Val mAP@50` tụt xuống `92,06%` (`Faster R-CNN`) và `69,29%` (`RetinaNet`); trên `AI 2B Valid`, `RetinaNet` tụt xuống **`Val 4-Class Composite = 52,10%`** (`Skew-IoU Recall = 47,65%`).
  2. **Họ Transformer (`RT-DETR-L`):** Giới hạn cứng **`300 object queries`** ở tầng Decoder bị bão hòa hoàn toàn khi ảnh chứa `385–634` tấm pin, kéo `Val Recall` trên `AI 2A` rơi xuống **`64,05%`** (`Val mAP@50 = 64,00%`, `Skew-IoU Recall = 63,93%`) dù tốn **`271,10 GFLOPs`** và `34,74 ms/ảnh`.
  3. **Họ Hộp ngang không xoay (`YOLOv8s-HBB`):** Không có góc xoay $\theta$ nên ôm lẫn nền nóng và tấm bên cạnh khi bay chéo góc (`BIM2`), làm `Val Skew-IoU@50 Recall` trên `AI 2B` tụt **`-6,12%`** (`74,19%` vs `80,31%`), đồng thời không cung cấp được 4 đỉnh định hướng `(TL, TR, BR, BL)` cho `8-DoF DLT Homography`.
  4. **Thế hệ OBB cũ (`YOLOv8s-OBB` dùng `C2f` thay vì `C3k2 + C2PSA`):** Nặng hơn **`+31,5% GFLOPs`** (`75,86` vs `57,69`), thấp hơn `-1,22%` `Val mAP@50:95` trên `AI 2A` (`94,17%` vs `95,39%`), và trên `AI 2B Valid` thấp hơn cả `Val 4-Class Composite` (`71,14%` vs `72,24%`) lẫn `Skew-IoU Recall` (`73,64%` vs `80,31%`, **`-6,67%`**).
- **Trả lời câu hỏi 3 (*"Tại sao dùng `PostGIS + JSONB + Redis + Parquet` thay vì `MongoDB` hay `Vector DB (Qdrant)`?"*):**
  - `PostGIS` cung cấp trực tiếp hàm nhân C `ST_AsMVT` xuất Protobuf `.mvt` và giao dịch ACID + Trigger kiểm tra `MAX(flight_date)` (điều `MongoDB 2dsphere` không hỗ trợ nguyên bản); dữ liệu bán cấu trúc (`dewarp_params`, `bbox_thermal_px`) đã tận dụng kiểu `JSONB` ngay trong PostgreSQL.
  - Không dùng `Vector DB (Qdrant)` để định vị `module_id` vì `145.979` tấm pin có ngoại hình thị giác giống hệt nhau (*Extreme Visual Perceptual Aliasing* — độ tương đồng cosine giữa các tấm khác vị trí đều `> 0,99`); do đó định vị bắt buộc giải bằng hình học `Strip Homography + Hungarian`. `Qdrant` được định vị đúng vai trò ở **Hướng mở (`CLO3`)** cho bài toán *Tra cứu tương đồng hình thái ảnh cắt khuyết tật nhiệt* hỗ trợ kỹ sư duyệt ca biên `PENDING_QC`.

---

## 5. MA TRẬN THAM CHIẾU CHUẨN ĐẦU RA (CLO) – HƯỚNG CHỨNG MINH & HƯỚNG MỞ

| Mã CLO (HP `7724162` & QĐ `483`) | Nội dung yêu cầu của Chuẩn đầu ra | Hướng chứng minh cụ thể trong Báo cáo & Sản phẩm ĐATN | Hướng mở phát triển (Future Work) |
| :--- | :--- | :--- | :--- |
| **`CLO1` (HP)**<br>*(Tương ứng `CLO1`, `CLO3` QĐ 483)* | Phân tích có hệ thống bài toán KHMT bằng toán học, KHTN và kiến thức chuyên ngành; đánh giá độ phức tạp thuật toán $O(n)$, ma trận, xác suất, quy luật vật lý. | 1. **Toán học & Quang học:** Hệ trục nội tại PCA $(\vec{u}, \vec{v})$ khóa hướng bằng tương quan từng hàng $\text{Cov}_r(u, \text{ID\_Pin}) > 0$, khử méo ống kính `DewarpData` với `cx_opencv = W/2 + cx_dewarp` và `cv2.undistortPoints(..., P=K)`, chuẩn hóa Hartley, 8-DoF DLT Homography (Nội suy song phương hai đầu dải bay `Bidirectional Strip Anchoring`), hàm mất mát `ProbIoU`, thuật toán Hungarian và phân tích **tính phân tán Non-IID đa nhà máy** (khác cảm biến/độ cao/AGC) cho nhánh thích nghi `PFL + Active Learning`.<br>2. **Vật lý nhiệt học & Quang học (IEC TS 62446-3):** Giải mã bức xạ Planck qua `DJI Thermal SDK (dirp)` với đủ 4 tham số (`emissivity = 0.85`, `sdk_distance <= 25.0m`, `humidity`, `reflection`), phân tích ngưỡng GSD nhiệt $5 \times 5\text{ px/cell}$ ($2,75\text{ cm/px}$ ở `31m` vs $3,73\text{ cm/px}$ ở `42m`), phân hạng chuẩn `CoA 1 = Normal`, `CoA 2/3 = Abnormality` và quy đổi $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \cdot (1000/G_{\text{POA}})^x$.<br>3. **Độ phức tạp thuật toán & Kiểm chứng 4 tầng:** Bảng chứng minh giảm độ phức tạp từ $O(M \times N)$ xuống $O((N+M) \log N)$ nhờ R-Tree/KD-Tree, giải hệ thưa $O(I \cdot M)$ cho mạng lò xo Mass-Spring, và **4 tầng kiểm chứng ánh xạ tọa độ** (*Warped UAV over Ortho Z21*, `10.313` ICPs, 3 bất biến vật lý tự kiểm chứng, đếm tương đối Block/String). | Mở rộng sang mô hình **Chiếu tia 3D (3D Ray-Casting trên DSM/DEM `.tif` và đám mây điểm `.laz`)** cho các nhà máy điện mặt trời lắp đặt trên sườn đồi dốc phức tạp. |
| **`CLO2` (HP)**<br>*(Tương ứng `CLO2`, `CLO5`, `CLO7` QĐ 483)* | Thiết kế và hiện thực hóa giải pháp đáp ứng yêu cầu, khả thi, hiệu quả; tuân thủ PTTKHT (UML, ERD, Clean Architecture) và tích hợp yếu tố đạo đức, môi trường, an toàn xã hội. | 1. **Thiết kế PTTKHT 6 bước & Triển khai thực tế 2 tầng (`Field GCS` + `VPS .id.vn`):** Kiến trúc `Polyglot Hybrid` kết hợp `NGINX Single-Origin Reverse Proxy` (`Cloudflare Full Strict Origin CA SSL`), Backend Rust `Axum`, PostGIS `ST_AsMVT` (khóa nguyên `mvt_id`, Trigger kiểm tra `MAX(flight_date)` an toàn xóa `CASCADE`), lưu trữ bản đồ `.pmtiles` trên `Cloudflare R2` (HTTP Range `206`), xuất PDF `Typst` trong `spawn_blocking`, cùng cơ chế bảo vệ dữ liệu (`Path Jail`, Streaming Upload kiểm tra chữ ký JPEG, non-root containers).<br>2. **Đạo đức AI, Bảo mật (`Privacy-by-Design`) & An toàn vận hành (`Human-in-the-Loop`):** Cơ chế **Dual-Threshold Gating + Negative-Space QC (`Aisle-Intrusion > 8%` + cảnh báo HUD cho ca `0` log như `TT12_39M`) + Cross-Frame ID Consensus**: tự động gắn cờ `PENDING_QC` (**`31/135` bản ghi lỗi = `22,96%`** trên thực nghiệm toàn trình 4 nhà máy Tuần 6) nâng độ tin cậy nhóm `AUTO_VERIFIED` lên **`81,48%` (`22/27` mẫu trên `N = 40` `Golden Audit Set`)** (`+16,62%` vs Greedy); đồng thời khép kín vòng lặp **Human-in-the-Loop $\rightarrow$ `GET /api/campaigns/{id}/al_dataset_export` (không phá ERD 7 bảng) $\rightarrow$ `PFL` cục bộ** giữ ảnh UAV gốc/tọa độ GPS ở lại biên trạm, chỉ trao đổi cập nhật trọng số nhẹ. | Nâng cấp hàng đợi lên **Transactional Outbox + Redis Streams (`XREADGROUP/XACK` + DLQ)**, phân quyền **OIDC/RBAC**, và tự động xuất tệp đường bay kiểm tra lại (`.kmz` Waypoint) cho drone DJI tại các cụm `module_id` lỗi `CoA 3`. |
| **`CLO3` (HP)**<br>*(Tương ứng `CLO1`, `CLO2`, `CLO7` QĐ 483)* | Vận dụng hiệu quả kiến thức Trí tuệ nhân tạo: khảo sát lựa chọn mô hình theo phần cứng, tự huấn luyện mô hình trên bộ dữ liệu xây dựng từ đầu, tối ưu hóa và đánh giá định lượng. | 1. **Tự huấn luyện & Khảo sát đối chứng minh bạch:** Bảng thực nghiệm đối sánh giữa 4 họ kiến trúc (`HBB`, `Oriented R-CNN`/`Rotated RetinaNet`, `RT-DETR`, `YOLO-OBB`) trên `Stratified Subset` và đối chứng cả 2 chế độ khởi tạo (`Random Init 300 epochs` vs `Pretrained Backbone Init`) theo CPU, GPU, VRAM, GFLOPs, FPS.<br>2. **Đánh giá đa trang trại, đa độ cao, tối ưu `ONNX` & Nhánh mở rộng `PFL + QC-Driven AL` (Tuần 7):** Kiểm chứng trên dữ liệu 4 trang trại Ninh Thuận, 4 tầng độ cao (`87m`, `42m`, `35m`, `31m`), nén mô hình `ONNX Runtime` + đường ống 3 giai đoạn đa luồng, và **mô phỏng Cross-Silo `FedPer/FedBN + QC-Driven AL` trên nền $\theta^{(0)}$** đối chứng 4 cấu hình (`Global` vs `Local-Only` vs `FedAvg+Random` vs `PFL+AL`) kèm định lượng tiết kiệm nhãn (`%`) và truyền thông (`MB/vòng`). | Nghiên cứu mạng **Cross-Modal Attention hợp nhất trực tiếp đặc trưng RGB + Nhiệt 16-bit** và lưu trữ vector đặc trưng vào **Qdrant Vector DB** để dự báo tốc độ suy thoái tấm pin theo chuỗi thời gian. |
| **`CLO4` (HP)**<br>*(Tương ứng `CLO4`, `CLO6` QĐ 483)* | Trình bày hiệu quả đồ án qua báo cáo văn bản chuẩn thể thức, slide bảo vệ tách bạch Đầu vào/Đầu ra – Thực thi, thuyết trình và trả lời phản biện. | **03 quyển báo cáo 7 chương viết riêng** ($\le 150$ trang/quyển chuẩn QĐ `483/QĐ-ĐHXDHN`, có `Hình 1.1` ranh giới cá nhân, `Phụ lục C` khai báo AI 0–4 và `Phụ lục D` `Mẫu ĐATN-02`) + **01 bộ Slide chung** (Slide 1–6 chỉ nêu Đầu vào/Đầu ra, không nêu thuật toán); **Demo 3 lớp dự phòng** (Mã QR trải nghiệm trực tiếp trên `.id.vn` + Local Docker 60 FPS tại bục giảng + Video/PDF dự phòng). | Công bố bài báo khoa học và bộ dữ liệu chuẩn hóa của 4 trang trại điện mặt trời. |
| **`CLO5` (HP)**<br>*(Tương ứng `CLO4`, `CLO6`, `CLO8` QĐ 483)* | Làm việc nhóm hiệu quả: phân chia 3 module cân bằng tải (`33% – 33% – 34%`), tích hợp sớm từ Tuần 3–4 qua GitFlow/Docker. | Phân định rõ 3 Module cá nhân kèm hợp đồng giao tiếp chung (`spatial_grid_index`, `solar_shared` crate, `DATA_CONTRACT.md`), tích hợp sớm từ cuối Tuần 3, **kiểm thử chéo liên module (`Cross-Module Peer Testing`)** và vận hành cổng **CI/CD GitHub Actions $\rightarrow$ `ghcr.io`** tự động chặn lỗi trước khi phát hành. | Phát triển thành nền tảng SaaS thương mại đa máy chủ (Distributed Cache sau `NGINX upstream`) phục vụ kiểm định O&M năng lượng tái tạo tại Việt Nam. |

---

## 6. PHỤ LỤC: DỰ THẢO NỘI DUNG PHIẾU GIAO NHIỆM VỤ ĐATN (THEO MẪU ĐATN-01 – HUCE)

1. **Tên đề tài Đồ án tốt nghiệp (Đồng bộ [Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md](./Mau_DATN_01_Phieu_Giao_Nhiem_Vu.md)):**
   - **Tên đề tài chung của Nhóm (Slide bảo vệ chung):** *Hệ thống bản sao số và trí tuệ nhân tạo đa luồng trong giám sát, định vị khuyết tật nhà máy điện mặt trời từ dữ liệu UAV* (*A Multi-Threaded AI-Integrated Digital Twin System for Solar Farm Monitoring and Thermal Defect Localization from UAV Data*).
   - **03 Tên đề tài riêng (03 Quyển thuyết minh 7 chương cá nhân):**
     - **SV1 (Phạm Hồng Thái):** *Phát hiện tấm pin xoay hướng và tái cấu trúc tô-pô lưới bản sao số vùng biến dạng đường ghép trên ảnh trực giao UAV.*
     - **SV2 (Lã Minh Khánh):** *Chẩn đoán khuyết tật nhiệt theo chuẩn IEC TS 62446-3 và định vị cấp tấm pin từ cặp ảnh UAV đa cảm biến.*
     - **SV3 (Nguyễn Hải Cường):** *Phân tích thiết kế và xây dựng nền tảng bản sao số hiệu năng cao quản lý, giám sát khuyết tật nhà máy điện mặt trời.*
2. **Các dữ liệu ban đầu và tài liệu chính:**
   - Bộ cơ sở dữ liệu bản đồ số `.gpkg` và ảnh trực giao `.tif` của 04 nhà máy điện mặt trời tại Ninh Thuận (Thuận Nam 19, BIM 2, Thuận Nam Đức Long, Thiên Tân 1.2) cùng dữ liệu bay khảo sát thực tế ở các độ cao `87m`, `42m`, `35m`, `31m` (cặp ảnh lẻ RGB `_W.JPG` và ảnh nhiệt bức xạ 16-bit R-JPEG `_T.JPG`).
3. **Nội dung các phần thuyết minh và tính toán (Phân chia cân bằng `33% – 33% – 34%` cho 03 thành viên):**
   - **Phần chung (Cả 03 thành viên phối hợp — 07 nhóm việc làm chung):** (1) Khảo sát nghiệp vụ O&M nhà máy điện mặt trời theo chuẩn IEC TS 62446-3, xác định bài toán Đầu vào – Đầu ra và chốt `Mẫu ĐATN-01`; (2) Gom dữ liệu tiền sơ khai 4 nhà máy và ký Hợp đồng Giao tiếp Liên Module (`DATA_CONTRACT.md`); (3) Tích hợp sớm Mock End-to-End 10 cặp ảnh mẫu ở cuối Tuần 3; (4) Gia cố tính đúng đắn dữ liệu/hiệu năng (`Pre-M2 Hardening` đầu Tuần 6), kết xuất PDF `Typst` thật và chạy thực nghiệm toàn trình `REAL_AI` trên 4 trang trại nghiệm thu Mốc M1/M2; (5) Đầu Tuần 7 thống nhất tài sản học thuật chung (`Hình 1.1` khoanh ranh giới cá nhân, bảng ký hiệu/chữ viết tắt), đóng gói `docker-compose.yml` chạy 1 lệnh (có cổng `NGINX Single-Origin Reverse Proxy`) và triển khai thực tế lên `VPS (.id.vn + Cloudflare Origin CA SSL)` kết hợp lưu trữ bản đồ `.pmtiles` trên `Cloudflare R2` & `CI/CD ghcr.io`; (6) Kiểm thử chéo liên module, kiểm tra chống trùng lặp văn bản 03 quyển riêng, tổng hợp Nhật ký họp nhóm `Mẫu ĐATN-02` và luyện tập phản biện ở Tuần 8; (7) Thiết kế 01 bộ Slide bảo vệ chung ở Tuần 9 (Slide 1–6 chỉ nêu Bài toán, Đầu vào, Đầu ra; kèm mã QR trải nghiệm trực tiếp `.id.vn`, Local Docker 60 FPS & video Demo dự phòng) và nộp hồ sơ tổng hợp.
   - **Sinh viên 1 (Module 1 – 33%):** Khai thác bộ tệp `.gpkg` của 4 trang trại, xây dựng thuật toán nội suy vùng tấm pin bị méo theo hệ trục nội tại PCA khóa hướng từng hàng; huấn luyện mô hình AI 1 (Ortho-OBB Detector) bắt vùng pin méo trên bản đồ trực giao chính; xây dựng thư viện chỉ mục không gian dùng chung `spatial_grid_index` (R-Tree/KD-Tree, trích xuất điểm neo biên hai đầu dải bay `get_block_string_boundary_landmarks`, nắn lưới tô-pô `Topological Snapping`, mạng lò xo đàn hồi `Elastic Mass-Spring`) và xuất bản đồ nền `XYZ WebP Raster Tiles` (`--exclude -z 15-21`) / `PMTiles`.
   - **Sinh viên 2 (Module 2 – 33%):** Chia tập dữ liệu ảnh lẻ RGB và ảnh nhiệt theo dải không gian cách ly `15m`; tích hợp `DJI Thermal SDK (dirp)` giải mã nhiệt độ bức xạ 16-bit (đủ 4 tham số với `emissivity = 0.85`, `d <= 25m`), phân hạng `CoA 2 / CoA 3` (với `CoA 1 = Normal`), phân tích ngưỡng GSD nhiệt $5 \times 5\text{ px/cell}$ và chuẩn hóa $\Delta T_{\text{norm}}$ theo IEC TS 62446-3; huấn luyện mô hình AI 2A (nhận diện tấm pin ảnh lẻ) và AI 2B (phát hiện 4 lớp lỗi nhiệt); khử méo ống kính `DewarpData` (`cx_opencv = W/2 + cx_dewarp`, `cv2.undistortPoints(..., P=K)`), ghép cặp RGB–Nhiệt đa độ cao, thực hiện phép chiếu `8-DoF DLT Homography` (nội suy song phương hai đầu dải bay `Bidirectional Strip Anchoring` với `4-DoF/6-DoF` liên khung + chuẩn hóa Hartley) kết hợp thuật toán `Hungarian Hai Ngưỡng` và gom cụm khử trùng lặp đa góc nhìn (`Multi-View Deduplication`) để định vị lỗi vào đúng `module_id`.
   - **Sinh viên 3 (Module 3 – 34%):** Phân tích và thiết kế hệ thống theo chuẩn 6 bước PTTKHT; thiết kế cơ sở dữ liệu không gian PostgreSQL/PostGIS 7 bảng có chỉ mục R-Tree, Trigger đồng bộ trạng thái kiểm tra `MAX(flight_date)` và hàm truy vấn Vector Tiles động `ST_AsMVT` (`mvt_id`, `mvt_id_prop`, `margin`); xây dựng phần mềm Bản sao số kiến trúc **100% Full-Stack Rust** gồm Backend hiệu năng cao (`Axum` + `SQLx` + `Redis Queue` + xuất báo cáo PDF bằng `Typst` trong `spawn_blocking`) và giao diện WebAssembly 60 FPS (`Leptos CSR/WASM` dùng chung `solar_shared` + cầu nối `wasm-bindgen` điều khiển `MapLibre GL JS WebGL`).
4. **Các bản vẽ và sản phẩm phần mềm cần nộp:**
   - **03 Quyển báo cáo thuyết minh ĐATN 7 chương viết riêng** ($\le 150$ trang A4/quyển, kèm `Phụ lục C` khai báo sử dụng AI thang 0–4 và `Phụ lục D` `Mẫu ĐATN-02`) + **01 bộ Slide bảo vệ chung** (Slide 1–6 chỉ nêu Bài toán, Đầu vào và Đầu ra) + bộ bản vẽ 6 bước PTTKHT và lưu đồ thuật toán AI / Ánh xạ không gian.
   - Bộ trọng số các mô hình AI (`.pt`, `.onnx` tối ưu CPU/GPU), thư viện `spatial_grid_index`, bộ tệp `.gpkg`/`.pmtiles` của 4 nhà máy và phần mềm Web Quản trị Bản sao số hoàn chỉnh.
5. **Ngày giao nhiệm vụ:** `16/11/2026` — **Ngày hoàn thành nộp báo cáo:** `17/01/2027`.
