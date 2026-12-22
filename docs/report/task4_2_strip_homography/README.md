# BÁO CÁO KẾT QUẢ THỰC NGHIỆM ĐẦU VIỆC 4.2 (MODULE 2 — THÀNH VIÊN 2)

## Thuật toán Chiếu Tọa độ Không gian `8-DoF DLT Homography` theo Quy trình 3 Bước (`Bidirectional Strip Anchoring` + `Visual SIFT 4-DoF` Liên khung + `Negative-Space Occupancy` + Chuẩn hóa `Hartley` + `Mass-Spring`)

- **Mã đầu việc:** Đầu việc `4.2` — Tuần 4 (Đồng bộ Đặc tả V6.2, Kế hoạch phân công 9 tuần, Phương pháp luận & `DATA_CONTRACT.md` V6.1).
- **Mã nguồn triển khai:**
  - Thuật toán lõi 3 bước (`Visual SIFT Step 2` + `Negative-Space Occupancy` + `Label-Free QC Gates`): [strip_homography.py](../../../modules/module2_uav_thermal_ai/mapping/strip_homography.py)
  - Kịch bản kiểm định định lượng trên 4 nhà máy thực tế: [verify_task4_2_strip_homography.py](../../../modules/module2_uav_thermal_ai/mapping/verify_task4_2_strip_homography.py)
  - Bộ kiểm thử đơn vị & hợp đồng API (`6/6 PASSED`): [test_strip_homography.py](../../../modules/module2_uav_thermal_ai/mapping/test_strip_homography.py)
  - Khai báo phụ thuộc tùy chọn `[ai]` cho `WORKER_MODE=REAL_AI`: [pyproject.toml](../../../modules/module2_uav_thermal_ai/pyproject.toml) (cùng [check_sync_artifacts.py](../../../infra/check_sync_artifacts.py) đạt `[READY 100%]`).
- **Tệp số liệu gốc đã lưu:**
  - [task4_2_ablation_5methods_4plants.csv](metrics/task4_2_ablation_5methods_4plants.csv)
  - [task4_2_hartley_and_rth_audit.csv](metrics/task4_2_hartley_and_rth_audit.csv)
  - [verification_results_task4_2.json](metrics/verification_results_task4_2.json)

---

## 1. Tóm tắt Kiến trúc Quy trình 3 Bước & Nâng cấp Chống Trượt Hàng/Cột Thực địa

1. **Bước 1 — Khóa cứng Hai đầu Dải bay (`Bidirectional Boundary-Anchored Ends`):**
   - Khởi tạo phép chiếu Pinhole từ EXIF/XMP (`gps_x_utm`, `gps_y_utm`, `lrf_target_distance_m` / `recorded_agl_m`, `gimbal_yaw`, `DewarpFlag`), hiệu chuẩn tự động tỷ lệ theo bước lưới thực tế từng nhà máy (`TN19`, `TNDL`, `TT12`, `BIM2`).
   - Truy vấn `spatial_grid_index.get_block_string_boundary_landmarks()` để khóa cứng hai đầu dải bay ($t_{\text{start}}, t_{\text{end}}$) và các khe hành lang giữa dải (`AISLE_GAP_EDGE`), đồng thuận vector lever-arm toàn dải nhằm triệt tiêu lệch datum/gimbal pitch (`~3–4 m`).
