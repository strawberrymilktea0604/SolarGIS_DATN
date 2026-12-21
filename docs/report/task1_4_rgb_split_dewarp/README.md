# Đầu việc 1.4 (Module 2 — AI 2A): Chia tập Ảnh lẻ RGB cách ly 15m & Khử méo ống kính

## 1. Tóm tắt kết quả thực hiện
- **Đối chiếu EXIF/XMP từ ảnh UAV gốc (`Dataset gốc`) sang bộ ảnh đã gán nhãn (`Datasethaslabel`):**
  - Khớp thành công **1.572 / 1.572 ảnh (100%, 0 lỗi)** trên 3 nhà máy (`TN19`, `TNDL`, `BIM2`), nhận diện **40 dải bay (`strip_id`)** cùng chỉ số thứ tự `strip_sequence_idx`.
  - Chuyển đổi toàn bộ tọa độ GPS (`EPSG:4326`) sang hệ tọa độ phẳng `EPSG:32649` (UTM Zone 49N) và tính đa giác **Camera Ground Footprint**.
- **Chia tập cách ly không gian 15m (`footprint_strict` — loại bỏ mọi ảnh có footprint chạm dải đệm 15m):**
  - Đảm bảo **0% chồng lấn footprint** giữa Train / Valid / Test.
  - Khoảng cách thực địa tối thiểu giữa các footprint:
    - `TN19`: Train–Valid = **16,05m**, Valid–Test = **15,88m**
    - `TNDL` (gộp chung 30m + 35m): Train–Valid = **15,49m**, Valid–Test = **15,55m**
    - `BIM2`: Train–Valid = **15,91m**, Valid–Test = **15,93m**
  - Tập giữ lại chính thức: **966 ảnh** (**Train: 577 / 59,73%**, **Valid: 145 / 15,01%**, **Test: 244 / 25,26%**); loại bỏ trong dải đệm 15m: **606 ảnh**.
- **Khử méo ống kính (`DewarpFlag`, Gốc tâm ảnh `(W/2, H/2)`, `SonarPanel.xml` fallback & `P=K` trong `cv2.undistortPoints`):**
  - Toàn bộ `1.572 / 1.572` ảnh `_W.JPG` trong tập dữ liệu khảo sát thực địa đều đã được camera DJI bật khử méo nội tại (`DewarpFlag = 1`, `dewarp_applied_in_camera = True` trong `split_manifest_15m.csv`); đồng thời pipeline hỗ trợ sẵn nhánh dự phòng tự động phát hiện ảnh thiếu thẻ XMP `DewarpFlag` hoặc có `DewarpFlag = 0` khi xuất ảnh gốc để khử méo bằng `cv2.undistortPoints(..., P=K)`.
  - Kiểm thử tự động cho nhánh `DewarpFlag = 0` (`DJI_ZH20T`):
    - `cv2.undistortPoints(..., P=K)`: **RMSE = `0.00000 px`** (`< 0.05 px`)
    - Nếu thiếu `P=K` (`P=None`): sai số **`797.9 px`** (toàn bộ đỉnh OBB bị đưa về miền tọa độ chuẩn hóa camera `[-0.5, 0.5]`).
    - Kiểm chứng trực quan trên ảnh pin thực tế với méo ống kính mạnh `k1 = -0.18`: **RMSE = `0.00337 px`**.

> *Ghi chú phạm vi & giới hạn dữ liệu (Task 1.4):*
> 1. Bộ dữ liệu RGB tiền sơ khai (`Datasethaslabel`) hiện chỉ gồm **3 nhà máy (`TN19`, `TNDL`, `BIM2`)**, **chưa có `TT12`**; do đó `TT12` đóng vai trò tập đánh giá *zero-shot domain shift* cho mô hình `AI 2A`.
> 2. Toàn bộ ảnh thực địa đều đã bật khử méo trong camera (`DewarpFlag = 1`); nhánh mã nguồn `cv2.undistortPoints(..., P=K)` (`DewarpFlag = 0`) được kiểm chứng trên ca **mô phỏng méo tổng hợp** (*defensive code path*, chưa có ảnh thực `DewarpFlag = 0` để kiểm chứng đầu-cuối).

---

## 2. Bảng khảo sát độ nhạy dải đệm (`5m` / `10m` / `15m` / `20m`)

| Chế độ | Dải đệm | Ảnh giữ lại | Loại bỏ (%) | Train (%) | Valid (%) | Test (%) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`footprint_strict`** *(Chuẩn 1.4)* | 5m | 1.081 | 491 (31,23%) | 645 (59,67%) | 163 (15,08%) | 273 (25,25%) |
| **`footprint_strict`** *(Chuẩn 1.4)* | 10m | 1.014 | 558 (35,50%) | 610 (60,16%) | 152 (14,99%) | 252 (24,85%) |
| **`footprint_strict`** *(Chính thức)* | **15m** | **966** | **606 (38,55%)** | **577 (59,73%)** | **145 (15,01%)** | **244 (25,26%)** |
| **`footprint_strict`** *(Chuẩn 1.4)* | 20m | 893 | 679 (43,19%) | 537 (60,13%) | 134 (15,01%) | 222 (24,86%) |
| `center_only` *(Đối chiếu)* | 15m | 1.389 | 183 (11,64%) | 833 (59,97%) | 208 (14,97%) | 348 (25,05%) |

Chi tiết số liệu: [metrics/buffer_sensitivity_table.csv](metrics/buffer_sensitivity_table.csv), [metrics/buffer_sensitivity_report.json](metrics/buffer_sensitivity_report.json), [metrics/split_manifest_15m.csv](metrics/split_manifest_15m.csv), [metrics/verification_results.json](metrics/verification_results.json).

---

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Bản đồ Camera Ground Footprint & dải đệm 15m (3 nhà máy)
![Bản đồ phân chia không gian cách ly 15m](figures/spatial_split_15m_map.png)

### 3.2. Kiểm chứng khử méo ống kính (`W/2, H/2`) & `cv2.undistortPoints(..., P=K)` vs `P=None`
![Kiểm chứng khử méo ống kính P=K](figures/dewarp_undistort_pk_verification.png)

### 3.3. Kiểm chứng nhãn YOLO-OBB trên ảnh thực tế (Train / Valid / Test)
![Kiểm chứng nhãn OBB thực tế](figures/obb_real_samples_overlay.png)

---

## 4. Lệnh tái lập cục bộ (Reproducibility)
*(Ảnh gốc và ảnh chia tập nằm tại `data/raw/` được `.gitignore` bỏ qua, không đẩy lên GitHub).*

```bash
# Bước 1: Tạo lại bộ dữ liệu chia tập cách ly 15m tại data/raw/Datasethaslabel_15m_split
python modules/module2_uav_thermal_ai/preprocessing/spatial_split_15m.py --split-mode footprint --buffer-m 15.0

# Bước 2: Chạy bộ kiểm thử tự động & xuất lại hình ảnh kiểm chứng
python modules/module2_uav_thermal_ai/preprocessing/verify_task1_4.py
```
