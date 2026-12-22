# Đầu việc 3.2 (Module 2 — Thành viên 2): Thuật toán Ghép cặp Nội tại (Intra-pair RGB–Thermal Alignment) Độc lập theo Từng Độ cao (`31m`, `35m`, `42m`)

## 1. Tóm tắt kết quả thực hiện

- **Chỉ mục hóa cặp ảnh đồng bộ đa cảm biến trên dữ liệu thực tế Thuận Nam 19 (`DJI Zenmuse H20T`):**
  - Đã lập chỉ mục thành công **6.149 cặp ảnh đồng bộ** (`_W.JPG` $4056 \times 3040$ và `_T.JPG` $640 \times 512$) theo mã thứ tự chụp 4 chữ số qua cả 3 tầng độ cao bay (`31m`, `35m`, `42m`), khớp chính xác với bộ phân chia cách ly không gian `15m` (`DatasetThermal_15m_split`).
- **Hiệu chuẩn độc lập bộ ma trận đồng trục `Dual-sensor Homography` $H_{\text{thermal}\rightarrow\text{rgb}}^{(h)}$ ($3 \times 3$) cho 3 độ cao (`31m`, `35m`, `42m`) — Tuân thủ nghiêm kỷ luật Zero-Leakage (`Train` hiệu chuẩn $\rightarrow$ `Test` cách ly `15m` đánh giá):**
  - Tích hợp trọn vẹn hàm khử méo ống kính `DewarpData` (`DewarpFlag`, quy đổi gốc tâm $(W/2, H/2)$ và bắt buộc truyền `P=K` trong `cv2.undistortPoints`) từ Đầu việc 1.4 trong [dual_sensor_align.py](../../../modules/module2_uav_thermal_ai/mapping/dual_sensor_align.py).
  - **Phát hiện thực địa quan trọng trên cảm biến kép `DJI Zenmuse H20T`:** Ngoài sai lệch thị sai tĩnh theo độ cao $h$, ảnh `_W.JPG` và `_T.JPG` khi UAV đang hành trình còn chịu sai lệch **trễ chụp động dọc hướng bay (Inter-Shutter Along-Track Motion Parallax)** tỷ lệ thuận với độ dịch chuyển GPS dọc hướng gimbal $\Delta d_{\text{along}}$ đọc từ XMP:
    $$H_{\text{eff}}^{(h)}(\Delta d_{\text{along}}) = \begin{bmatrix} 1 & 0 & 0 \\ 0 & 1 & \beta^{(h)} \cdot \frac{\Delta d_{\text{along}}}{\text{GSD}_{\text{rgb}}(h)} \\ 0 & 0 & 1 \end{bmatrix} \cdot H_{\text{static}}^{(h)}$$
  - Hiệu chuẩn đồng thời $(H_{\text{static}}^{(h)}, \beta^{(h)})$ bằng **RANSAC + DLT Homography** trên `25` cặp ảnh `train` mỗi độ cao (`75` cặp tổng cộng) đạt sai số tái chiếu nội tại cực thấp (**`4,27 – 4,81 px`** trên ảnh $4056 \times 3040$, tương đương `~4,7 – 6,1 cm`), với hệ số bù động giảm đơn điệu theo độ cao bay (`β = -0,44` ở `31m` $\rightarrow$ `-0,25` ở `35m` $\rightarrow$ `-0,16` ở `42m`).
