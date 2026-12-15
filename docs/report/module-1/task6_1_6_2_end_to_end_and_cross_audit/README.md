# Đầu việc 6.1 & 6.2 (Tuần 6 — Module 1 / TV1): Thực nghiệm Toàn trình 4 Nhà máy (Mốc M2), Khảo sát Quang học `5×5 px/cell` IEC TS 62446-3, Kiểm nghiệm Chéo Đa Cảm biến & Phân tích Ca lỗi (`Worst-case Failure Cases`)

## 1. Tóm tắt Kết quả Tuần 6 (Nghiệm thu Mốc Giữa kỳ M2 — `30%`)
1. **Nghiệm thu Toàn trình 4 Nhà máy (`Đầu việc 6.1`):**
   - Nạp và xác thực đồng bộ 100% **`145,979` tấm pin chuẩn V3** (trong đó **`5,955` tấm khôi phục vùng méo đường ghép**) cùng **`77.82 MB`** bản đồ nền `.pmtiles` trên cả 4 nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`) qua PostGIS 16-3.4, Redis 7, Rust Axum Backend và Leptos WASM WebGL (`60 FPS`).
   - Tầng cache RAM của Rust Axum rút ngắn thời gian trả toàn bộ khung Vector Tile toàn cảnh `z=16` (`581 – 3.701 KB`) xuống chỉ còn **`15.70 – 26.71 ms`** (**`4.65× – 47.07×`** nhanh hơn truy vấn trực tiếp toàn trạm trên SQL; cụ thể `TN19: 14.92×`, `BIM2: 4.65×`, `TNDL: 47.07×`, `TT12: 22.49×`). *(Lưu ý: ngưỡng SLA `< 8 ms / < 30 KB` áp dụng cho ô vận hành phóng cận `z=19–20`, trong khi bảng này đo tải đỉnh toàn trạm ở `z=16`).*
2. **Chứng minh Cơ sở Vật lý Kiến trúc Bay 2 Tầng (`Đầu việc 6.2A`):**
   - **Tầng 1 (Module 1 — Lập Bản sao số Ortho RGB):** `DJI_ZH20T @ 87m` (`30.66 ha/giờ`) và `DJI_P1 @ 100m` (`92.16 ha/giờ`) cho phép bao phủ nhanh gấp **`3.2× – 9.7×`** tầng bay nhiệt và giữ `AI 1 mAP@50 = 98.63%`, nhưng ở `87m` kênh nhiệt `ZH20T` chỉ đạt `2.02 px/cell << 5×5` (không thể chẩn đoán lỗi nhiệt).
   - **Tầng 2 (Module 2 — Chẩn đoán Nhiệt chuẩn Phụ lục A.1 IEC TS 62446-3):** Dải khuyến nghị **`31m – 35m`** cho `ZH20T` (`5.66 → 5.02 px/cell ≥ 5×5`) và **`≤ 23.4m`** (`20m` thực địa: `5.81 px/cell`) cho `M2EA`, tránh suy giảm *Spot-Size Effect* ở `39m – 42m`.
3. **Tổng quát hóa Đa Cảm biến & Phân tích Ca lỗi (`Đầu việc 6.2B`):**
   - Xuyên qua 4 nhà máy (`DJI_ZH20T 87m` vs `DJI_P1 100m`), độ phủ khớp `module_id` toàn trạm đạt trung bình **`99.64%`** (`BIM2` cảm biến `DJI_P1` đạt **`99.89%`**).
   - Trên `137` mảnh `Test` độc lập (`24,270` hộp GT), **`70.67%` lỗi bỏ sót (`600/849`)** đến từ vùng méo `Seamline` và **`69.46%` hộp `FP` (`2,627/3,782`)** là mảnh cắt rìa ô `1024×1024`. Tầng cứu hộ hình học (`Overlap 20% + PCA + Topological Snapping`) giảm **`90.05%`** tỷ lệ khuyết lưới (`3.50% → 0.35%`) và lọc sạch **`104,683`** hộp nhiễu ngoài lưới/AOI.

---

## 2. Phân tích Quang học Đa Độ cao (`5×5 px/cell` IEC TS 62446-3) & Kiểm nghiệm Đa Cảm biến

### 2.1. Ma trận Tương quan Độ cao – `GSD` – `px/cell` – Năng suất (`ha/giờ`) – Độ chính xác & `ΔT`
| Dải bay / Tầng | Cảm biến | AGL TB | `GSD_T` (cm/px) | `px/cell` (`15.6cm`) | Chuẩn `5×5` IEC | Năng suất (`ha/giờ`) | `RGB OBB mAP@50` | `AI 2B mAP@50` | `ΔT IEC (°C)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `BIM2_20M` | `DJI_M2EA` | `20.14 m` | `2.685` | `5.81` | **ĐẠT (≥ 5×5)** | `8.35` | `—%` | `54.26%` | `14.59` |
| `BIM2_GSD3_T1_30M` | `DJI_M2EA` | `29.96 m` | `3.995` | `3.91` | Không đạt / Tầng RGB | `12.43` | `98.99%` | `54.26%` | `6.01` |
| `TNDL_GSD3_T1_30M` | `DJI_ZH20T` | `30.96 m` | `2.752` | `5.67` | **ĐẠT (≥ 5×5)** | `9.51` | `98.99%` | `84.33%` | `14.60` |
| `TN19_31M_T1` | `DJI_ZH20T` | `30.99 m` | `2.755` | `5.66` | **ĐẠT (≥ 5×5)** | `9.52` | `98.99%` | `84.33%` | `8.46` |
| `TNDL_GSD3_T2_35M` | `DJI_ZH20T` | `34.99 m` | `3.110` | `5.02` | **ĐẠT (≥ 5×5)** | `10.75` | `98.93%` | `63.54%` | `14.23` |
| `TN19_35M_T1` | `DJI_ZH20T` | `36.60 m` | `3.253` | `4.80` | Không đạt / Tầng RGB | `11.24` | `98.93%` | `63.54%` | `13.11` |
| `TT12_GSD1_T1` | `DJI_ZH20T` | `39.00 m` | `3.467` | `4.50` | Không đạt / Tầng RGB | `11.98` | `—%` | `6.40%` | `14.27` |
| `TN19_42M_T1` | `DJI_ZH20T` | `43.22 m` | `3.842` | `4.06` | Không đạt / Tầng RGB | `13.28` | `98.98%` | `77.01%` | `16.70` |
| `ORTHO_87M_ZH20T` | `DJI_ZH20T` | `87.00 m` | `7.733` | `2.02` | Không đạt / Tầng RGB | `30.66` | `98.63%` | `—%` | `—` |
| `ORTHO_100M_DJI_P1` | `DJI_P1` | `100.00 m` | `—` | `—` | Không đạt / Tầng RGB | `92.16` | `98.63%` | `—%` | `—` |

