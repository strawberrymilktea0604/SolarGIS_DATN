# Đầu việc 1.2 (Module 1 — TV1): Quét `.gpkg` 4 Trang trại & Nội suy Vùng Pin Méo bằng PCA Khóa Hướng Từng Hàng + DBSCAN

## 1. Tóm tắt kết quả thực hiện
- Chuẩn hóa hệ trục nội tại $(\vec{u}, \vec{v})$ bằng **PCA khóa dấu theo hiệp phương sai từng hàng** kết hợp phân cụm không gian **`DBSCAN(eps=3.0m)`** xử lý triệt để trường hợp trùng `String_ID` giữa các bàn pin rời rạc (đặc biệt tại Thiên Tân 1.2).
- Bổ sung 2 lớp bảo vệ hình học & quang phổ: **cấm chồng đè `STRtree` ($\le 15\%$)** và **xác thực tỷ lệ pixel ảnh nền Ortho ($\ge 45\%$)** bên trong `aoi_boundary` (`rejected_raster = 0` trên cả 4 nhà máy).
- Toàn bộ **`148,899` tấm pin** (`140,026` gốc + `8,873` khôi phục) đạt chuẩn `EPSG:32649`, **`0` mã `module_id` trùng lặp**.

## 2. Bảng số liệu khảo sát 4 nhà máy
| Mã nhà máy | Góc PCA TB (°) | `du` (m) | `dv` (m) | Zíc-zắc | Tấm gốc QGIS | Tấm PCA bù | Tổng hoàn chỉnh | Trùng ID | Size `.gpkg` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `4.51°` | `1.904` | `0.96` | `0` | `36,544` | `+195` | **`36,739`** | `0` | `15.04 MB` |
| **TNDL** | `-0.38°` | `1.049` | `2.05` | `0` | `50,566` | `+324` | **`50,890`** | `0` | `21.94 MB` |
| **TT12** | `1.18°` | `1.04` | `2.05` | `0` | `31,780` | `+8,004` | **`39,784`** | `0` | `17.4 MB` |
| **BIM2** | `-0.62°` | `1.029` | `1.982` | `0` | `21,136` | `+350` | **`21,486`** | `0` | `8.28 MB` |
| **Tổng** | — | — | — | `0` | **`140,026`** | **`+8,873`** | **`148,899`** | **`0`** | **`62.66 MB`** |

Chi tiết số liệu: [metrics/audit_pca_summary.csv](metrics/audit_pca_summary.csv), [metrics/verification_results_task1_2.json](metrics/verification_results_task1_2.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Phân bố không gian tấm pin gốc & tấm pin vùng méo được khôi phục trên 4 trang trại
[figures/pca_gap_recovery_4plants.png]

### 3.2. Biểu đồ thống kê tỷ lệ khôi phục theo từng nhà máy
[figures/pca_recovery_bar_chart.png]

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\scripts\02_pca_gap_interp.py
python modules\module1_ortho_pipeline\scripts\05_generate_week1_reports.py
```