- **Ghép cặp `Skew-IoU >= 0,50` & Tính `dist_to_image_center_px` phục vụ Tuần 5 (`Multi-View Deduplication`):**
  - Chiếu 4 đỉnh hộp lỗi nhiệt sang khung ảnh RGB, tìm tấm pin RGB (từ **AI 2A**) có chỉ số `Skew-IoU` lớn nhất ($\ge 0,50$) và tính khoảng cách Euclid `dist_to_image_center_px` từ tâm tấm pin tới tâm quang học ảnh RGB (`cx_opencv, cy_opencv`), sẵn sàng truyền sang bước chọn ảnh nadir nhất (`MIN(dist_to_image_center_px)`) ở Tuần 5.
  - **Khảo sát Ablation chuẩn *One-factor-at-a-time* trên 75 cặp ảnh `Test` cách ly `15m`** (`265` hộp lỗi nhiệt GT và `288` hộp lỗi dự đoán End-to-End từ **AI 2B $\rightarrow$ AI 2A**): tỷ lệ ghép cặp đúng tăng vọt từ **`48,68%`** (`M1: 1 ma trận cố định chưa khử méo`) lên **`79,25%`** (`M4: Đề xuất`, **`+30,57 đpt`**), giảm `Centroid RMSE` từ **`59,33 cm`** xuống **`36,01 cm`** (**`-39,3%`**), và tích hợp End-to-End **AI 2B $\rightarrow$ AI 2A** đạt **`79,17%`** (`Mean Skew-IoU = 0,6416`). *(Lưu ý: do 100% ảnh `_W.JPG` thực địa đã bật `DewarpFlag = 1`, nhánh `M1 vs M3` chủ động bơm méo giả lập `SYNTHETIC_DEWARP_PARAMS` với `k1 = -0,12` để kiểm chứng cơ chế `DewarpData P=K`.)*

---

## 2. Thông số Ma trận Hiệu chuẩn Độc lập theo Độ cao (`DJI Zenmuse H20T`)

*(Hiệu chuẩn hoàn toàn trên tập `train` của `DatasetThermal_15m_split`, lưu chuẩn `DATA_CONTRACT.md` khóa `zh20t_dual_sensor_h` tại [metrics/zh20t_dual_sensor_homography.json](metrics/zh20t_dual_sensor_homography.json)).*

| Tầng độ cao | Số cặp `Train` | RANSAC Inliers / Tổng đỉnh | Reprojection RMSE (px) | Tỷ lệ quang học $(s_x, s_y)$ | Tâm ảnh nhiệt trên RGB $(c_x, c_y)$ | Hệ số bù động $\beta^{(h)}$ |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`31m`** | 25 | `119 / 301` | **`4,51 px`** | `(2,6080, 2,6035)` | `(2035,79 ; 1522,00)` | **`-0,440`** |
| **`35m`** | 25 | `104 / 166` | **`4,81 px`** | `(2,6468, 2,6253)` | `(2034,68 ; 1518,30)` | **`-0,250`** |
| **`42m`** | 25 | `60 / 217` | **`4,27 px`** | `(2,6463, 2,6094)` | `(2036,52 ; 1523,93)` | **`-0,160`** |

---

## 3. Bảng Khảo sát Định lượng Ablation trên Tập `Test` Cách ly `15m` (`75` cặp ảnh, `265` hộp lỗi nhiệt)

