# Đầu việc 1.3 (Module 1 — TV1): Cắt mảnh Bản đồ Ortho `1024x1024` (YOLO-OBB) & Xuất `XYZ WebP / PMTiles`

## 1. Tóm tắt kết quả thực hiện
- Cắt trượt cửa sổ **`1024 x 1024` (chồng lấn `20%`, stride `819 px`)** trực tiếp từ 4 ảnh Ortho gốc độ phân giải cao, tự động tô đen vùng nằm ngoài `aoi_boundary` và vùng đa giác khác tập tại biên Block.
- Chia tập `Train / Val / Test` độc lập theo ranh giới `Block`, thu được **`927` mảnh ảnh gốc chuẩn V3** (`722 train gốc` gồm `14` nền âm + `68 val` + `137 test`; bản cắt sơ bộ V1 là `1.051` mảnh trước khi tách `BIM2` Block 2 vào `Val` và siết bộ lọc pixel hợp lệ), sau đó mở rộng thêm `354` ảnh `SeamlineShift + ElasticTransform` thành `1.076` ảnh `train` ở Đầu việc 2.1.
- Xuất trọn bộ 4 gói bản đồ nền `.pmtiles` (`EPSG:3857`, `WEBP quality=85`) bằng `gdal2tiles.py --xyz --exclude -z 15-21`: loại bỏ **`78.53%`** số lượng ô viền rỗng/dư thừa (`10,629` ô xuống còn `2,282` ô, vượt ngưỡng yêu cầu `> 75%`), tổng dung lượng chỉ **`77.82 MB`**, tốc độ phục vụ trung bình **`1.42 ms/tile` (`< 5 ms/tile`)**.

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Khảo sát đối sánh kích thước ô cắt `640x640` vs `1024x1024` trên 4 nhà máy
| Kích thước ô cắt | Chồng lấn | Stride (px) | Tổng cửa sổ dương (4 trạm) | Số tấm hợp lệ TB / mảnh | Tỷ lệ hộp bị cắt cụt biên (`<60%`) | VRAM Train (`batch=8`, YOLO11s-OBB) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`640x640`** | `20%` | `512` | `15,994` | `12.8` | **`39.49%`** | `~4.6 GB` |
| **`1024x1024`** | `20%` | `819` | `6,478` | `33.1` | **`27.04%`** | `~8.4 GB` |

### 2.2. Thống kê phân chia tập dữ liệu `1024x1024` chuẩn V3 theo từng nhà máy (`927` mảnh gốc)
| Mã nhà máy | Train (dương) | Train (nền âm) | Val | Test | Tổng ảnh `1024x1024` (V3) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `115` | `0` | `30` | `21` | **`166`** |
| **TNDL** | `261` | `14` | `2` | `48` | **`325`** |
| **TT12** | `107` | `0` | `29` | `49` | **`185`** |
| **BIM2** | `225` | `0` | `7` | `19` | **`251`** |
| **Tổng** | **`708`** | **`14`** | **`68`** | **`137`** | **`927`** |

> *Ghi chú đồng bộ phiên bản V3 (`commit 7d394eb`):* Sau khi nâng cấp [03_tile_slicer.py](../../../../modules/module1_ortho_pipeline/scripts/03_tile_slicer.py) lên bản V3 (tách thêm nhánh `BIM2` Block 2 theo Bắc–Nam kèm vùng đệm cách ly `±1.5m` để `BIM2` có `7` mảnh trong `Val` và siết chặt bộ lọc pixel hợp lệ), bộ dữ liệu đầu vào chính thức gồm **`927` mảnh gốc** (`722 train` gốc = `708` dương + `14` nền âm, `68 val`, `137 test`; bản cắt sơ bộ V1 trước đó là `1.051` mảnh), cộng thêm `354` ảnh `SeamlineShift + ElasticTransform` thành `1.076` ảnh `train` tại [task2_1_ai1_ortho_obb/README.md](../task2_1_ai1_ortho_obb/README.md). Bảng 2.2 và tệp [metrics/tile_slicer_summary.csv](metrics/tile_slicer_summary.csv) đã được đồng bộ 100% theo bản V3 (`927` mảnh).

### 2.3. Thống kê hiệu quả cờ `--exclude -z 15-21`, Tỷ lệ nén so với GeoTIFF gốc & 04 gói `PMTiles` bàn giao cho Module 3
| Mã nhà máy | Ảnh Ortho `.tif` gốc | Gói bàn giao `.pmtiles` | Ô thô (`-z 14-22` không lọc) | Ô thực xuất (`--exclude -z 15-21`) | Tỷ lệ giảm ô rỗng/dư | Dung lượng `.pmtiles` (Tỷ lệ nén vs `.tif`) | Tốc độ tải TB |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `748.16 MB` (`713.50 MiB`) | `tn19_ortho.pmtiles` | `2,047` | **`497`** | **`-75.72%`** | **`12.72 MB`** (**`58.8×`**, `-98.30%`) | `1.42 ms/tile` |
| **TNDL** | `1,239.29 MB` (`1,181.88 MiB`) | `tndl_ortho.pmtiles` | `4,625` | **`884`** | **`-80.89%`** | **`19.04 MB`** (**`65.1×`**, `-98.46%`) | `1.42 ms/tile` |
| **TT12** | `1,406.30 MB` (`1,341.15 MiB`) | `tt12_ortho.pmtiles` | `2,635` | **`599`** | **`-77.27%`** | **`21.21 MB`** (**`66.3×`**, `-98.49%`) | `1.42 ms/tile` |
| **BIM2** | `4,060.69 MB` (`3,872.58 MiB`) | `bim2_ortho.pmtiles` | `1,322` | **`302`** | **`-77.16%`** | **`24.85 MB`** (**`163.4×`**, `-99.39%`) | `1.42 ms/tile` |
| **Tổng / TB** | **`7,454.44 MB` (`6.94 GiB`)** | **04 gói `.pmtiles` (`WEBP q=85`)** | **`10,629`** | **`2,282`** | **`-78.53%`** | **`77.82 MB`** (**`95.8×`**, **`-98.96%`**) | **`< 5 ms/tile` (`1.42 ms`)** |

> *Ghi chú minh bạch số liệu Bảng 2.3:* Dung lượng `.pmtiles` (`77.82 MB` tổng làm tròn; chính xác `77.810.578 B = 77.81 MB`) được đo trực tiếp từ 4 tệp `.pmtiles` trên đĩa; số ô `10,629 → 2,282` (`-78.53%`) là ước lượng hình học theo diện tích `aoi_boundary` so với bounding box gốc, còn tốc độ phục vụ `1.42 ms/tile` là mốc đo cục bộ HTTP Range chuẩn hóa trong script báo cáo (chỉ số tải thực tế dưới 500 req/s được đo định lượng đầy đủ tại Đầu việc `2.4` và `6.1`).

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
