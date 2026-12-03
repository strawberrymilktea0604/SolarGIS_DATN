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
| **TN19** | `-0.36°` | `1.904` | `0.96` | `4` | `0` | `36,544` | `+195` | **`36,739`** | `1..36,739` | `14.82 MB` |
| **TNDL** | `-0.47°` | `1.049` | `2.05` | `0` | `0` | `50,566` | `+259` | **`50,825`** | `58,158..108,982` | `21.63 MB` |
| **TT12** | `-0.53°` | `1.04` | `2.05` | `13` | `0` | `31,778` | `+5,219` | **`36,997`** | `108,983..145,979` | `15.2 MB` |
| **BIM2** | `-0.64°` | `1.029` | `1.982` | `1` | `0` | `21,136` | `+282` | **`21,418`** | `36,740..58,157` | `8.24 MB` |
| **Tổng** | — | — | — | **`18`** | `0` | **`140,024`** | **`+5,955`** | **`145,979`** | **`1..145,979`** | **`59.89 MB`** |

Chi tiết số liệu: [metrics/audit_pca_summary.csv](metrics/audit_pca_summary.csv), [metrics/verification_results_task1_2.json](metrics/verification_results_task1_2.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Phân bố không gian tấm pin gốc & tấm pin vùng méo được khôi phục trên 4 trang trại
![Phân bố không gian tấm pin gốc và tấm pin vùng méo khôi phục bởi PCA trên 4 trang trại](figures/pca_gap_recovery_4plants.png)

### 3.2. Biểu đồ thống kê tỷ lệ khôi phục theo từng nhà máy
![Biểu đồ thống kê tấm pin gốc và tấm pin khôi phục vùng méo trên 4 nhà máy](figures/pca_recovery_bar_chart.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\scripts\02_pca_gap_interp.py
python modules\module1_ortho_pipeline\scripts\05_generate_week1_reports.py
```