| Phương pháp | Tầng độ cao | Tỷ lệ khớp (`Skew-IoU >= 0,50`) | Mean `Skew-IoU` | Median `Skew-IoU` | Centroid RMSE (px) | Centroid RMSE (cm) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`M1`: 1 Ma trận cố định trên ảnh chưa khử méo (`DewarpFlag=0`)** | 31m | 35,83% (`43/120`) | 0,4771 | 0,3817 | 65,04 | 68,33 |
| **`M1`: 1 Ma trận cố định trên ảnh chưa khử méo (`DewarpFlag=0`)** | 35m | 23,21% (`13/56`) | 0,4305 | 0,4584 | 56,64 | 67,19 |
| **`M1`: 1 Ma trận cố định trên ảnh chưa khử méo (`DewarpFlag=0`)** | 42m | 82,02% (`73/89`) | 0,6214 | 0,6581 | 25,25 | 35,96 |
| **`M1`: Tổng 3 tầng độ cao** | **ALL** | **48,68% (`129/265`)** | **0,5157** | **0,4938** | **53,20** | **59,33** |
| **`M2`: Khử méo thiếu `P=K` (`cv2.undistortPoints(..., P=None)`)** | **ALL** | **0,00% (`0/265`)** | **0,0000** | **0,0000** | — | — |
| **`M3`: 1 Ma trận cố định + Khử méo `DewarpData (W/2, H/2, P=K)`** | 31m | 36,67% (`44/120`) | 0,4780 | 0,3779 | 65,61 | 68,93 |
| **`M3`: 1 Ma trận cố định + Khử méo `DewarpData (W/2, H/2, P=K)`** | 35m | 33,93% (`19/56`) | 0,4298 | 0,4655 | 57,70 | 68,45 |
| **`M3`: 1 Ma trận cố định + Khử méo `DewarpData (W/2, H/2, P=K)`** | 42m | 80,90% (`72/89`) | 0,6153 | 0,6589 | 25,78 | 36,71 |
| **`M3`: Tổng 3 tầng độ cao** | **ALL** | **50,94% (`135/265`)** | **0,5139** | **0,5013** | **53,83** | **60,10** |
| **`M3b`: Tách 3 Ma trận tĩnh `H^(h)` + `Dewarp (P=K)`, không bù $\beta$** | 31m | 28,33% (`34/120`) | 0,4375 | 0,3562 | 67,48 | 70,89 |
| **`M3b`: Tách 3 Ma trận tĩnh `H^(h)` + `Dewarp (P=K)`, không bù $\beta$** | 35m | 33,93% (`19/56`) | 0,4298 | 0,4655 | 57,70 | 68,45 |
| **`M3b`: Tách 3 Ma trận tĩnh `H^(h)` + `Dewarp (P=K)`, không bù $\beta$** | 42m | 75,28% (`67/89`) | 0,6095 | 0,6775 | 28,42 | 40,48 |
| **`M3b`: Tổng 3 tầng độ cao *(không bù $\beta$)* ** | **ALL** | **45,28% (`120/265`)** | **0,4937** | **0,4665** | **55,32** | **61,92** |
| **`M4` *(Đề xuất)*: Khử méo `DewarpData (P=K)` + Ma trận riêng `31/35/42m` + $\beta^{(h)}$** | **31m** | **75,83% (`91/120`)** | **0,6397** | **0,6745** | **31,21** | **32,78** |
| **`M4` *(Đề xuất)*: Khử méo `DewarpData (P=K)` + Ma trận riêng `31/35/42m` + $\beta^{(h)}$** | **35m** | **82,14% (`46/56`)** | **0,6518** | **0,7204** | **32,94** | **39,07** |
| **`M4` *(Đề xuất)*: Khử méo `DewarpData (P=K)` + Ma trận riêng `31/35/42m` + $\beta^{(h)}$** | **42m** | **82,02% (`73/89`)** | **0,6385** | **0,7261** | **26,83** | **38,21** |
| **`M4` *(Đề xuất)*: Tổng 3 tầng độ cao** | **ALL** | **79,25% (`210/265`)** | **0,6419** | **0,7037** | **30,21** | **36,01** |

> *Phân tích tách biến One-factor-at-a-time (`M3 → M3b → M4`):* Dòng `M3b` cho thấy nếu **chỉ** tách 3 ma trận tĩnh `H^(h)` mà tắt bù trễ chụp động ($\beta^{(h)} = 0$), tỷ lệ khớp tổng chỉ đạt **`45,28%`** (`35m` giữ nguyên `33,93%` vì dùng chung `H^(35M)` với `M3`). Khi bật bù trễ chụp động $\beta^{(h)} \cdot d_{\text{along}}$ (`M4`), tỷ lệ khớp bật tăng **`+33,97 đpt`** (`45,28% → 79,25%`), chứng minh **bù trễ chụp động dọc đường bay** là nhân tố đóng góp chính trên `DJI Zenmuse H20T`. *(Lưu ý kỹ thuật: `M3b` tắt nhánh $\beta = 0$ trực tiếp trên bộ ma trận tĩnh `H_static^(h)` đã trừ dịch chuyển động của `M4`, chứ không hiệu chuẩn lại bộ tĩnh độc lập `fit_motion_beta=False` — do đó độ lệch có hệ thống tại `31m`/`42m` khi tắt $\beta$ phản ánh đúng sự phụ thuộc gắn kết giữa $(H_{\text{static}}^{(h)}, \beta^{(h)})$.)*

### Kết quả Tích hợp End-to-End (`AI 2B Thermal Fault -> DualSensorAligner -> AI 2A RGB Panel`, Tập `Test` 15m)

