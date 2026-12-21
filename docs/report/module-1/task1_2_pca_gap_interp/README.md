# Đầu việc 1.2 (Module 1 — TV1): Quét `.gpkg` 4 Trang trại & Nội suy Vùng Pin Méo bằng PCA Khóa Hướng Từng Hàng + DBSCAN

## 1. Tóm tắt kết quả thực hiện
- Chuẩn hóa hệ trục nội tại $(\vec{u}, \vec{v})$ bằng **PCA khóa dấu theo hiệp phương sai từng hàng (`Row-Wise Covariance`)** kết hợp phân cụm không gian **`DBSCAN(eps=3.0m)`**:
  - Tự động phát hiện và đảo dấu chính xác **`18` dãy bàn pin đánh số `ID_Pin` ngược chiều Đông → Tây** (`4` dãy tại `TN19`, `13` dãy tại `TT12`, `1` dãy tại `BIM2`), đưa góc nghiêng vật lý trung vị của cả 4 nhà máy về chuẩn Đông–Tây (`-0.36°` đến `-0.64°`).
  - Tách sạch các cụm bàn pin rời rạc bị đặt trùng `String_ID` tại Thiên Tân 1.2.
- Bổ sung 3 lớp bảo vệ hình học & quang phổ: **khử trùng lặp đa giác gốc bằng `cKDTree` (`< 0.35m`)**, **cấm chồng đè cấp toàn nhà máy (`STRtree` + `plant_new_geoms`, $\le 15\%$)** và **xác thực tỷ lệ pixel ảnh nền Ortho ($\ge 45\%$)** bên trong `aoi_boundary` (`0` cặp trùng tâm `< 0.35m` trên cả 4 nhà máy).
- Toàn bộ **`145,979` tấm pin** (`140,024` gốc + `5,955` khôi phục) đạt chuẩn `EPSG:32649`, **`0` mã `module_id` trùng lặp**, chuẩn hóa 100% về định dạng `{plant}_block{B}_string{S}_{seq:05d}` và đồng bộ cứng khóa nguyên toàn cục **`mvt_id = 1..145,979`** với PostGIS & `spatial_grid_index`.

## 2. Bảng số liệu khảo sát 4 nhà máy
| Mã nhà máy | Góc PCA TB (°) | `du` (m) | `dv` (m) | Dãy ngược chiều | Zíc-zắc | Tấm gốc QGIS | Tấm PCA bù | Tổng hoàn chỉnh | Dải `mvt_id` | Size `.gpkg` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `-0.36°` | `1.904` | `0.96` | `4` | `0` | `36,544` | `+195` | **`36,739`** | `1..36,739` | `15.16 MB` |
| **TNDL** | `-0.47°` | `1.049` | `2.05` | `0` | `0` | `50,566` | `+259` | **`50,825`** | `58,158..108,982` | `22.60 MB` |
| **TT12** | `-0.53°` | `1.04` | `2.05` | `13` | `0` | `31,778` | `+5,219` | **`36,997`** | `108,983..145,979` | `15.2 MB` |
| **BIM2** | `-0.64°` | `1.029` | `1.982` | `1` | `0` | `21,136` | `+282` | **`21,418`** | `36,740..58,157` | `8.24 MB` |
| **Tổng** | — | — | — | **`18`** | `0` | **`140,024`** | **`+5,955`** | **`145,979`** | **`1..145,979`** | **`61.20 MB`** |

