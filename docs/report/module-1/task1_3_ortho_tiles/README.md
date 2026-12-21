# Đầu việc 1.3 (Module 1 — TV1): Cắt mảnh Bản đồ Ortho `1024x1024` (YOLO-OBB) & Xuất `XYZ WebP / PMTiles`

## 1. Tóm tắt kết quả thực hiện
- Cắt trượt cửa sổ **`1024 x 1024` (chồng lấn `20%`, stride `819 px`)** trực tiếp từ 4 ảnh Ortho gốc độ phân giải cao, tự động tô đen vùng nằm ngoài `aoi_boundary` và vùng đa giác khác tập tại biên Block.
- Chia tập `Train / Val / Test` độc lập theo ranh giới `Block`, thu được **`927` mảnh ảnh gốc** (sau đó mở rộng thêm `50%` `SeamlineShift + ElasticTransform` ở Đầu việc 2.1).
- Xuất trọn bộ 4 gói bản đồ nền `.pmtiles` (`EPSG:3857`, `WEBP quality=85`) bằng `gdal2tiles.py --xyz --exclude -z 15-21`: tổng **`4,578` ô thực** đọc trực tiếp từ thư mục nhị phân PMTiles v3. So sánh **trên cùng phạm vi raster** (*apples-to-apples*): cờ `--exclude` loại **`22.01%`** ô viền rỗng trong dải `z15-21` (`5,870 → 4,578`), và kết hợp bỏ `z14 & z22` giảm tổng **`80.01%`** so với `22,899` ô `z14-22` không lọc (vượt mục tiêu `> 75%` trên cả 4 nhà máy). Tổng dung lượng chính xác **`77,810,578 B` = `77.81 MB`** thập phân (trung bình **`16.6 KiB/ô`** nhị phân, `1 KiB = 1.024 B`).
- Độ trễ phục vụ thực tế gói `.pmtiles` qua `HTTP 206 Range Requests` (đo tại [week7_hybrid_r2_benchmark.json](../../module-3/metrics/week7_hybrid_r2_benchmark.json)): Local NGINX đạt `P50 = 5,16 ms` (header 16 KB) / `6,00 ms` (chunk 32 KB); Cloudflare R2 public đạt `P50 = 317,20–318,57 ms`.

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

### 2.3. Thống kê hiệu quả cờ `--exclude -z 15-21` (cùng phạm vi raster) & 04 gói `PMTiles` bàn giao cho Module 3
| Mã nhà máy | Gói bàn giao | Ô bbox `z14-22` (cùng raster) | Ô bbox `z15-21` (cùng raster) | Ô THẬT trong `.pmtiles` (`header v3`) | `--exclude` bỏ (`z15-21`) | Giảm tổng vs `z14-22` | Dung lượng (`KiB/ô`) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `tn19_ortho.pmtiles` | `2,752` | `710` | **`625`** | **`-11.97%`** | **`-77.29%`** | **`12.72 MB`** (`19.87 KiB`) |
| **TNDL** | `tndl_ortho.pmtiles` | `5,083` | `1,301` | **`1,113`** | **`-14.45%`** | **`-78.1%`** | **`19.04 MB`** (`16.7 KiB`) |
| **TT12** | `tt12_ortho.pmtiles` | `6,615` | `1,686` | **`1,293`** | **`-23.31%`** | **`-80.45%`** | **`21.21 MB`** (`16.02 KiB`) |
| **BIM2** | `bim2_ortho.pmtiles` | `8,449` | `2,173` | **`1,547`** | **`-28.81%`** | **`-81.69%`** | **`24.85 MB`** (`15.69 KiB`) |
| **Tổng / TB** | **04 gói `.pmtiles` (`WEBP q=85`)** | **`22,899`** | **`5,870`** | **`4,578`** | **`-22.01%`** | **`-80.01%`** | **`77.81 MB`** (`16.6 KiB`) |

> *Ghi chú minh bạch số liệu & giới hạn (C1):* Số ô thực (`4,578` ô) và bbox raster (`5,870` ô ở `z15-21`, `22,899` ô ở `z14-22`) được giải mã trực tiếp từ **thư mục nhị phân PMTiles v3** trên đĩa để đảm bảo so sánh **cùng phạm vi raster** (*apples-to-apples*, khắc phục lỗi lệch phạm vi `bbox AOI` so với raster `BIM2`). Dung lượng tổng dùng hệ thập phân (`77,810,578 B = 77.81 MB`, cộng từng số làm tròn là `77.82 MB`), còn dung lượng TB/ô dùng hệ nhị phân (`16.6 KiB/ô = 77,810,578 / 4,578 / 1024`). Bộ dữ liệu `927` mảnh gốc V3 có tỷ lệ `77.9% Train / 7.3% Val / 14.8% Test` (sai khác có chủ đích so với `60/15/25` do chia cứng theo ranh giới `Block` để đảm bảo `0%` rò rỉ không gian), trong đó `Val` lệch mẫu theo nhà máy (`TNDL = 2`, `BIM2 = 7`) và ảnh nền âm tính là `14/722 (1.94%)` do biên `aoi_boundary` ôm sát giàn pin.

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
