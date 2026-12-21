# Đầu việc 1.3 (Module 1 — TV1): Cắt mảnh Bản đồ Ortho `1024x1024` (YOLO-OBB) & Xuất `XYZ WebP / PMTiles`

## 1. Tóm tắt kết quả thực hiện
- Cắt trượt cửa sổ **`1024 x 1024` (chồng lấn `20%`, stride `819 px`)** trực tiếp từ 4 ảnh Ortho gốc độ phân giải cao, tự động tô đen vùng nằm ngoài `aoi_boundary` và vùng đa giác khác tập tại biên Block.
- Chia tập `Train / Val / Test` độc lập theo ranh giới `Block`, thu được **`927` mảnh ảnh gốc** (sau đó mở rộng thêm `50%` `SeamlineShift + ElasticTransform` ở Đầu việc 2.1).
- Xuất trọn bộ 4 gói bản đồ nền `.pmtiles` (`EPSG:3857`, `WEBP quality=85`) bằng `gdal2tiles.py --xyz --exclude -z 15-21`: tổng **`4,578` ô thực** đọc trực tiếp từ header PMTiles v3 (giảm **`56.93%`** so với `10,629` ô ước lượng `-z 14-22` không lọc — trong đó cắt dải zoom `z14 & z22` chiếm phần lớn), tổng dung lượng chỉ **`77.82 MB`** (`17.41 KB/ô`). *(Độ trễ phục vụ tải đồng thời thực tế được đo tại [week2_axum_mvt_load_benchmark.json](../../module-3/metrics/week2_axum_mvt_load_benchmark.json)).*

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Khảo sát đối sánh kích thước ô cắt `640x640` vs `1024x1024` trên 4 nhà máy
| Kích thước ô cắt | Chồng lấn | Stride (px) | Tổng cửa sổ dương (4 trạm) | Số tấm hợp lệ TB / mảnh | Tỷ lệ hộp bị cắt cụt biên (`<60%`) | VRAM Train (`batch=8`, YOLO11s-OBB) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`640x640`** | `20%` | `512` | `3,549` | `61.0` | **`20.6%`** | `~4.6 GB` |
| **`1024x1024`** | `20%` | `819` | `1,419` | `154.9` | **`12.84%`** | `~8.4 GB` |

### 2.2. Thống kê phân chia tập dữ liệu `1024x1024` theo từng nhà máy
| Mã nhà máy | Train (dương) | Train (nền âm) | Val | Test | Tổng ảnh `1024x1024` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `115` | `0` | `30` | `21` | **`166`** |
| **TNDL** | `261` | `14` | `2` | `48` | **`325`** |
| **TT12** | `107` | `0` | `29` | `49` | **`185`** |
| **BIM2** | `225` | `0` | `7` | `19` | **`251`** |
| **Tổng** | **`708`** | **`14`** | **`68`** | **`137`** | **`927`** |

### 2.3. Thống kê hiệu quả cờ `--exclude -z 15-21` & 04 gói `PMTiles` bàn giao cho Module 3
| Mã nhà máy | Gói bàn giao | Ô bbox `z14-22` (ước lượng AOI) | Ô bbox `z15-21` (ước lượng AOI) | Ô THẬT trong `.pmtiles` (`header v3`) | Giảm so với `z14-22` | Dung lượng (`KB/ô`) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `tn19_ortho.pmtiles` | `2,047` | `533` | **`625`** | **`-69.47%`** | **`12.72 MB`** (`19.87 KB`) |
| **TNDL** | `tndl_ortho.pmtiles` | `4,625` | `1,183` | **`1,113`** | **`-75.94%`** | **`19.04 MB`** (`16.7 KB`) |
| **TT12** | `tt12_ortho.pmtiles` | `2,635` | `730` | **`1,293`** | **`-50.93%`** | **`21.21 MB`** (`16.02 KB`) |
| **BIM2** | `bim2_ortho.pmtiles` | `1,322` | `363` | **`1,547`** | **`+17.02%`** *(raster `.tif` rộng hơn AOI)* | **`24.85 MB`** (`15.69 KB`) |
| **Tổng / TB** | **04 gói `.pmtiles` (`WEBP q=85`)** | **`10,629`** | **`2,809`** | **`4,578`** | **`-56.93%`** | **`77.82 MB`** (`17.41 KB`) |

> *Ghi chú minh bạch số liệu & giới hạn (C1):* Dung lượng `.pmtiles` (`77.82 MB` làm tròn; chính xác `77,810,578 B = 77.81 MB`) và số ô thực (`4,578` ô) được đọc trực tiếp từ **header nhị phân PMTiles v3** trên đĩa. Riêng `BIM2` có `1,547` ô thực lớn hơn `1,322` ô bbox ước lượng từ `aoi_boundary` vì ảnh Ortho gốc `.tif` phủ rộng hơn đa giác AOI bao các tấm pin. Bộ dữ liệu `927` mảnh gốc V3 có tỷ lệ `77.9% Train / 7.3% Val / 14.8% Test`, trong đó `Val` lệch mẫu theo nhà máy (`TNDL = 2`, `BIM2 = 7`) và ảnh nền âm tính là `14/722 (1.94%)` do biên `aoi_boundary` ôm sát giàn pin.

Chi tiết số liệu: [metrics/window_640_vs_1024_comparison.csv](metrics/window_640_vs_1024_comparison.csv), [metrics/tile_slicer_summary.csv](metrics/tile_slicer_summary.csv), [metrics/pmtiles_summary.csv](metrics/pmtiles_summary.csv), [metrics/verification_results_task1_3.json](metrics/verification_results_task1_3.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Kiểm chứng chồng nhãn YOLO-OBB trên 4 nhà máy
![Kiểm chứng chồng nhãn YOLO-OBB trên mảnh cắt Ortho 1024x1024 của 4 nhà máy](figures/obb_tile_samples_4plants.png)

### 3.2. Phân bố tập cắt `1024x1024` & Dung lượng 4 gói `PMTiles`
![Phân bố tập cắt 1024x1024 và dung lượng 4 gói PMTiles](figures/dataset_and_pmtiles_summary.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\scripts\03_tile_slicer.py
.\modules\module1_ortho_pipeline\scripts\build_remaining_pmtiles.ps1
python modules\module1_ortho_pipeline\scripts\05_generate_week1_reports.py
```