*(Ghi chú Bảng 2.1: Các giá trị `RGB OBB mAP@50` và `AI 2B mAP@50` ở một số dải bay như `BIM2_GSD3_T1_30M`, `TNDL_GSD3_T1_30M`, `TNDL_GSD3_T2_35M` là **chỉ số đại diện theo nhóm tầng độ cao tương ứng** tham chiếu từ kết quả đánh giá Module 2; năng suất `ORTHO_87M_ZH20T = 30.66 ha/giờ` tính theo độ rộng dải quét RGB `4056 px`, còn kênh nhiệt `640 px` tương ứng `26.73 ha/giờ`.)*

![Phân tích quang học đa độ cao IEC 5x5 và kiến trúc bay 2 tầng](figures/fig1_iec_5x5_cross_altitude_optics.png)

### 2.2. Kiểm nghiệm Chéo Đa Cảm biến trên 4 Nhà máy (`DJI_ZH20T`, `DJI_P1`, `DJI_M2EA`)
| Nhà máy | Cảm biến Ortho (Module 1) | Cảm biến Nhiệt (Module 2) | Lưới chuẩn V3 (Khôi phục) | Tỷ lệ méo Seamline | `AI 1` Test Recall | Độ phủ toàn trạm sau Snapping | `Collinearity RMS` |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `DJI_ZH20T` (`87m`, `1.05 cm/px`) | `DJI_ZH20T (RTK)` | `36,739` (`+195`) | `0.53%` | `98.66%` | **`99.88%`** | `3.17 → 0.00 cm` |
| **TNDL** | `DJI_ZH20T` (`87m`, `1.05 cm/px`) | `DJI_ZH20T (RTK)` | `50,825` (`+259`) | `0.51%` | `99.94%` | **`99.98%`** | `4.79 → 0.00 cm` |
| **TT12** | `DJI_ZH20T` (`87m`, `1.05 cm/px`) | `DJI_ZH20T (RTK)` | `36,997` (`+5,219`) | `14.11%` | `94.44%` | **`98.83%`** | `9.86 → 0.00 cm` |
| **BIM2** | `DJI_P1` (`100m`, `1.25 cm/px`) | `DJI_M2EA (Non-RTK)` | `21,418` (`+282`) | `1.32%` | `93.72%` | **`99.89%`** | `2.77 → 0.00 cm` |

