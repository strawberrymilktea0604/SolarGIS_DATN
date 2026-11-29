# Đầu việc 1.5 (Module 2 — AI 2B): Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt, DJI Thermal SDK Native (`libdirp.dll`) & Phân hạng CoA 1/2/3 theo IEC TS 62446-3

## 1. Xác nhận tích hợp Native DJI Thermal SDK (`dirp_api.h`)
- Thư mục `infra/dji_tsdk/` đã nạp thành công trọn bộ thư viện native **`libdirp.dll` + `libv_dirp.dll` + `libv_girp.dll` + `libv_iirp.dll` + `libv_list.ini`** (`native_sdk_ready = True`, được `.gitignore` chặn đẩy binary lên GitHub).
- Luồng gọi trong [dji_dirp_decoder.py](../../../modules/module2_uav_thermal_ai/preprocessing/dji_dirp_decoder.py) tuân thủ nghiêm ngặt `dirp_api.h`:
  1. `dirp_create_from_rjpeg` → đọc độ phân giải `(640, 512)`.
  2. Gọi **`dirp_get_measurement_params(handle, &params)`** trước để đọc cấu hình gốc trong R-JPEG.
  3. Ghi đè đủ **4 trường vật lý chuẩn IEC TS 62446-3**: `emissivity = 0.85` (mặt kính cường lực mặt trước), `distance = min(recorded_agl_m, 25.0)` (kẹp trần `25.0m`), `humidity = 70.0%`, `reflection = reflected_temp_c` (`5.0°C`).
  4. `dirp_set_measurement_params` → `dirp_measure_ex` trả về ma trận `float32` (`512×640`, °C).

---

