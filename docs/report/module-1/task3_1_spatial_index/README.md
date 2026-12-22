# Đầu việc 3.1 (Module 1 — TV1): Suy luận Cửa sổ trượt AI 1 (V3) & Benchmark Thư viện `spatial_grid_index`

## 1. Tóm tắt kết quả thực hiện
- Suy luận cửa sổ trượt toàn cảnh 4 nhà máy bằng trọng số **`YOLO11s-OBB` V3 (`ai1_ortho_obb_best.pt`)** kết hợp **Rotational NMS (`IoU >= 0.45`, `IoS >= 0.50`)**: khử sạch **`24,007` mảnh cắt nửa ở mép ô trượt**, thu được **`251,214` tấm pin** (`146,814` trong AOI + `104,400` mở rộng ngoài AOI chưa vẽ tay tại `TT12` và `BIM2`).
- Tỷ lệ khớp tâm GT trong bán kính `r <= 0.524m` (truy vấn `k=1` KD-Tree — **không phải** Precision hay mAP; còn **`830` tấm GT chưa khớp**) đạt **`99.43%` (`145,149/145,979` tấm)** và đối chứng `Skew-IoU >= 0.50` đạt **`99.20%`**; riêng tại **`TT12`** đạt **`97.95%` (`36,237/36,997`)**.
- Xây dựng và nạp toàn bộ chỉ mục không gian `spatial_grid_index` cho **`145,979` tấm pin** chuẩn hóa V3 (`EPSG:32649`) trên 4 nhà máy trong **`4.46s`**.
- Truy vấn lân cận `5,000` hộp dự đoán (`r = 0.524m`, trung vị `5` lượt) qua `spatial_grid_index` đạt **`0.0555s – 0.0685s`** (~`12.1 µs/truy vấn`, vượt mục tiêu `< 0.2s`), nhanh gấp **`3.1× – 11.4×`** so với **vét cạn NumPy C** $O(M \times N)$ và **`676× – 1,437×`** so với vòng `for` Python thuần.

## 2. Kết quả Suy luận Cửa sổ trượt AI 1 V3 (`Sliding Window 1024×1024 + Rotational NMS IoU/IoS`)

Để khắc phục hiện tượng mảnh pin bị cắt nửa ở mép ô trượt `1024×1024` (lọt qua ngưỡng `IoU >= 0.45` thông thường), bộ lọc Rotational NMS toàn cục kết hợp thêm ngưỡng **`IoS >= 0.50`** (*Intersection over Smaller*) và xếp hạng ưu tiên theo `conf × min(1.0, area / median_area)`.

| Mã nhà máy | Ô quét hợp lệ | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI (Tỷ số đếm vs GT) | GT chuẩn V3 | Khớp GT `r ≤ 0.524m` | Khớp `Skew-IoU ≥ 0.50` | Ngoài AOI |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
| **TN19** | `261` | `39,857` | `-2,634` | **`37,223`** | `36,702` (`99.90%`) | `36,739` | **`99.91%`** (`36,705`) | `99.83%` | `+521` |
| **TNDL** | `440` | `55,491` | `-4,032` | **`51,459`** | `50,829` (`100.01%`) | `50,825` | **`99.97%`** (`50,812`) | `99.97%` | `+630` |
| **TT12** | `537` | `66,790` | `-5,023` | **`61,767`** | `37,860` (`102.33%`) | `36,997` | **`97.95%`** (`36,237`) | `97.35%` | `+23,907` |
| **BIM2** | `1,473` | `113,083` | `-12,318` | **`100,765`** | `21,423` (`100.02%`) | `21,418` | **`99.89%`** (`21,395`) | `99.51%` | `+79,342` |
| **Tổng** | **`2,711`** | **`275,221`** | **`-24,007`** | **`251,214`** | **`146,814`** (`100.57%`) | **`145,979`** | **`99.43%`** (`145,149`) | **`99.20%`** | **`+104,400`** |

> *Ghi chú diễn giải quan trọng:*
> - **Tỷ số `Trong AOI (Tỷ số đếm vs GT)`** có thể vượt `100%` (`TNDL: 100.01%`, `BIM2: 100.02%`, `TT12: 102.33%`) vì đây là **tỷ số đếm số lượng hộp**, không phải recall.
> - **Tỷ lệ `99.43%` là tỷ lệ khớp tâm với lưới GT (`k=1` KD-Tree, `r ≤ 0.524m`)**, không phải Precision hay mAP (còn `830` tấm GT chưa khớp). Kiểm chứng đối chứng `Skew-IoU ≥ 0.50` đạt `99.20%` (`144,815/145,979`) khẳng định chất lượng chồng lấn hình học.
> - **Ngoài AOI (`104,400` hộp):** chủ yếu nằm ở các vùng tấm pin thực tế chưa vẽ tay tại `TT12` và `BIM2`, cần lọc/đánh dấu ngoài AOI trước khi đưa vào báo cáo vận hành chính thức.
> - **Tại `TN19` (`gt_matched_r0524 = 36,705 > inside_aoi = 36,702`):** do 3 tấm sát ranh giới `aoi_boundary` có tâm dự đoán lệch vài cm ra ngoài biên AOI nhưng vẫn nằm trong bán kính khớp `r ≤ 0.524m` so với tâm GT.
> - **Tại `TT12`:** đa giác `aoi_boundary` gốc bao trùm thêm một số cụm bàn pin ở rìa chưa số hóa tay trong lớp `modules` (nên số hộp trong AOI là `37,860` so với `36,997` GT, `102.33%`).

Chi tiết số liệu: [metrics/ai1_4plants_summary.csv](metrics/ai1_4plants_summary.csv).

![Kết quả suy luận AI 1 V3 trên 4 nhà máy](figures/ai1_4plants_coverage.png)

## 3. Benchmark Thư viện `spatial_grid_index` (`5,000` truy vấn, `r = 0.524m`, median `5` lượt)

| Mã nhà máy | Số tấm pin (`N`) | `spatial_grid_index` (`5,000` q) | Độ trễ / truy vấn | Vét cạn NumPy C $O(M \times N)$ | Vét cạn Python $O(M \times N)$ | Landmark / khung `60×45m` |
| :---: | ---: | :---: | ---: | :---: | :---: | ---: |
| **TN19** | `36,739` | **`0.0555s`** | `11.1 µs` | `0.402s` (**`7.2×`**) | `55.3s` (**`996×`**) | `0.12 ms` |
| **TNDL** | `50,825` | **`0.0685s`** | `13.7 µs` | `0.778s` (**`11.4×`**) | `98.5s` (**`1,437×`**) | `0.11 ms` |
| **TT12** | `36,997` | **`0.0586s`** | `11.7 µs` | `0.356s` (**`6.1×`**) | `66.8s` (**`1,141×`**) | `0.04 ms` |
| **BIM2** | `21,418` | **`0.0584s`** | `11.7 µs` | `0.181s` (**`3.1×`**) | `39.5s` (**`676×`**) | `0.03 ms` |

Chi tiết số liệu: [metrics/spatial_index_benchmark_5000.csv](metrics/spatial_index_benchmark_5000.csv), [metrics/verification_results_task3_1.json](metrics/verification_results_task3_1.json).

![So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy](figures/benchmark_latency_5000.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
```powershell
python modules\module1_ortho_pipeline\inference\sliding_window_infer.py
python packages\spatial_grid_index\benchmarks\bench_5000_queries.py
pytest packages\spatial_grid_index\tests -v
```
