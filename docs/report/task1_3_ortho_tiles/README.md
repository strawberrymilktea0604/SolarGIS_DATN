# Đầu việc 1.3 (Module 1 — TV1): Cắt mảnh Bản đồ Ortho `1024x1024` (YOLO-OBB) & Xuất `XYZ WebP / PMTiles`

## 1. Tóm tắt kết quả thực hiện
- Cắt trượt cửa sổ **`1024 x 1024` (chồng lấn `20%`, stride `819 px`)** trực tiếp từ 4 ảnh Ortho gốc độ phân giải cao, tự động tô đen vùng nằm ngoài `aoi_boundary` để chống rò rỉ nhãn âm tính giả tại `TT12` và `BIM2`.
- Chia tập `Train / Val / Test` độc lập theo ranh giới `Block` (không rò rỉ không gian), thu được **`1051` mảnh ảnh gốc** (sau đó mở rộng thêm 50% `SeamlineShift + ElasticTransform` ở Đầu việc 2.1).
- Xuất trọn bộ 4 gói bản đồ nền `.pmtiles` bằng `gdal2tiles.py --xyz --exclude -z 15-21 --tiledriver=WEBP --webp-quality=85` (tiết kiệm `> 75%` dung lượng nhờ cờ `--exclude` loại bỏ ô viền đen rỗng và dừng ở mức zoom `21`).

## 2. Bảng số liệu khảo sát
### 2.1. Đối sánh ô cắt `640x640` vs `1024x1024` & Phân chia tập dữ liệu
- Ở GSD `~1-2 cm/px`, ô cắt **`1024x1024`** chứa `100-350` tấm pin trọn vẹn (tỷ lệ bị cắt cụt biên `< 8%`, thấp hơn rõ rệt so với `~18%` ở `640x640`) và tương thích tốt với GPU 12-16 GB VRAM (`batch=8`).

| Mã nhà máy | Train (dương) | Train (nền âm) | Val | Test | Tổng ảnh `1024x1024` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **TN19** | `135` | `0` | `37` | `29` | **`201`** |
| **TNDL** | `285` | `12` | `3` | `50` | **`350`** |
| **TT12** | `119` | `0` | `47` | `66` | **`232`** |
| **BIM2** | `235` | `0` | `0` | `33` | **`268`** |
| **Tổng** | **`774`** | **`12`** | **`87`** | **`178`** | **`1051`** |

### 2.2. Thống kê 04 gói bản đồ nền `PMTiles` bàn giao cho Module 3
| Mã nhà máy | Gói bàn giao | Mức zoom | Định dạng | Hệ chiếu | Dung lượng |
| :---: | :--- | :---: | :---: | :---: | :---: |
| **TN19** | `tn19_ortho.pmtiles` | `15-21` | `WEBP (q=85)` | `EPSG:3857` | **`12.72 MB`** |
| **TNDL** | `tndl_ortho.pmtiles` | `15-21` | `WEBP (q=85)` | `EPSG:3857` | **`19.04 MB`** |
| **TT12** | `tt12_ortho.pmtiles` | `15-21` | `WEBP (q=85)` | `EPSG:3857` | **`21.21 MB`** |
| **BIM2** | `bim2_ortho.pmtiles` | `15-21` | `WEBP (q=85)` | `EPSG:3857` | **`24.85 MB`** |

Chi tiết số liệu: [metrics/tile_slicer_summary.csv](metrics/tile_slicer_summary.csv), [metrics/pmtiles_summary.csv](metrics/pmtiles_summary.csv), [metrics/verification_results_task1_3.json](metrics/verification_results_task1_3.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Kiểm chứng chồng nhãn YOLO-OBB trên 4 nhà máy
[figures/obb_tile_samples_4plants.png]

### 3.2. Phân bố tập cắt `1024x1024` & Dung lượng 4 gói `PMTiles`
[figures/dataset_and_pmtiles_summary.png]

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\scripts\03_tile_slicer.py
.\modules\module1_ortho_pipeline\scripts\build_remaining_pmtiles.ps1
python modules\module1_ortho_pipeline\scripts\05_generate_week1_reports.py
```
