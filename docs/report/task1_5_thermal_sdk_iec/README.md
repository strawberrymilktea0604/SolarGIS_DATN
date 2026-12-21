# Đầu việc 1.5 (Module 2 — AI 2B): Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt YOLO-OBB, DJI Thermal SDK Native (`libdirp`) & Phân hạng CoA 1/2/3 theo IEC TS 62446-3

## 1. Xác nhận tích hợp Native DJI Thermal SDK (`dirp_api.h`) đa nền tảng
- Thư mục `infra/dji_tsdk/` đã được tổ chức sạch theo hệ điều hành (`infra/dji_tsdk/windows/` gồm `libdirp.dll` + `libv_*.dll` + `libv_list.ini`, và `infra/dji_tsdk/linux/` gồm `libdirp.so` + `libv_*.so` + `libv_list.ini` cho Docker).
- [dji_dirp_decoder.py](../../../modules/module2_uav_thermal_ai/preprocessing/dji_dirp_decoder.py) tự động nhận diện hệ điều hành (`native_sdk_ready = True`) và tuân thủ nghiêm ngặt `dirp_api.h`:
  1. `dirp_create_from_rjpeg` → đọc độ phân giải `(640, 512)`.
  2. Gọi **`dirp_get_measurement_params(handle, &params)`** trước để đọc cấu hình gốc trong R-JPEG.
  3. Ghi đè đủ **4 trường vật lý chuẩn IEC TS 62446-3**: `emissivity = 0.85` (mặt kính cường lực mặt trước), `distance = min(recorded_agl_m, 25.0)` (kẹp trần `25.0m`), `humidity = 70.0%`, `reflection = reflected_temp_c` (`5.0°C`).
  4. `dirp_set_measurement_params` → `dirp_measure_ex` trả về ma trận nhiệt độ `float32` (`512×640`, °C).

---

## 2. Kết quả Chuẩn hóa 3.000 Ảnh / 12.390 Nhãn 4 Lớp Lỗi Nhiệt & Chia tập Cách ly 15m
- **Kiểm tra & chuẩn hóa 100% file nhãn `.txt` 9 cột YOLO-OBB (`Dataset SolarGIS - Thermal`):**
  - Tổng số file nhãn hợp lệ: **3.000 / 3.000 (100%)** gồm **12.390 hộp OBB** (`0: SingleHotSpot = 7.031`, `1: MultiHotSpot = 2.245`, `2: Bypass = 2.698`, `3: ModuleOpenCircuit = 416`) và **156 ảnh không có lỗi** (file `.txt` rỗng → mặc định `CoA 1 = Normal`).
  - Tự động kẹp sạch **1.850 hộp OBB** nằm sát mép ảnh có 1–2 đỉnh xoay nhô nhẹ ra ngoài (`[-0.076, 1.075]`) về chuẩn `[0.0, 1.0]`. *Kiểm toán hình học toàn bộ `12.390` hộp sau kẹp biên:* **`0` hộp diện tích bằng 0, `0` hộp siêu nhỏ (`< 1e-4`), `0` hộp tự cắt** (`min_area = 3.96e-4 ≈ 130 px²` trên `640×512`).
- **Khớp ảnh R-JPEG gốc `_T.JPG` trong `Dataset gốc`:** **3.000 / 3.000 ảnh (100%, 0 lỗi)** trên cả 4 nhà máy (`TN19`, `TNDL`, `BIM2`, `TT12`).
- **Chia tập cách ly 15m theo Thermal Camera Ground Footprint (`0% chồng lấn`, áp dụng Phương án A trên `TN19` để đảm bảo cả 4 lớp lỗi đều có mặt trong `Train` và `Test`):**

| Nhà máy | Thứ tự dải không gian | Train | Valid | Test | Giữ lại | Loại (đệm 15m) | Gap thực tối thiểu |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `Test \| 15m \| Train \| 15m \| Valid` *(Option A)* | 1.191 | 394 | 393 | 1.978 | 527 | **15,23m / 16,40m** |
| **TT12** | `Train \| 15m \| Valid \| 15m \| Test` | 141 | 35 | 56 | 232 | 108 | **16,46m / 18,11m** |
| **BIM2** | `Train \| 15m \| Valid \| 15m \| Test` | 45 | 11 | 22 | 78 | 27 | **41,37m / 18,22m** |
| **TNDL** | `Train \| 15m \| Valid \| 15m \| Test` | 11 | 2 | 5 | 18 | 32 | **48,87m / 15,14m** |
| **Tổng cộng** | — | **1.388 (60,19%)** | **442 (19,17%)** | **476 (20,64%)** | **2.306** | **694** | **Tất cả ≥ 15,0m (0% rò rỉ)** |