2. **Bước 2 — Truyền `Visual SIFT 4-DoF Similarity / 6-DoF Affine` Liên khung, Nội suy Song phương & Kẹp tâm RTK:**
   - Ưu tiên khớp đặc trưng thị giác trực tiếp trên cặp ảnh RGB gốc `_W.JPG` (`SIFT + Lowe Ratio 0,78 + T0 Spatial Gating + RANSAC 4-DoF`, lưu đệm đặc trưng và cặp khớp để chạy nhanh): khóa cửa sổ chặt `< 0,48 × px_step` cho cặp ảnh có RTK Fix (ngăn nhảy cột tuần hoàn) và cửa sổ rộng `≥ 20 inliers` cho ảnh non-RTK (`BIM2 M2EA`); tự động dự phòng về khớp đám mây tâm OBB khi ảnh tổng hợp/thiếu ảnh gốc.
   - Nội suy song phương tâm ảnh và Jacobian $2\times 2$ theo trọng số $w_t = \frac{a_R - t}{a_R - a_L}$; kẹp tâm chặt `±10 cm` khi `UNIDIRECTIONAL_RTK_CLAMPED` (RTH) và hàng rào an toàn `±45 cm` khi `BIDIRECTIONAL` (tránh để sai số lever-arm động do gió/gimbal kéo lệch quỹ đạo thị giác).
   - Tự động gắn cờ `qc_flag_pending = True` (`PENDING_QC`) khi đứt dải RTH (`rtk_fix_flag != 50` hoặc độ lệch tích lũy $> 35\text{ cm}$).
3. **Bước 3 — Hậu xử lý sạch OBB AI 2A + Khóa lưới Không gian Âm (`Negative-Space Occupancy`) + `Hartley 8-DoF DLT` + `Mass-Spring`:**
   - **Làm sạch OBB đầu vào (`filter_clean_panel_obbs`):** Lọc diện tích `[0,58×–1,55×]` trung vị, lọc đồng thuận góc định hướng `±15°` và khử hộp trùng `Center-Distance NMS`.
   - **Khóa lưới Không gian Âm (`_refine_lattice_negative_space_shift`):** Tự động phân định trục vuông góc hướng bay (**Cross-Track** — có lối đi hành lang phân tách) và trục dọc hướng bay (**Along-Track** — cột lặp tuần hoàn) từ vector hành trình bay; căn pha nội ô bất đẳng hướng theo hình chữ nhật `(du, dv)` và duyệt bước dịch nguyên tối thiểu hóa `Aisle-Intrusion Rate + GPKG Hole Rate`, triệt tiêu lỗi trượt $\pm 1$ hàng ngang trên nhà máy bước hẹp (`TN19`, `dv = 0,96 m`).
   - **Chuẩn hóa Hartley + RANSAC + LM & Làm mịn `Mass-Spring`:** Áp dụng *Hartley Isotropic Scaling* giảm $\kappa_8(A)$ hơn $10^{11}$ lần, giải SVD/RANSAC/LM và dịch gốc cục bộ trước khi gọi `grid_index.mass_spring_refine()`.
   - **03 Cổng Kiểm định Không cần Nhãn (`Label-Free Production QC Gates`):** (i) `Aisle-Intrusion Rate > 8%` $\rightarrow$ tự động ép `PENDING_QC`; (ii) `GPKG Interior Hole Rate`; và (iii) `Cross-Frame Module-ID Consensus`.

---

## 2. Thiết lập Thực nghiệm Kiểm chứng trên 4 Nhà máy Ninh Thuận

- **Quy mô thực nghiệm:** `06` dải bay liên tiếp thực tế (`120` khung ảnh RGB gốc `_W.JPG`, **10.313 Điểm kiểm tra giữ lại nội khung — 30% Hold-out Intra-frame Geometric Check Points (ICPs)** bị cách ly hoàn toàn khỏi tập 70% Control Points giải `Affine / Hartley 8-DoF DLT`), phủ đủ `04` nhà máy, `02` dòng cảm biến (`DJI_ZH20T` có RTK Fix và `DJI_M2EA` non-RTK) và `03` tầng độ cao (`31m`, `35m`, `42m` trên `TN19`; `34m` `TNDL`; `39m / LRF 35m` `TT12`; `30m` `BIM2`).
- **Biên giới phương pháp luận của `30% ICPs`:** Tập `10.313` điểm kiểm tra nội khung (`70/30` split) được trích sau bước lọc tham chiếu ban đầu của `project_strip()` (chỉ giữ các điểm đã khớp candidate `.gpkg` với `IoU ≥ 0,55`). Do đó, kết quả này đo chuẩn xác độ chính xác tái chiếu hình học nội khung, độ ổn định nghiệm Hartley SVD và mức độ chống *Perspective Scale Drift*, nhưng **chưa phải tập ground truth độc lập theo nghĩa mạnh** (cần kiểm chứng lại ở Tuần 5 trên ground truth tạo độc lập trước khi chạy projector); kiểm định chống trượt hàng/cột **0% tự quy chiếu** được thực hiện song song qua bộ chỉ số Không gian Âm (`Aisle-Intrusion`, `GPKG Hole`, `CF-ID Agreement`) ở Mục 4 và Bộ Hạt giống Vàng `UAV ↔ Orthomosaic` tại Đầu việc `5.2`.
- **Tất cả 6/6 dải bay** đều tự động phát hiện và khóa cứng thành công ở chế độ **`BIDIRECTIONAL`** (`3–5` khung neo/dải).