Chi tiết số liệu: [metrics/audit_pca_summary.csv](metrics/audit_pca_summary.csv), [metrics/verification_results_task1_2.json](metrics/verification_results_task1_2.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Phân bố không gian tấm pin gốc & tấm pin vùng méo được khôi phục trên 4 trang trại
![Phân bố không gian tấm pin gốc và tấm pin vùng méo khôi phục bởi PCA trên 4 trang trại](figures/pca_gap_recovery_4plants.png)

### 3.2. Biểu đồ thống kê tỷ lệ khôi phục theo từng nhà máy
![Biểu đồ thống kê tấm pin gốc và tấm pin khôi phục vùng méo trên 4 nhà máy](figures/pca_recovery_bar_chart.png)

## 4. Kiểm toán Mẫu Độc lập Phần bù `TT12` (`+5,219` tấm PCA vs `5,544` ứng viên ONNX trên ảnh Ortho Z21)

Do riêng nhà máy `TT12` đóng góp **`5,219 / 5,955` (`87,64%`)** tổng số tấm khôi phục của toàn bộ V3, nhóm thực hiện kiểm toán mẫu phân tầng độc lập theo toàn bộ 8 Block (`Block1..Block8`, `N = 80`, `seed = 42`) kết hợp kiểm tra trực quan 100% từng đa giác chồng trực tiếp lên ảnh nền Ortho `Z21` (`data/artifacts/tt12_ortho.pmtiles`) và đối chiếu chéo với bộ phát hiện thị giác độc lập AI 1 ONNX (`tt12_ai1_onnx_preds.gpkg`, `tt12_onnx_completed.gpkg`):

| Nhóm kiểm định (`TT12`) | Quy mô mẫu / Tổng thể | Đạt ngưỡng phổ Ortho `Z21` ($\ge 45\%$) | Xác nhận chéo bởi AI 1 ONNX (`IoU ≥ 0,30` hoặc `d ≤ 0,524 m`) | **Visual Precision (Kiểm tra trực quan 100% ảnh Ortho)** | Ghi chú định tính |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Tổng thể PCA V3 (`TT12`)** | `5,219` tấm | `100%` (tích hợp cổng lọc Task 1.2) | `4,515 / 5,219` (**`86,51%`** $\le 0,524\text{ m}$; **`94,46%`** $\le 1,00\text{ m}$) | — | Khớp hình học & thị giác rất cao trên toàn nhà máy |
| **Mẫu phân tầng PCA V3 (`seed=42`)** | **`80` tấm** (`Block1..Block8`) | **`80 / 80` (`100,0%`)** (`TB = 78,52%`) | **`71 / 80` (`88,75%`)** (`Median Skew-IoU = 0,7848`) | **`79 / 80 = 98,75%`** *(95% Wilson CI: `93,25%–99,78%`)* | Duy nhất `1/80` ca FP (`#65`, `tt12_block7_string11_42515`: bóng tối khe hở kỹ thuật `px=47%`); ngược lại `8/80` ca vùng méo seamline nặng ONNX bỏ sót nhưng PCA khôi phục đúng tấm thật |
| **Mẫu phân tầng ONNX-only dư (`+325` chênh lệch)** | **`20` tấm** (từ `1,043` ứng viên ONNX không khớp PCA $\le 0,524\text{ m}$) | `16 / 20` (`80,0%`) (`TB = 69,25%`) | `19 / 20` (`95,0%`) | **`16 / 20 = 80,0%`** (`4/20` ca FP bóng đổ/mép đất/vũng nước) | Lý giải định lượng vì sao giữ **PCA V3 (`145,979`)** làm lưới chuẩn PostGIS và đặt ONNX (`146,240`) ở vai trò ứng viên hỗ trợ |

- Số liệu từng tấm: [metrics/tt12_stratified_80_sample_audit.csv](metrics/tt12_stratified_80_sample_audit.csv), [metrics/tt12_stratified_80_sample_audit.json](metrics/tt12_stratified_80_sample_audit.json).
- Ảnh kiểm chứng trực quan 80 tấm (`#01–#40` & `#41–#80`):
  - [figures/tt12_pca_80sample_audit_sheet1.png](figures/tt12_pca_80sample_audit_sheet1.png)
  - [figures/tt12_pca_80sample_audit_sheet2.png](figures/tt12_pca_80sample_audit_sheet2.png)

> *Ghi chú giới hạn diễn giải (C1):* `TN19` lắp ngang (`Landscape: du = 1.904 m, dv = 0.960 m`), còn `TNDL`, `TT12`, `BIM2` lắp đứng (`Portrait: du ≈ 1.03–1.05 m, dv ≈ 1.98–2.05 m`). Con số `Visual Precision = 79/80 (98.75%)` là kết quả kiểm toán mẫu phân tầng `N = 80` (`95% Wilson CI: 93.25%–99.78%`), **không suy rộng tuyệt đối** cho toàn bộ `5,219` tấm khôi phục của `TT12`.

## 5. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\scripts\02_pca_gap_interp.py
python modules\module1_ortho_pipeline\scripts\05_generate_week1_reports.py
python modules\module1_ortho_pipeline\scripts\17_audit_tt12_pca_vs_onnx_sample.py
```
