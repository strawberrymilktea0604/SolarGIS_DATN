# Đầu việc 7.0B-Geo (Tuần 7 — Module 1 / TV1): Phân Tích Non-IID 04 Nhà Máy Cho Thiết Kế PFL, Đồng Bộ Kiểm Toán `TT12` & Kiểm Chứng Trực Quan `Warped UAV over Ortho Z21`

## 1. Tóm tắt Kết quả Nhánh Mở rộng `7.0B-Geo` (Bảo toàn 100% Baseline V3 & ERD 7 Bảng)
1. **Định lượng Hồ sơ Non-IID Không gian giữa 04 Client Nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`):**
   - **Dị biệt Hình học (Layout Shift):** `TN19` bố trí tấm pin dạng **Landscape** ($\Delta u = 1,904\text{ m}, \Delta v = 0,960\text{ m}$, tỷ lệ `1,983`), trong khi 3 nhà máy còn lại (`BIM2`, `TNDL`, `TT12`) bố trí dạng **Portrait** ($\Delta u \approx 1,029–1,049\text{ m}, \Delta v \approx 1,982–2,050\text{ m}$, tỷ lệ `0,507–0,519`).
   - **Dị biệt Cảm biến & Quang phổ Nền đất (Domain Shift):** `BIM2` bay bằng `DJI_P1 (100m, 1,25 cm/px)` kết hợp `DJI_M2EA (Non-RTK 20/30m)` có độ sáng trung bình nền Ortho **`126,19`** (`ExG = +0,0058`), thấp hơn **`-45,39`** đơn vị so với `TT12` (`DJI_ZH20T 87m`, độ sáng **`171,58`**).
   - **Dị biệt Biến dạng Đường ghép & Tải lượng Lỗi (Quantity Skew):** `TT12` chịu **`14,11%`** méo đường ghép (`+5.219` tấm khôi phục, `13` dãy ngược chiều — gấp `~27×` so với `TNDL` `0,51%`); đồng thời số lỗi nhiệt thực địa Tuần 6 (`V6.3`) phân bố cực lệch (**tổng `133` bản ghi:** `TN19: 116`, `BIM2: 12`, `TNDL: 5`, `TT12: 0`), chứng minh cơ sở khoa học cho kiến trúc **Cross-Silo PFL (`FedPer / FedBN`)** của TV2.
2. **Đồng bộ Kiểm toán Mẫu Phân tầng Độc lập `TT12`:**
   - Từ `tt12_stratified_80_sample_audit.csv` (`17_audit_tt12_pca_vs_onnx_sample.py`): nhánh khôi phục **PCA V3** đạt **`79/80 = 98,75%`** *Visual Precision* so với **`16/20 = 80,00%`** của ứng viên ONNX-only dư (*lưu ý: hai mẫu có cỡ mẫu khác nhau `N=80` vs `N=20`, không coi là phép so sánh đối đầu ngang hàng*).
3. **Kiểm chứng Trực quan Tầng 1 (`Warped UAV RGB over Ortho Z21`):**
   - Hoàn thành **`8/8` ca đối chiếu** trải đều cả **4/4 nhà máy** (`TN19`, `BIM2`, `TNDL`, `TT12`) qua tiền chiếu vật lý `build_pinhole_prior_px_to_utm` + tinh chỉnh 2 tầng `Masked NCC -> ECC Euclidean -> ECC Affine` (`ECC = 0,1943 – 0,4157`).
   - *Lưu ý phương pháp luận:* Đây là **kiểm chứng trực quan Tầng 1** (không thay thế sai số tọa độ độc lập `ICPs` Tuần 4–5); `target_module_id` hiện chọn theo tấm pin gần tâm EXIF GPS nhất. Hai ca dưới ngưỡng `ECC < 0,30` gồm `TN19_DJI_20260411083012_0070_W.JPG` (`ECC = 0,1943`, `Δshift = 872,2 cm`, lệch bậc thang trên bàn cờ) và `BIM2_DJI_0047_W.JPG` (`ECC = 0,2403`, `Δshift = 610,2 cm`) được **tách riêng làm ca chẩn đoán tương quan yếu**; `6/8` ca còn lại đều đạt `ECC ≥ 0,30` (4 ca đại diện trong Gallery đều đạt `ECC ≥ 0,30`).

---

## 2. Ma trận Hồ sơ Non-IID 04 Client Nhà máy (`non_iid_4plants_profile.csv`)

| Client PFL | Cảm biến Ortho / Nhiệt | Bố trí & Bước lưới ($\Delta u \times \Delta v$) | Tổng tấm V3 (Khôi phục PCA) | Méo Seamline (%) | Luminance TB (`ExG`) | Lỗi thật W6 (`CoA2/3`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **`Client_1_TN19`** | `DJI_ZH20T (87m, 2,94 cm/px)` / `ZH20T RTK (31/35/42m)` | `Landscape` (`1,904 × 0,960 m`) | `36.739` (`+195`) | `0,53%` | `161,24` (`+0,0287`) | `116` (`107 / 9`) |
| **`Client_2_BIM2`** | `DJI_P1 (100m, 1,25 cm/px)` / `M2EA Non-RTK (20/30m)` | `Portrait` (`1,029 × 1,982 m`) | `21.418` (`+282`) | `1,32%` | `126,19` (`+0,0058`) | `12` (`12 / 0`) |
| **`Client_3_TNDL`** | `DJI_ZH20T (87m, 2,94 cm/px)` / `ZH20T RTK (30/35m)` | `Portrait` (`1,049 × 2,050 m`) | `50.825` (`+259`) | `0,51%` | `165,08` (`+0,0246`) | `5` (`4 / 1`) |
| **`Client_4_TT12`** | `DJI_ZH20T (87m, 2,94 cm/px)` / `ZH20T RTK (39m HardAGC)` | `Portrait` (`1,040 × 2,050 m`) | `36.997` (`+5.219`) | **`14,11%`** | `171,58` (`+0,0225`) | `0` (`0 / 0`) |

![Phân bố Non-IID 4 nhà máy và kiểm toán TT12](figures/fig1_non_iid_4plants_distribution.png)

---

## 3. Bảng & Gallery Kiểm chứng Trực quan `Warped UAV RGB over Ortho Z21` (`visual_overlay_cases_summary.csv`)

| Nhà máy | Ảnh lẻ UAV gốc (`_W.JPG`) | Độ cao / Pitch | Mã `module_id` đích | Số tấm trong khung | `ECC` | Dịch chuyển tinh chỉnh |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: |
| **TN19** | `DJI_20260411083008_0068_W.JPG` | `31,01 m` / `-88,7°` | `tn19_block2_string1_04706` | `395` | **`0,4157`** | `557,4 cm` |
| **TN19** | `DJI_20260411083012_0070_W.JPG` *(chẩn đoán ECC yếu)* | `31,01 m` / `-88,7°` | `tn19_block2_string1_04701` | `415` | `0,1943` | `872,2 cm` |
| **BIM2** | `DJI_0047_W.JPG` | `29,89 m` / `-90,0°` | `bim2_block1_string23_18915` | `353` | `0,2403` | `610,2 cm` |
| **BIM2** | `DJI_0049_W.JPG` | `29,90 m` / `-90,0°` | `bim2_block1_string23_18700` | `324` | **`0,3015`** | `347,8 cm` |
| **TNDL** | `DJI_20260411145705_0001_W.JPG` | `34,06 m` / `-90,5°` | `tndl_block4_string1_21101` | `184` | **`0,3723`** | `416,5 cm` |
| **TNDL** | `DJI_20260411145721_0009_W.JPG` | `29,98 m` / `-90,5°` | `tndl_block4_string1_21124` | `288` | `0,3554` | `425,7 cm` |
| **TT12** | `DJI_20260412085447_0002_W.JPG` | `38,95 m` / `-90,1°` | `tt12_block4_string1_10612` | `498` | `0,3263` | `359,1 cm` |
| **TT12** | `DJI_20260412085449_0003_W.JPG` | `38,97 m` / `-90,1°` | `tt12_block4_string1_10612` | `462` | **`0,3404`** | `366,6 cm` |

![Gallery đối chiếu Warped UAV RGB trên nền Ortho Z21 của 4 nhà máy](figures/fig2_warped_uav_over_ortho_z21_gallery.png)

---

## 4. Lệnh Tái lập & Kiểm thử Tự động
```powershell
python modules/module1_ortho_pipeline/scripts/18_week7_non_iid_4plants_profile.py
python modules/module1_ortho_pipeline/scripts/19_week7_warped_uav_over_ortho_z21.py
pytest modules/module1_ortho_pipeline/tests/test_week7b_non_iid_and_overlay.py -v
```