---

## 3. Kết quả Định lượng Đối chứng 5 Phương pháp (10.313 Independent Check Points)

### 3.1. Bảng Tổng hợp Toàn cục trên Cả 4 Nhà máy (`ALL_4PLANTS`, `N_ICP = 10.313`)

| Phương pháp | RMSE_X (cm) | RMSE_Y (cm) | RMSE_2D (cm) | MAE_2D (cm) | Median (cm) | P95 (cm) | e_max (cm) | Mean IoU | Aliasing ≥52,4 cm (%) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **M1 — GPS/RTK thô (`Pinhole EXIF`)** | 243,66 | 298,60 | 385,40 | 373,53 | 380,65 | 522,35 | 754,42 | 0,0033 | 99,78% |
| **M3 — 8-DoF Nối chuỗi đơn hướng** | 3.465,78 | 299,94 | 3.478,74 | 1.676,05 | 452,39 | 6.546,05 | 21.590,78 | 0,0704 | 92,70% |
| **M2 — 6-DoF Affine cục bộ** | 75,95 | 96,71 | 122,96 | 60,37 | 31,43 | 203,34 | 2.629,18 | 0,4717 | 37,37% |
| **M4 — Bidirectional + SIFT + Neg-Space + Hartley 8-DoF** | 16,02 | 20,80 | 26,25 | 15,29 | 10,89 | 31,77 | 223,98 | 0,7403 | **2,72%** |
| **M5 — Đề xuất (M4 + Mass-Spring)** | **15,96** | **20,28** | **25,81** | **14,71** | **10,30** | **30,83** | **220,67** | **0,7473** | **2,72%** |

> **Nhận xét then chốt:**
> - **M5 Đề xuất** giảm **`93,30%` `RMSE_2D`** so với GPS/RTK thô (`M1`), giảm **`99,26%`** so với nối chuỗi 8-DoF đơn hướng (`M3`) và giảm **`79,01%`** so với `6-DoF Affine` cục bộ (`M2`).
> - Trên toàn bộ **10.313 ICPs**, M5 đạt **`Median = 10,30 cm`** (`< 12 cm`), **`P95 = 30,83 cm`** (`< 52,4 cm` nửa bước tấm), **`Mean IoU = 0,7473`** và tỷ lệ vượt ngưỡng nửa bước (`Aliasing ≥ 52,4 cm`) chỉ còn **`2,72%`**. *(Lưu ý minh bạch: số tổng hợp trên che hai ca yếu cục bộ ở Bảng 3.2 — `TT12_39M` có `P95 = 109,96 cm`, `Mean IoU = 0,6606` và `BIM2_30M` có `P95 = 94,09 cm`, đều vượt ngưỡng `P95` `45–50 cm`; hai vùng này được cổng QC đẩy duyệt tay thay vì tự động chốt).*
> - **Giới hạn chế độ suy giảm RTH (`Aux_Unidir_RTH_Clamped`):** Trên toàn bộ `10.313 ICPs`, chế độ đơn hướng RTH có `RMSE_2D = 406,35 cm` (cao hơn GPS thô `385,40 cm`; riêng `TN19_35M` đạt `709,72 cm`). Vì vậy chế độ RTH chỉ mang tính ***fail-safe* bắt buộc duyệt tay** (`117/120` khung bị gắn cờ `PENDING_QC`), **không** dùng cho gán mã tự động.