![Kiểm nghiệm chéo đa cảm biến và khử biến dạng trên 4 nhà máy](figures/fig2_cross_sensor_4plants_generalization.png)

---

## 3. Phân tích Định lượng & Định tính Các Ca Lỗi Điển hình (`Worst-case Failure Cases`)

| Nhà máy | Số mảnh Test | Hộp GT | Tổng `FN` (Do Seamline) | Tổng `FP` (Mép ô `1024`) | Tỷ lệ khuyết ô rời | Tỷ lệ khuyết toàn trạm (Giảm lỗi) | Nhiễu ngoài lưới đã lọc |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| TN19 | `21` | `3,499` | `69` (`6` Seamline) | `285` (`226` Mép ô) | `1.97%` | **`0.12%`** (`-94.1%`) | `520` |
| TNDL | `48` | `8,718` | `6` (`6` Seamline) | `906` (`885` Mép ô) | `0.07%` | **`0.02%`** (`-74.3%`) | `637` |
| TT12 | `49` | `10,237` | `657` (`473` Seamline) | `2,223` (`1,262` Mép ô) | `6.42%` | **`1.17%`** (`-81.8%`) | `24,165` |
| BIM2 | `19` | `1,816` | `117` (`115` Seamline) | `368` (`254` Mép ô) | `6.44%` | **`0.11%`** (`-98.3%`) | `79,361` |
| **ALL_4PLANTS** | `137` | `24,270` | `849` (`600` Seamline) | `3,782` (`2,627` Mép ô) | `3.50%` | **`0.35%`** (`-90.0%`) | `104,683` |

![Phân loại nguyên nhân lỗi FN/FP và hiệu quả cứu hộ hình học](figures/fig3_ai1_failure_taxonomy_and_recovery.png)

![Gallery 2x2 minh chứng các ca lỗi khó nhất trên 4 nhà máy](figures/fig4_ai1_worst_case_failure_gallery.png)

> **Ghi nhận thực địa về ca biên hình học (đưa vào Mục 5.4 & Chương 7.2 — Hạn chế và Hướng phát triển):**
> 1. *Ngoại suy rìa AOI (`Boundary Over-extension` tại rìa đường nội bộ `TT12`):* Do `aoi_boundary` được tạo bằng đóng hình thái học đệm `+1,0 m` quanh các tấm gốc, thuật toán PCA thuần khi phóng biên có thể bước dư `1` cột vào dải đất rìa trong phạm vi `1 m`; trong khi luồng **AI 1 ONNX + Topological Snapping** yêu cầu có phát hiện thị giác `conf ≥ 0,40` nên triệt tiêu hiện tượng vẽ dư trên nền đất trống.
> 2. *Khuyết cục bộ đơn hàng tại vết rách mất phổ dài `> 3 m` (`TT12`):* Khi khe méo rộng hơn bán kính `DBSCAN (eps = 3,0 m)` và vệt rách đen làm giảm tỷ lệ pixel màu pin dưới `45%`, nhánh `_extend_row_ends` dừng độc lập trên hàng bị che mà không chiếu bù chéo hàng sau khi phóng biên — định hướng mở rộng bổ sung lượt *Cross-Row Symmetry Completion* hậu xử lý ở Chương 7.

