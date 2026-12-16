# BÁO CÁO ĐẦU VIỆC 6.2: KHẢO SÁT ĐỘ NHẠY ĐA ĐỘ CAO (`31m / 35m / 42m / 87m` — CHUẨN `5×5 px/cell` IEC TS 62446-3), KIỂM NGHIỆM CHÉO ĐA CẢM BIẾN & PHÂN TÍCH CA LỖI (`FAILURE CASES`)

- **Mã đầu việc:** Đầu việc `6.2` — Tuần 6 (Phối hợp Thành viên 1 & Thành viên 2, chuẩn bị dữ liệu phân tích Chương 5).
- **Kịch bản đo thực nghiệm:** [run_task6_2_altitude_sensor_failure_analysis.py](../../../modules/module2_uav_thermal_ai/mapping/run_task6_2_altitude_sensor_failure_analysis.py)
- **Chuẩn đối chiếu quốc tế:** Phụ lục A.1 [IEC TS 62446-3:2017](https://datatec.es/wp-content/uploads/2019/09/Normativa-IEC-TS-62446-3.pdf) yêu cầu độ phân giải ảnh nhiệt tối thiểu **`5 × 5 pixels/cell`** (tương đương $\text{GSD}_{\text{thermal}} \le 3,12\text{ cm/px}$ cho tế bào quang điện chuẩn $15,6 \times 15,6\text{ cm}$) để kiểm định chi tiết cấp cell không bị méo nhiệt độ do *Spot-Size Effect*.

---

## 1. Bảng Tương quan Đa Độ cao (`31m`, `35m`, `42m`, `87m` — `DJI Zenmuse H20T`: $f=13,5\text{ mm}, p=12\ \mu\text{m}$)

| Độ cao (m) | $\text{GSD}_{\text{thermal}}$ (cm/px) | Số `px/cell` ($15,6$ cm) | Đạt `5×5` IEC | Năng suất bay (ha/giờ) | Suy giảm $\Delta T$ `SingleHotSpot` vs 31m | `AI 2A` mAP@50 (%) | `AI 2B` Overall / `SingleHotSpot` / `Bypass` mAP@50 (%) | `Strip` Median / P95 (cm) | Vai trò vận hành chuẩn hóa |
| :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :--- |
| **31m** | 2.756 | **5.66** | **ĐẠT** | 8.10 | +0.00% | 98.99 | **84.33** / 94.02 / 100.00 | 9.67 / 23.04 | Kiểm định nhiệt cấp Cell (Khuyến nghị tối ưu) |
| **35m** | 3.111 | **5.01** | **ĐẠT** | 9.14 | -6.22% | 98.93 | **63.54** / 49.28 / 99.97 | 12.38 / 43.09 | Biên chuẩn cấp Cell IEC (5x5 px/cell) |
| **42m** | 3.733 | **4.18** | Không đạt | 10.97 | -6.99% | 98.98 | **77.01** / 81.79 / 97.68 | 9.25 / 22.61 | Kiểm định cấp Module/String (chịu Spot-Size Effect) |
| **87m** | 7.733 | **2.02** | Không đạt | 22.72 | -37.30% | — | — (AI 1 Ortho: **98.63%**) | — | Lập bản đồ Ortho RGB nền & AI 1 (Không dùng kiểm định nhiệt cell) |

> **Chứng minh vật lý quang học cho khuyến nghị bay `31m – 35m`:**
> - Ở **`31m`**: $\text{GSD}_{\text{thermal}} = 2.756\text{ cm/px}$ ($\approx 5.66 \times 5.66\text{ px/cell} \ge 5\times 5$) — đạt chuẩn kiểm định cấp cell, `AI 2B` đạt đỉnh **`84,33% mAP@50`** (`SingleHotSpot = 94,02%`, `Bypass = 100%`).
> - Ở **`35m`** *(độ cao danh định; thực địa `TN19_35M` bay trung bình `36,60m` tương ứng `4,79 px/cell` như ghi nhận ở Đầu việc `1.5`)*: $\text{GSD}_{\text{thermal}} = 3.111\text{ cm/px}$ ($\approx 5.01 \times 5.01\text{ px/cell}$) — chạm đúng biên chuẩn cấp cell, tăng năng suất bay thêm `+12,9%` với mức suy giảm $\Delta T$ trung bình `-6.22%`.
> - Ở **`42m`**: $\text{GSD}_{\text{thermal}} = 3.733\text{ cm/px}$ ($\approx 4.18 \times 4.18\text{ px/cell} < 5\times 5$) — năng suất bay tăng nhưng chịu **Spot-Size Effect** làm suy giảm $\Delta T_{\text{measured}}$ của `SingleHotSpot` tới **`-6.99%`** (và `AI 2B SingleHotSpot` giảm `-12,23%` từ `94,02%` xuống `81,79%`).
> - Ở **`87m`**: $\text{GSD}_{\text{thermal}} = 7.733\text{ cm/px}$ (`2,02 px/cell`), `SingleHotSpot` mất tới **`-37.30%`** biên độ $\Delta T$ — hoàn toàn không phù hợp kiểm định nhiệt cấp cell, chỉ dùng lập bản đồ Ortho RGB cho **Module 1 (`AI 1` đạt `98,63% mAP@50`)**.

---

## 2. Định lượng Spot-Size Effect bằng Mô phỏng Quang học Có kiểm soát (PSF Gaussian + `INTER_AREA`) trên Ma trận Nhiệt độ 16-bit R-JPEG Thật `31m` (`DJI Thermal SDK libdirp`, `emissivity=0.85`)

> *Ghi chú phương pháp luận:* Các mốc `35m`, `42m` và `87m` trong Bảng 2 được tạo bằng **mô phỏng quang học có kiểm soát** (tích chập hàm truyền điểm *PSF Gaussian* kết hợp suy giảm tỷ lệ bảo toàn năng lượng `cv2.INTER_AREA`) trực tiếp từ ma trận nhiệt độ 16-bit thực đo ở **`31m`** trên cùng tập mẫu **`19` điểm `SingleHotSpot` và `28` điểm `Bypass`** nhằm cô lập hoàn toàn hiệu ứng *Spot-Size Effect* khỏi biến thiên nắng/gió giữa các chuyến bay khác giờ. Trong 19 mẫu `SingleHotSpot` gốc ở `31m` không có mẫu nào vượt ngưỡng `> 20°C` (`n_coa3_base = 0`), do đó cột tỷ lệ giữ hạng `CoA 3` ghi `N/A`.

| Độ cao (m) | `px/cell` | Số mẫu `SingleHotSpot` | $\Delta T$ TB (`SingleHotSpot`, °C) | Trung vị / P90 (°C) | Suy giảm vs 31m (%) | Tỷ lệ giữ hạng `CoA 3` (>20°C) | Số mẫu `Bypass` | $\Delta T$ TB (`Bypass`, °C) | Suy giảm `Bypass` vs 31m (%) |
| :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| **31m** | 5.66 | 19 | **10.64** | 11.72 / 13.93 | **+0.00%** | N/A (`0` mẫu >20°C) | 28 | 4.20 | +0.00% |
| **35m** | 5.01 | 19 | **9.98** | 11.59 / 13.54 | **-6.22%** | N/A (`0` mẫu >20°C) | 28 | 4.15 | -1.06% |
| **42m** | 4.18 | 19 | **9.90** | 10.48 / 14.10 | **-6.99%** | N/A (`0` mẫu >20°C) | 28 | 4.14 | -1.35% |
| **87m** | 2.02 | 19 | **6.67** | 6.68 / 10.01 | **-37.30%** | N/A (`0` mẫu >20°C) | 28 | 3.99 | -4.83% |

---

## 3. Kiểm nghiệm Chéo Đa Cảm biến & Đa Trang trại (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`)

| Nhà máy | Cảm biến | Trạng thái RTK | Độ cao (m) | $\text{GSD}_{\text{thermal}}$ (cm/px) | `px/cell` | Đạt `5×5` | Khớp RGB–Nhiệt (%) | `Strip` Median (cm) | `CF-ID Agree` (`stride=1`) | `Aisle-Intr` (%) | Nhận xét kỹ thuật |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :--- |
| **TN19** | `DJI_ZH20T` | RTK Fix (flag=50) | 31 | 2.76 | 5.66 | Đạt | 75.83% *(TB 3 tầng: 79.25%)* | 9.67 | 92.90% | 2.04% | Cảm biến chuẩn chính (f=13.5mm); đạt đầy đủ chuẩn IEC 5x5 px/cell & độ chính xác cao nhất (E2E AI2B->AI2A tầng 31m = 78.52%). |
| **TNDL** | `DJI_ZH20T` | RTK Fix (flag=50) | 34 | 3.02 | 5.16 | Đạt | 73.91% | 10.78 | 75.83% | 4.23% | Zero-shot ma trận TN19 sang TNDL giữ ổn định cao nhờ cùng quang học ZH20T và RTK Fix. |
| **TT12** | `DJI_ZH20T` | RTK Fix (Floating PV) | 39 | 3.47 | 4.50 | Không | 51.25% | 12.45 | 73.30% | 11.63% | ĐMT nổi mặt nước: bão hòa AGC làm tụt AI 2B xuống 6.40% (conf=0.001); ở ngưỡng vận hành conf=0.25, 16-bit Dynamic Ironbow (p20–p99.7) nâng từ 2.48% -> 13.91% (5.61x) & vùng khuyết CAD đẩy PENDING_QC. |
| **BIM2** | `DJI_M2EA` | Non-RTK (flag=0) | 30 | 4.00 | 3.90 | Không | 52.94% | 9.93 | 81.03% | 0.94% | Tiêu cự nhiệt ngắn hơn (f=9.0mm -> 3.90 px/cell ở 30m, phải bay <=23.4m mới đạt 5x5); Non-RTK có P95=94.1cm nhưng 4/4 track xung đột bị chặn qua PENDING_QC. |
| **BIM2** | `DJI_M2EA` | Non-RTK (flag=0) | 20 | 2.67 | 5.85 | Đạt | 36.36% | — | — | — | Đạt chuẩn 5.85 px/cell nhưng thị sai gần lớn (zero-shot từ ma trận 30m tụt khớp còn 36.36% -> cần hiệu chuẩn riêng từng tầng độ cao). |
| **BIM2** | `DJI_P1` | RTK Ortho Base Map | 100 | — | — | Không | — | — | — | — | Chỉ có cảm biến RGB full-frame 45MP phục vụ Module 1 (Ortho AI 1 + Topological Snapping đạt 99,89% độ phủ khớp lưới V3; AI 1 Test Skew-Recall = 93,72%), không đi qua luồng nhiệt Module 2. |

---

## 4. Phân tích Định tính & Định lượng Các Ca Lỗi Điển hình (`Worst-case Failure Cases`)

| Mã | Nhóm Ca Lỗi (`Failure Case`) | Tập dữ liệu ảnh hưởng | Tác động định lượng | Nguyên nhân gốc | Cơ chế xử lý hiện tại & Hướng mở |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **FC-01** | **Bão hòa AGC trên ĐMT nổi mặt nước (Thermal AGC Saturation)** | `TT12_39M (56 ảnh HardAGC_39M_TT12)` | AI 2B mAP@50 giảm từ 84.33% (31M) xuống 6.40% (conf=0.001; hoặc 2.48% tại conf=0.25) trên ảnh 8-bit AGC gốc. | Mặt nước hồ lạnh hơn nhiều so với mặt kính PV kéo giãn thang màu AGC 8-bit, làm chìm hoàn toàn tương phản điểm nóng. | Tái tạo ảnh Ironbow động từ ma trận nhiệt 16-bit libdirp (p20–p99.7, span 14–42°C) nâng Recall 6.0x–7.7x và mAP@50@conf0.25 từ 2.48% -> 13.91% (5.61x) mà không cần train lại; hướng mở: huấn luyện trực tiếp trên tensor Celsius 16-bit. |
| **FC-02** | **Hiệu ứng Trung bình hóa Điểm ảnh ở Độ cao lớn (Spot-Size Effect)** | `TN19_42M (4.18 px/cell) & BIM2_30M M2EA (3.90 px/cell)` | SingleHotSpot suy giảm ΔT_measured mạnh khi tăng độ cao từ 31m lên 42m/87m; một số ca sát ngưỡng 20°C có nguy cơ tụt từ CoA 3 xuống CoA 2. | Diện tích IFOV lớn hơn tế bào nóng cục bộ (cell 15.6cm) nên bức xạ từ vùng kính lành xung quanh hòa trộn vào cùng điểm ảnh. | Khuyến nghị vận hành chuẩn 31m–35m cho ZH20T (<=23.4m cho M2EA), hiển thị cảnh báo MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT từ evaluate_thermal_gsd(). |
| **FC-03** | **Trôi GPS Non-RTK & Xung đột Mã Tấm pin giữa Khung liên tiếp (Periodic Aliasing)** | `BIM2_30M (DJI_M2EA Non-RTK, P95=94.1cm)` | Phát sinh 4 track CROSS_FRAME_ID_CONFLICT trên dải BIM2 stride=1 và 3 track trên TN19. | Không có RTK Fix (flag=0) kết hợp địa hình nghiêng và cấu trúc dãy pin lặp tuần hoàn khiến tâm chiếu biên lệch gần ngưỡng 52.4cm. | Cổng Dual-Threshold Hungarian (Margin >= 0.15) + Cross-Frame ID Consensus tự động đẩy 100% ca xung đột sang PENDING_QC cho kỹ sư duyệt (CLO2 Human-in-the-Loop). |
| **FC-04** | **Vùng khuyết Đa giác CAD & Biến dạng Đường ghép Mảnh Ortho (Seamline / Missing GPKG)** | `TT12_39M (Aisle-Intrusion 11.63%) & các vùng seamline 4 nhà máy` | 100% phát hiện rơi ngoài đa giác CAD (vùng chưa vẽ .gpkg) bị loại trước UPSERT; vùng méo seamline trên QGIS gốc bị bỏ trống 5.955 tấm. | Lưới .gpkg vẽ tay ban đầu bỏ trống vùng méo đường ghép ảnh hoặc giàn phao di dịch trên mặt nước. | Module 1 (PCA Row-Wise Covariance + AI 1 SeamlineShift + Topological Snapping) khôi phục +5.955 tấm; Module 2 bật cổng Aisle-Intrusion > 8% tự động gắn cờ PENDING_QC. |

### Bộ Minh họa Trực quan Chương 5

![Tương quan độ cao, chuẩn 5x5 px/cell và độ chính xác AI 2B](figures/fig1_altitude_iec_5x5_and_survey_tradeoff.png)

![Suy giảm ΔT_measured do Spot-Size Effect trên dữ liệu 16-bit thật](figures/fig2_spot_size_effect_delta_t_attenuation.png)

![4 Ca lỗi điển hình thực địa (Worst-case Failure Cases)](figures/fig3_worst_case_failure_cases_4panels.png)

---

## 5. Tệp Số liệu Gốc
- [task6_2_altitude_iec_5x5_correlation.csv](metrics/task6_2_altitude_iec_5x5_correlation.csv)
- [task6_2_spot_size_effect_16bit.csv](metrics/task6_2_spot_size_effect_16bit.csv)
- [task6_2_cross_sensor_4plants.csv](metrics/task6_2_cross_sensor_4plants.csv)
- [task6_2_failure_cases_taxonomy.csv](metrics/task6_2_failure_cases_taxonomy.csv)
- [verification_results_task6_2.json](metrics/verification_results_task6_2.json)