### 3.2. Kết quả Chi tiết của Phương pháp Đề xuất (`M5`) theo Từng Nhà máy & Tầng Độ cao

| Kịch bản | Nhà máy / Cảm biến | Độ cao | Neo / Mode | N_ICP | RMSE_2D (cm) | MAE_2D (cm) | Median (cm) | P95 (cm) | Mean IoU | Aliasing (%) |
| :--- | :--- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `TN19_31M` | `TN19` (`ZH20T`) | `31m` | 5 / `BIDIR` | 1.797 | **12,57** | 10,71 | **9,67** | 23,04 | **0,7740** | **0,000%** |
| `TN19_35M` | `TN19` (`ZH20T`) | `35m` | 3 / `BIDIR` | 2.146 | 22,07 | 16,15 | 12,38 | 43,09 | 0,7144 | 3,448% |
| `TN19_42M` | `TN19` (`ZH20T`) | `42m` | 5 / `BIDIR` | 2.909 | **12,28** | 10,48 | **9,25** | 22,61 | **0,7718** | **0,000%** |
| `TNDL_34M` | `TNDL` (`ZH20T`) | `34m` | 3 / `BIDIR` | 839 | **14,21** | 12,21 | **10,78** | 26,90 | **0,7634** | **0,000%** |
| `TT12_39M` | `TT12` (`ZH20T`) | `39m` | 4 / `BIDIR` | 823 | 41,92* | 25,64 | 12,45 | 109,96 | 0,6606 | 13,609% |
| `BIM2_30M` | `BIM2` (`M2EA`) | `30m` | 5 / `BIDIR` | 1.799 | 44,02 | 20,00 | **9,93** | 94,09 | **0,7525** | 5,225% |

*\*Ghi chú minh bạch về `TT12_39M`:* Trong `thientan_completed.gpkg` có một cụm bàn pin bị khuyết đa giác CAD ở góc trên-phải của dải bay (hiển thị rõ tại hình chồng lớp bên dưới). Cổng QC Không gian Âm đã tự động gắn cờ `PENDING_QC` cho `9/15` khung vùng này để kỹ sư kiểm duyệt thay vì tự động chốt sai mã.

---

## 4. Kiểm toán Chuẩn hóa Hartley, So sánh `4-DoF vs 6-DoF`, Chế độ Suy giảm RTH & QC Không cần Nhãn

| Kịch bản | $\kappa_8(A_{\text{raw}})$ | $\kappa_8(A_{\text{hartley}})$ | Cải thiện $\kappa_8$ | Raw SVD DLT (cm) | Hartley DLT (cm) | `Aisle-Intrusion` (%) | `GPKG Hole` (%) | `CF-ID Agree` (%) | `Closure Err` (m) | `PENDING_QC` (Bidir / RTH) | Tốc độ (ms/ảnh) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| `TN19_31M` | `4,48e+11` | **3,48** | `1,28e+11×` | 117,76 | **13,13** | **5,19%** | 12,30% | **88,79%** | 16,27 | `4 / 23` | 234,5 |
| `TN19_35M` | `3,97e+11` | **3,68** | `1,08e+11×` | 48,57 | **22,36** | 12,55% | 16,54% | **81,07%** | 15,07 | `11 / 21` | 265,7 |
| `TN19_42M` | `3,59e+11` | **3,26** | `1,10e+11×` | 76,52 | **12,94** | **1,02%** | **1,82%** | **77,46%** | 10,19 | `0 / 17` | 395,1 |
| `TNDL_34M` | `8,17e+11` | **3,37** | `2,42e+11×` | 379,35 | **15,27** | **7,02%** | 10,96% | 55,94% | 26,01 | `3 / 19` | 225,7 |
| `TT12_39M` | `5,46e+11` | **3,95** | `1,38e+11×` | 140,08 | **42,11** | 16,19% | 16,22% | 53,67% | 5,75 | `9 / 15` | 328,5 |
| `BIM2_30M` | `3,94e+11` | **2,95** | `1,34e+11×` | 132,21 | **44,63** | **0,33%** | **0,30%** | 65,02% | **2,50** | `0 / 22` | 195,0 |