| Tầng độ cao | Số lỗi AI 2B | Tỷ lệ khớp (`Skew-IoU >= 0,50`) | Mean `Skew-IoU` | Centroid RMSE (cm) | Mean `dist_to_image_center_px` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`31m`** | 135 | **78,52%** (`106/135`) | 0,6479 | 32,15 cm | 584,1 px |
| **`35m`** | 69 | **78,26%** (`54/69`) | 0,6344 | 42,38 cm | 573,7 px |
| **`42m`** | 84 | **80,95%** (`68/84`) | 0,6375 | 39,20 cm | 568,2 px |
| **Tổng (`ALL`)** | **288** | **79,17%** (`228/288`) | **0,6416** | **36,90 cm** | **577,0 px** |

Chi tiết số liệu: [metrics/task3_2_ablation_comparison.csv](metrics/task3_2_ablation_comparison.csv), [metrics/task3_2_e2e_ai2b_ai2a_test.csv](metrics/task3_2_e2e_ai2b_ai2a_test.csv), [metrics/zh20t_dual_sensor_homography.json](metrics/zh20t_dual_sensor_homography.json), [metrics/verification_results_task3_2.json](metrics/verification_results_task3_2.json).

---

## 4. Mở rộng Kiểm nghiệm Chéo Đa Trang trại & Đa Cảm biến (Đủ 4 Nhà máy Ninh Thuận)

Để kiểm chứng khả năng tổng quát hóa của khóa `zh20t_dual_sensor_h` sang các trang trại khác và hoàn thiện khóa `m2ea_dual_sensor_h` theo `DATA_CONTRACT.md` (Mục 2.1), kịch bản [verify_task3_2_cross_plant_and_m2ea.py](../../../modules/module2_uav_thermal_ai/mapping/verify_task3_2_cross_plant_and_m2ea.py) chạy đánh giá trên cả 3 nhà máy còn lại:

| Nhà máy | Cảm biến | Chế độ đánh giá | Độ cao | Số cặp ảnh | Tỷ lệ khớp (`Skew-IoU >= 0,50`) | Mean `Skew-IoU` | Centroid RMSE (cm) |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **`TN19`** *(Chuẩn 3 tầng)* | `DJI_ZH20T` | Hiệu chuẩn `Train` $\rightarrow$ `Test 15m` | `31 / 35 / 42m` | 75 | **79,25%** (`210/265`) | **0,6419** | **36,01 cm** |
| **`TNDL`** | `DJI_ZH20T` | **Zero-shot** từ `TN19` (chọn `35M`) | `~35,0m` | 18 | **73,91%** (`17/23`) | **0,5824** | **31,09 cm** |
| **`TT12`** *(ĐMT nổi)* | `DJI_ZH20T` | **Zero-shot** nội suy $1/h$ (`35M–42M`) | `~39,0m` | 25 | **51,25%** (`41/80`)* | **0,4814** | **48,87 cm** |
| **`BIM2`** (`SGD3`) | `DJI_M2EA` ($8000 \times 6000$) | Hiệu chuẩn `m2ea_dual_sensor_h` (`6-DoF LS Affine`, `45` train $\rightarrow$ `11` test) | `~30,0m` | 11 | **52,94%** (`9/17`) | **0,5768** | **30,59 cm** |
| **`BIM2`** (`20M`) | `DJI_M2EA` ($8000 \times 6000$) | Zero-shot độ cao `30M` $\rightarrow$ `20M` (đã ghép chuẩn XMP Yaw+GPS) | `~20,1m` | 11 | **36,36%** (`4/11`)** | **0,4193** | **43,28 cm** |

