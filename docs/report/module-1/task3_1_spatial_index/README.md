# Đầu việc 3.1 (Module 1 — TV1): Suy luận Cửa sổ trượt AI 1 (V3) & Benchmark Thư viện `spatial_grid_index`

## 1. Tóm tắt kết quả thực hiện
- Suy luận cửa sổ trượt toàn cảnh 4 nhà máy bằng trọng số **`YOLO11s-OBB` V3 (`ai1_ortho_obb_best.pt`)** kết hợp **Rotational NMS (`IoU >= 0.45`, `IoS >= 0.50`)**: khử sạch **`24,007` mảnh cắt nửa ở mép ô trượt**, thu được **`251,214` tấm pin** (`146,814` trong AOI + `104,400` mở rộng ngoài AOI chưa vẽ tay tại `TT12` và `BIM2`).
- Tỷ lệ khớp thực tế 1-đối-1 với bộ lưới chuẩn V3 (`145,979` tấm, bán kính khớp tâm `r <= 0.524m` của `spatial_grid_index`) đạt tổng cộng **`99.43%` (`145,149/145,979` tấm)**; đặc biệt tại **`TT12`** đạt **`97.95%` (`36,237/36,997`)** — cải thiện rõ rệt so với mức `95.62%` trước khi chuẩn hóa PCA khóa hướng V3 và tăng cường `SeamlineShift + ElasticTransform`.
- Xây dựng và nạp toàn bộ chỉ mục không gian `spatial_grid_index` cho **`145,979` tấm pin** chuẩn hóa V3 (`EPSG:32649`) trên 4 nhà máy trong **`15.94s`**.
- Truy vấn lân cận `5,000` hộp dự đoán (`r = 0.524m`) qua `spatial_grid_index` đạt **`0.0496s – 0.0764s`** (~`11.7 µs/truy vấn`, vượt xa mục tiêu `< 0.2s`), nhanh gấp **`491× – 1,619×`** so với vòng lặp vét cạn $O(M \times N)$.

## 2. Kết quả Suy luận Cửa sổ trượt AI 1 V3 (`Sliding Window 1024×1024 + Rotational NMS IoU/IoS`)

Để khắc phục hiện tượng mảnh pin bị cắt nửa ở mép ô trượt `1024×1024` (lọt qua ngưỡng `IoU >= 0.45` thông thường), bộ lọc Rotational NMS toàn cục kết hợp thêm ngưỡng **`IoS >= 0.50`** (*Intersection over Smaller*) và xếp hạng ưu tiên theo `conf × min(1.0, area / median_area)`.

| Mã nhà máy | Ô quét hợp lệ | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI (Tỷ lệ số lượng) | GT chuẩn V3 | Khớp GT `r ≤ 0.524m` | Khớp `Skew-IoU ≥ 0.50` | Ngoài AOI |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
| **TN19** | `261` | `39,857` | `-2,634` | **`37,223`** | `36,702` (`99.90%`) | `36,739` | **`99.91%`** (`36,705`) | `99.83%` | `+521` |
| **TNDL** | `440` | `55,491` | `-4,032` | **`51,459`** | `50,829` (`100.01%`) | `50,825` | **`99.97%`** (`50,812`) | `99.97%` | `+630` |
| **TT12** | `537` | `66,790` | `-5,023` | **`61,767`** | `37,860` (`102.33%`) | `36,997` | **`97.95%`** (`36,237`) | `97.35%` | `+23,907` |
| **BIM2** | `1,473` | `113,083` | `-12,318` | **`100,765`** | `21,423` (`100.02%`) | `21,418` | **`99.89%`** (`21,395`) | `99.51%` | `+79,342` |
| **Tổng** | **`2,711`** | **`275,221`** | **`-24,007`** | **`251,214`** | **`146,814`** (`100.57%`) | **`145,979`** | **`99.43%`** (`145,149`) | **`99.20%`** | **`+104,400`** |

> *Ghi chú tại `TT12`:* Đa giác bao `aoi_boundary` trong tệp gốc bao trùm thêm một số cụm bàn pin thực tế ở rìa chưa số hóa tay trong lớp `modules` (nên tổng số hộp AI 1 phát hiện trong AOI là `37,860` so với `36,997` tấm GT, tức `102.33%`), trong khi độ phủ khớp tâm 1-đối-1 trực tiếp trên `36,997` tấm GT chuẩn đạt **`97.95%`**.

Chi tiết số liệu: [metrics/ai1_4plants_summary.csv](metrics/ai1_4plants_summary.csv).

![Kết quả suy luận AI 1 V3 trên 4 nhà máy](figures/ai1_4plants_coverage.png)

## 3. Benchmark Thư viện `spatial_grid_index` (`5,000` truy vấn, `r = 0.524m`)

| Mã nhà máy | Số tấm pin (`N`) | `spatial_grid_index` (`5,000` q) | Độ trễ / truy vấn | Vét cạn $O(M \times N)$ | Tăng tốc | Landmark / khung `60×45m` |
| :---: | ---: | :---: | ---: | ---: | :---: | ---: |
| **TN19** | `36,739` | **`0.0496s`** | `9.9 µs` | `61.8s` | **`1,247×`** | `0.04 ms` |
| **TNDL** | `50,825` | **`0.0522s`** | `10.4 µs` | `84.5s` | **`1,619×`** | `0.03 ms` |
| **TT12** | `36,997` | **`0.0557s`** | `11.1 µs` | `60.9s` | **`1,094×`** | `0.04 ms` |
| **BIM2** | `21,418` | **`0.0764s`** | `15.3 µs` | `37.5s` | **`491×`** | `0.03 ms` |

Chi tiết số liệu: [metrics/spatial_index_benchmark_5000.csv](metrics/spatial_index_benchmark_5000.csv), [metrics/verification_results_task3_1.json](metrics/verification_results_task3_1.json).

![So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy](figures/benchmark_latency_5000.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\inference\sliding_window_infer.py
python packages\spatial_grid_index\benchmarks\bench_5000_queries.py
pytest packages\spatial_grid_index\tests -v
```