- **Chuẩn hóa Hartley:** Giảm số điều kiện ma trận $\kappa_8(A)$ ổn định **`> 10^{11}` lần** trên cả 4 nhà máy; trên toàn bộ 10.313 ICPs, `Raw SVD DLT` có `RMSE_2D = 144,50 cm` (nổ số tới `3.092 cm` trên `TNDL`), còn `Hartley DLT (M4)` đạt **`26,25 cm`** (giảm **`81,83%`**).
- **Đối chứng Bước 2 (`4-DoF Similarity` vs `6-DoF Affine`):** Sai số mở mạch toàn cục của `4-DoF Similarity` là **`85,11 cm`** so với **`102,63 cm`** của `6-DoF Affine` (giảm **`17,1%`** trôi dạt hở mạch). Trên `BIM2` (non-RTK `M2EA`), `Visual SIFT 4-DoF` giúp sai số đóng vòng hở mạch trên toàn dải bay 22 ảnh giảm còn chỉ **`2,50 m`**.
- **Giới hạn đã nhận diện minh bạch & hướng khắc phục ở Đầu việc 5.2 (Tuần 5):**
  - Với các nhà máy bước cột hẹp (`TNDL`, `TT12`: `du = 1,04 m`) bay với bước lấy mẫu `stride = 2`, độ đồng thuận mã liên khung `CF-ID` hiện ở mức `53,7% – 55,9%` (so với `88,8%` trên `TN19_31M`). Trong Đầu việc `5.2`, cơ chế **Hungarian Hai Ngưỡng (`Decision Margin ≥ 0,15`) + Multi-View Consensus** sẽ tận dụng toàn bộ dải ảnh liên tiếp (`stride = 1`, overlap `80%`) để tự động chốt các ca đồng thuận cao (`AUTO_VERIFIED`) và đẩy mọi ca xung đột cột (`ID_CONFLICT`) sang giao diện duyệt `PENDING_QC` của Module 3, đồng thời kiểm định độc lập `Top-1 Exact Module-ID Accuracy (%)` trên Bộ Hạt giống Vàng (`Golden Audit Set`) / đối sánh `UAV ↔ Orthomosaic`.

---

## 5. Biểu đồ Kiểm chứng Khoa học

### Hình 1 — Diễn biến Sai số & Hiện tượng Trôi dạt Tỷ lệ Phối cảnh (`Perspective Scale Drift`) trên Dải bay 31m (`TN19_31M`)
![Perspective Scale Drift](figures/perspective_scale_drift_vs_frame.png)

### Hình 2 — So sánh Định lượng 5 Phương pháp trên Cả 4 Nhà máy Ninh Thuận (10.313 ICPs)
![Ablation 5 Methods 4 Plants](figures/ablation_5methods_4plants.png)

### Hình 3 — Kiểm toán Điều kiện Số Chuẩn hóa Hartley & Ổn định Nghiệm SVD trên Miền UTM (`EPSG:32649`) *(Số liệu RTH xem chi tiết tại Bảng Mục 4)*
![Hartley Conditioning Audit](figures/hartley_conditioning_audit.png)

### Hình 4 — Kiểm chứng Chồng lớp Không gian UTM (`EPSG:32649`) tại Vùng Lõi Giữa Dải bay (0 Landmark Biên)
![Qualitative UTM Overlay](figures/qualitative_utm_overlay_4plants.png)