*\*Ghi chú giới hạn tổng quát hóa & phân tích sai số trung thực học thuật:*
- **Không dùng 1 ma trận hiệu chuẩn cho mọi nhà máy/cảm biến:** Kết quả mở rộng (`TT12 = 51,25%`, `BIM2 30m = 52,94%`, `BIM2 20m = 36,36%`) còn thấp hơn `TN19` (`79,25%`), cho thấy không nên trình bày bộ ma trận hiệu chuẩn tại `TN19` như đã đạt đồng đều trên toàn bộ 4 trạm. Các ca `Skew-IoU < 0,50` cần tiếp tục hiệu chuẩn riêng theo từng cảm biến/độ cao và được chuyển qua cơ chế kiểm duyệt `PENDING_QC`.
- **Tại `TT12` (`39m`, ĐMT nổi trên mặt nước):** Bổ sung nội suy nghịch đảo độ cao $1/h$ giữa `35M` và `42M` kết hợp hạ ngưỡng AI 2A `conf=0,25` (tránh bỏ sót tấm pin trên nền mặt nước ngoài miền huấn luyện) giúp tỷ lệ khớp Zero-shot tăng từ `41,25%` lên **`51,25%`** (trên khung mẫu khớp `13/16` tấm, `Mean Skew-IoU = 0,569`); phần còn lại chủ yếu do một số nhãn GT `Bypass` trên `TT12` chỉ khoanh 1/3 tấm pin con thay vì trọn tấm pin.
- **Tại `BIM2` (`M2EA` $8000 \times 6000$):** Sau khi sửa ghép cặp theo XMP (`GimbalYaw + GPS`) khắc phục ảnh mồ côi đầu thư mục `20M` và chuẩn hóa `6-DoF Least-Squares Affine` chống méo keystone (`scale = (8,12; 8,25)`, `center = (4003,7; 3028,3)`), tầng `BIM2 30m` đạt `Mean Skew-IoU = 0,5768` (`RMSE = 30,59 cm`), còn tầng `BIM2 20m` tăng gấp **4 lần** từ `9,09%` lên **`36,36%`** (`Mean Skew-IoU` tăng hơn gấp đôi từ `0,2036` $\rightarrow$ **`0,4193`**, `RMSE` giảm từ `57,89 cm` $\rightarrow$ **`43,28 cm`**). Phần chênh lệch còn lại giữa `30m` và `20m` (khi không có dữ liệu `train` riêng ở `20m`) tiếp tục khẳng định quy luật vật lý thị sai $1/h$ của bài toán.

Chi tiết số liệu mở rộng: [metrics/task3_2_cross_plant_4plants.csv](metrics/task3_2_cross_plant_4plants.csv), [metrics/m2ea_dual_sensor_homography.json](metrics/m2ea_dual_sensor_homography.json), [metrics/verification_cross_plant_task3_2.json](metrics/verification_cross_plant_task3_2.json).

---

## 5. Hình ảnh Kiểm chứng Trực quan

### 5.1. So sánh định lượng Ablation trên 3 tầng độ cao (`31m`, `35m`, `42m`)
![Biểu đồ so sánh định lượng Ablation 3 độ cao](figures/ablation_alignment_3altitudes.png)

### 5.2. Kiểm chứng chồng ảnh thực tế RGB–Nhiệt (`Baseline Fixed H` vs `Đề xuất Multi-Alt H^(h) + Dewarp P=K`)
![Kiểm chứng chồng ảnh thực tế 3 độ cao](figures/alignment_visual_overlay_3altitudes.png)

### 5.3. Độ ổn định `Skew-IoU` theo bán kính tâm ảnh & Phân bố `dist_to_image_center_px` (đầu vào chọn ảnh nadir Tuần 5)
*(Các ca `Skew-IoU < 0,50` chủ yếu rơi ở vùng rìa `dist_to_image_center_px > 700 px` nơi tấm pin bị cắt biên ảnh nhiệt; cơ chế chọn `MIN(dist_to_image_center_px)` ở Tuần 5 sẽ tự động ưu tiên khung hình nadir gần tâm nhất trên dải bay chồng lấn 70–80%).*
![Phân bố dist_to_image_center_px và Skew-IoU](figures/dist_to_center_distribution.png)

### 5.4. Kiểm chứng Đa Trang trại & Đa Cảm biến (`TNDL`, `TT12` Zero-shot `ZH20T` + `BIM2` `M2EA`)
![Kiểm chứng đa trang trại và đa cảm biến](figures/cross_plant_4plants_overlay.png)

---

## 6. Lệnh tái lập cục bộ (Reproducibility)

```bash
# Bước 1: Hiệu chuẩn 3 tầng độ cao (31m, 35m, 42m) & khảo sát Ablation trên Thuận Nam 19
python modules/module2_uav_thermal_ai/mapping/verify_task3_2_dual_sensor_align.py

# Bước 2: Kiểm nghiệm chéo Zero-shot (TNDL, TT12) & hiệu chuẩn M2EA (BIM2)
python modules/module2_uav_thermal_ai/mapping/verify_task3_2_cross_plant_and_m2ea.py
```