## 2. Kết quả Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt & Chia tập Cách ly 15m (`Dataset SolarGIS - Thermal`)
- **Khớp ảnh R-JPEG gốc `_T.JPG` từ `Dataset gốc`:** **2.789 / 2.789 ảnh (100%, 0 lỗi)** trên 6 dải bay (`31M_T3`, `35M_T3`, `35M_T4`, `35M_T5`, `TNDL_GSD3_T2`, `TT_GSD3_T1`).
- **Chuẩn hóa 1.955 nhãn `nhan_tay.json` sang 4 lớp chuẩn (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`) & trạng thái QC:**
  - `HUMAN_CONFIRMED` (`tt = "dung"`): **798 nhãn** (`SingleHotSpot: 670`, `MultiHotSpot: 93`, `Bypass: 35`)
  - `PENDING_QC` (`tt = null`): **463 nhãn**
  - `QC_REJECTED` (`tt = "sai"`): **694 nhãn** *(được lọc bỏ khỏi tập nhãn dương tính)*
  - Các tấm pin không có hộp lỗi mặc định thuộc **`CoA 1 = Normal`**.
- **Chia tập cách ly không gian 15m theo Thermal Camera Ground Footprint (`0% rò rỉ`):**

| Nhà máy | Train | Valid | Test | Giữ lại | Loại (chạm đệm 15m) | Gap thực Train–Valid / Valid–Test |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | 1.099 | 275 | 455 | 1.829 | 395 | **15,28m / 15,14m** |
| **TNDL** | 170 | 42 | 71 | 283 | 75 | **15,57m / 20,71m** |
| **TT12** | 78 | 20 | 32 | 130 | 77 | **17,34m / 17,52m** |
| **Tổng cộng** | **1.347 (60,08%)** | **337 (15,03%)** | **558 (24,89%)** | **2.242** | **547** | **Tất cả ≥ 15,0m (0% chồng lấn)** |

Chi tiết: [metrics/thermal_split_manifest_15m.csv](metrics/thermal_split_manifest_15m.csv), [metrics/thermal_4class_standardized_annotations.csv](metrics/thermal_4class_standardized_annotations.csv), [metrics/thermal_dataset_standardization_summary.json](metrics/thermal_dataset_standardization_summary.json).

---

## 3. Kiểm chuẩn GSD Nhiệt 5×5 px/cell (Phụ lục A.1 IEC TS 62446-3) trên 4 Nhà máy

| Nhà máy | Dải bay khảo sát | Camera | AGL TB (m) | `sdk_distance` (m) | GSD nhiệt (cm/px) | Số px / cell 156mm | Đạt chuẩn IEC 5×5 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `TN19_31M_T1` | `DJI_ZH20T` | 30,99 | 25,00 | **2,755** | **5,66** | **ĐẠT (Cell-level)** |
| **TN19** | `TN19_35M_T1` | `DJI_ZH20T` | 36,60 | 25,00 | 3,254 | 4,79 | Không *(Spot-Size Effect)* |
| **TN19** | `TN19_42M_T1` | `DJI_ZH20T` | 43,22 | 25,00 | 3,842 | 4,06 | Không *(Spot-Size Effect)* |
| **TNDL** | `TNDL_GSD3_T1_30M` | `DJI_ZH20T` | 30,96 | 25,00 | **2,752** | **5,67** | **ĐẠT (Cell-level)** |
| **TNDL** | `TNDL_GSD3_T2_35M` | `DJI_ZH20T` | 34,99 | 25,00 | **3,110** | **5,02** | **ĐẠT (Cell-level)** |
| **BIM2** | `BIM2_20M` | `DJI_M2EA` | 20,14 | 20,14 | **2,686** | **5,81** | **ĐẠT (Cell-level)** |
| **BIM2** | `BIM2_GSD3_T1_30M` | `DJI_M2EA` | 29,96 | 25,00 | 3,995 | 3,91 | Không *(Spot-Size Effect)* |
| **TT12** | `TT12_GSD1_T1` | `DJI_ZH20T` | 39,00 | 25,00 | 3,467 | 4,50 | Không *(Spot-Size Effect)* |

![Kiểm chuẩn GSD nhiệt 5x5 px/cell trên 4 nhà máy](figures/thermal_gsd_iec_5x5_audit.png)

---

## 4. Đối sánh 3 Phương pháp Giải mã Nhiệt độ (Native `libdirp.dll`) & Triệt tiêu Sai số `reflected_temp_c`

| Dải bay | Camera | (1) APP3 Tuyến tính thô `P99.8` (°C) | (2) DJI SDK `eps=0.95` `P99.8` / `ΔT` (°C) | (3) DJI SDK IEC 4-Param `eps=0.85` `P99.8` / `ΔT` (°C) |
| :--- | :---: | :---: | :---: | :---: |
| `TN19_31M_T1` | `DJI_ZH20T` | 474,25 *(Sai lệch)* | 50,45 / 7,85 | **54,69 / 8,46** *(+4,24°C / +7,8%)* |
| `TN19_35M_T1` | `DJI_ZH20T` | 549,13 *(Sai lệch)* | 64,81 / 12,25 | **70,06 / 13,11** *(+5,25°C / +7,0%)* |
| `TN19_42M_T1` | `DJI_ZH20T` | 576,24 *(Sai lệch)* | 65,67 / 15,60 | **70,99 / 16,70** *(+5,32°C / +7,1%)* |
| `TNDL_GSD3_T1_30M` | `DJI_ZH20T` | 524,46 *(Sai lệch)* | 55,21 / 13,56 | **59,80 / 14,60** *(+4,59°C / +7,7%)* |
| `BIM2_20M` | `DJI_M2EA` | 573,60 *(Sai lệch)* | 70,09 / 13,65 | **75,63 / 14,59** *(+5,54°C / +6,9%)* |
| `TT12_GSD1_T1` | `DJI_ZH20T` | 580,40 *(Sai lệch)* | 56,66 / 13,27 | **61,34 / 14,27** *(+4,68°C / +7,5%)* |

- **Chứng minh triệt tiêu bậc nhất sai số `reflected_temp_c` trực tiếp trên `libdirp.dll`:** Khi quét `T_refl` từ `-20°C` đến `+25°C` (biến thiên **45°C**), `T_p99.8` tuyệt đối lệch **4,69°C** (`58,32°C → 53,63°C`), nhưng hiệu số vi sai `ΔT_measured = T_max - T_median` chỉ biến thiên **0,65°C** (`13,65°C → 14,30°C`, triệt tiêu **> 86%** sai số hệ thống).

![Đối sánh 3 phương pháp đọc nhiệt độ bằng Native DJI Thermal SDK](figures/thermal_3method_comparison.png)

---

## 5. Lệnh tái lập cục bộ
```bash
# Bước 1: Chuẩn hóa 1.955 nhãn 4 lớp lỗi nhiệt & chia tập cách ly 15m cho 2.789 ảnh _T.JPG
python modules/module2_uav_thermal_ai/preprocessing/thermal_label_standardizer.py

# Bước 2: Chạy unit test & benchmark đối sánh 3 phương pháp bằng Native DJI Thermal SDK
python modules/module2_uav_thermal_ai/preprocessing/verify_task1_5.py
```