---

## 4. Kết quả Thực nghiệm Toàn trình 4 Nhà máy (Nghiệm thu Mốc M2 — `30%`)

### 4.1. Bảng Tổng hợp Thông lượng & SLA Toàn trình (`PostGIS 16-3.4` + `Rust Axum` + `Pipeline 1 & 2`)
| Nhà máy | Tổng tấm DB V3 | Khôi phục PCA | `.pmtiles` | Ô `MVT z=16` (Size) | PostGIS `ST_AsMVT` | Axum Cache HIT | Pipeline 1 (Cached+Sync) | Kịch bản Pipeline 2 (Lỗi duy nhất) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **TN19** | `36,739` | `+195` | `12.72 MB` | `16/52583/30674` (`2075.6 KB`) | `235.02 ms` | **`15.75 ms`** | `9.10 s` | `TN19_31M_STRIDE1` (`119` lỗi) |
| **BIM2** | `21,418` | `+282` | `24.85 MB` | `16/52587/30668` (`581.2 KB`) | `111.90 ms` | **`24.06 ms`** | `6.01 s` | `BIM2_30M` (`12` lỗi) |
| **TNDL** | `50,825` | `+259` | `19.04 MB` | `16/52584/30676` (`3700.8 KB`) | `738.99 ms` | **`15.70 ms`** | `12.25 s` | `TNDL_34M_STRIDE1` (`6` lỗi) |
| **TT12** | `36,997` | `+5,219` | `21.21 MB` | `16/52570/30670` (`2829.4 KB`) | `600.65 ms` | **`26.71 ms`** | `14.75 s` | `TT12_39M` (`1` lỗi) |

*(Ghi chú: Thời gian Pipeline 1 ở cột trên đo chế độ tái chạy nhanh với bộ đệm dự đoán `--use-cached-preds` + nắn lưới + đồng bộ PostGIS cho cả 4 nhà máy = `42.11 s`; chế độ suy luận đầy đủ từ ảnh gốc `.tif` trên GPU `CUDA ONNX FP32` đo ở Đầu việc 5.1 tốn **`613,17 s`** riêng pha suy luận ONNX cho `2.711` mảnh `1024×1024`, và **`~699 s`** toàn trình khi cộng thêm `47,5 s` NMS + `26,8 s` Snapping + `11,4 s` PostGIS Sync.)*

![Kết quả thực nghiệm toàn trình 4 nhà máy Mốc M2](figures/fig5_e2e_4plants_throughput_and_sla.png)

### 4.2. Ảnh chụp nghiệm thu WebGIS thực tế (`.mvt` chồng khít `.pmtiles` tại `60 FPS`)
![Nghiệm thu thực tế WebGIS SolarGIS 4 nhà máy Mốc M2](figures/fig6_webgis_4plants_live_m2.png)

---

## 5. Lệnh tái lập & Kiểm thử tự động (Reproducibility)
```powershell
python modules/module1_ortho_pipeline/scripts/13_week6_cross_altitude_sensor_audit.py
python modules/module1_ortho_pipeline/scripts/14_week6_failure_cases_analysis.py
python modules/module1_ortho_pipeline/scripts/15_week6_e2e_4plants_m2_benchmark.py
python modules/module1_ortho_pipeline/scripts/16_generate_week6_report.py
pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests -v
```