#### Phân bố 4 lớp lỗi nhiệt trên từng tập chia (Đã áp dụng Phương án A)
| Tập chia | Số ảnh | Ảnh Normal (`CoA 1`) | Tổng hộp OBB | `0: SingleHotSpot` | `1: MultiHotSpot` | `2: Bypass` | `3: ModuleOpenCircuit` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Train** | 1.388 | 27 | 6.404 | 4.587 | 1.258 | **539** | **20** |
| **Valid** | 442 | 22 | 796 | 113 | 51 | **632** | 0 *(cụm đơn 43,6m chỉ cắt được tối đa 1 đệm 15m)* |
| **Test** | 476 | 40 | 1.759 | 1.090 | 237 | **414** | **18** |
| *Buffer 15m dropped* | 694 | 67 | 3.431 | 1.241 | 699 | 1.113 | 378 |

- **Khóa cứng 2 tham số cấm của YOLO-OBB:** Đã khóa `shear: 0.0` và `perspective: 0.0` (được kiểm thử tự động trong `verify_task1_5.py` `[TEST 5]`) tại [train_ai2a_obb.yaml](../../../modules/module2_uav_thermal_ai/training/ai2a_rgb_panel/train_ai2a_obb.yaml) và [train_ai2b_obb.yaml](../../../modules/module2_uav_thermal_ai/training/ai2b_thermal_fault/train_ai2b_obb.yaml).

> *Ghi chú phạm vi & giới hạn chia tập (Task 1.5):* Tỷ lệ chia tập thực tế **`60,19% Train / 19,17% Valid / 20,64% Test`** (khác nhẹ so với `60/15/25`) là sai khác bắt buộc để duy trì dải đệm cách ly **`≥ 15 m` không chồng lấn** trên từng nhà máy. Riêng lớp hiếm `ModuleOpenCircuit` có **`20` hộp Train / `0` hộp Valid / `18` hộp Test** do toàn nhà máy chỉ có 1 cụm chuỗi hở mạch dài `43,6 m` (không thể cắt qua 2 dải đệm `15 m = 30 m` mà vẫn giữ đủ mẫu cho cả 3 tập). Nhóm xử lý việc chọn mô hình lớp hiếm bằng **`Syn-Val` (`22` ảnh tổng hợp có kiểm soát)** tại Đầu việc `4.2B`.

![Kiểm chứng 4 lớp lỗi nhiệt YOLO-OBB và đo nhiệt độ thật bằng Native DJI SDK](figures/thermal_4class_obb_iec_overlay.png)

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
| `TNDL_GSD3_T2_35M` | `DJI_ZH20T` | 527,94 *(Sai lệch)* | 51,03 / 13,19 | **55,31 / 14,23** *(+4,28°C / +7,9%)* |
| `BIM2_20M` | `DJI_M2EA` | 573,60 *(Sai lệch)* | 70,09 / 13,65 | **75,63 / 14,59** *(+5,54°C / +6,9%)* |
| `BIM2_GSD3_T1_30M` | `DJI_M2EA` | 535,55 *(Sai lệch)* | 52,42 / 5,58 | **56,72 / 6,01** *(+4,30°C / +7,7%)* |
| `TT12_GSD1_T1` | `DJI_ZH20T` | 580,40 *(Sai lệch)* | 56,66 / 13,27 | **61,34 / 14,27** *(+4,68°C / +7,5%)* |

> *Ghi chú phương pháp luận & giới hạn đo (IEC TS 62446-3):* Các thông số môi trường mặc định `humidity = 70%`, `reflected_temp_c = 5.0°C` và trần `sdk_distance ≤ 25.0m` là giả thiết chuẩn hóa khi thiếu nhật ký khí tượng/tấm phản xạ ASTM E1862 tại hiện trường; kết quả phân hạng `CoA 2 / CoA 3` từ AI là **sàng lọc sơ bộ (*Preliminary CoA Screening*)** phục vụ ưu tiên O&M và cần kỹ sư xác nhận. Hệ số mũ quy đổi bức xạ Điều 7.4 áp dụng `x = 1,5` cho `SingleHotSpot` (cục bộ) và `x = 1,0` cho bất thường diện rộng (`MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`).

- **Triệt tiêu bậc nhất sai số `reflected_temp_c` trực tiếp trên `libdirp.dll`:** Khi `T_refl` quét `45°C` (`-20°C → +25°C`), `T_p99.8` tuyệt đối lệch `4,69°C` (`58,32°C → 53,63°C`), nhưng hiệu số vi sai `ΔT_measured = T_max - T_median` chỉ biến thiên **`0,65°C`** (`13,65°C → 14,30°C`, triệt tiêu **> 86%**).

![Đối sánh 3 phương pháp đọc nhiệt độ bằng Native DJI Thermal SDK](figures/thermal_3method_comparison.png)

---

## 5. Lệnh tái lập cục bộ
```bash
# Bước 1: Chuẩn hóa 3.000 ảnh / 12.390 nhãn 4 lớp YOLO-OBB & chia tập cách ly 15m
python modules/module2_uav_thermal_ai/preprocessing/thermal_label_standardizer.py

# Bước 2: Chạy unit test & benchmark đối sánh 3 phương pháp bằng Native DJI Thermal SDK
python modules/module2_uav_thermal_ai/preprocessing/verify_task1_5.py
```
