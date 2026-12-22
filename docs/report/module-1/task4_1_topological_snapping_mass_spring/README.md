# Đầu việc 4.1 & 4.1B (Module 1 — TV1): Thuật toán Nắn Lưới Tô-pô (`Topological KD-Tree Grid Snapping`), Mạng Lò xo Đàn hồi (`Elastic Mass-Spring`) & Hoàn thiện Phương pháp luận AI 1

## 1. Tóm tắt kết quả thực hiện

### 1.1. Hoàn thiện thuật toán hình học không gian trong `packages/spatial_grid_index` (`Đầu việc 4.1`)
- **Nắn chỉnh lưới tô-pô (`Topological KD-Tree Grid Snapping` + `Sub-Frame Phase Locking` — [snapping.py](../../../../packages/spatial_grid_index/spatial_grid_index/snapping.py)):**
  - Xây dựng mô hình lưới nội tại `StringLattice` theo hệ trục PCA $(\vec{u}, \vec{v})$ đã khóa dấu hiệp phương sai từng hàng `Row_ID` ($\sum_r \text{Cov}_r(u, \text{ID\_Pin}) \ge 0$) cho toàn bộ **`589` cụm bàn pin vật lý** trên 4 trang trại (`TN19: 148`, `TNDL: 125`, `TT12: 282`, `BIM2: 34`).
  - Xây dựng đồ thị lân cận tô-pô 4 hướng (`"ALONG_U"`, `"ALONG_V"`) bằng `cKDTree` trong $O(M \log M)$ (`build_topological_neighbor_graph`) phục vụ dùng chung cho cả nắn lưới Ortho (Module 1) và làm mịn sau chiếu `Bidirectional Strip Homography` (Module 2 — san tải toán học cho TV2).
  - Tách pha khung giàn con (`Sub-Frame Phase Locking`) tại các khe trụ thép / khe giãn nở nhiệt ($> d_u + 0.14\text{ m}$), giúp khử đồng thời nhiễu biến dạng đường ghép Ortho và nhiễu vẽ tay mà không tích lũy lệch pha trên các dãy dài tới `210` tấm pin (`BIM2`).
  - Trên toàn bộ `146,814` hộp dự đoán AI 1 trong AOI của 4 nhà máy, thuật toán đưa **`Collinearity RMS` về `0.00 cm`**, hạ độ lệch chuẩn bước cột **`Pitch-U Std` xuống `0.00 – 0.94 cm`**, và đạt **`module_id` coverage/recall `99.65%` (`145,471 / 145,979` tấm)** chỉ trong **`13.46 giây`** tổng cộng (`~91.7 µs/tấm`); phần chênh `20` nút còn lại (`145,491 - 145,471`) là các `candidate` điền khuyết mới cần kiểm tra trực quan ở Tuần 5. *(Lưu ý: `99.65%` là độ phủ `coverage/recall` so với lưới V3, không gọi là `accuracy` tổng quát trên tập nhãn độc lập).* Riêng tại **`TT12`** (trang trại có đường ghép méo nặng nhất), độ phủ khớp `module_id` tăng từ `97.95%` (`task3_1`) lên **`98.83%` (`36,564 / 36,997`)**, cứu thêm **`+327` tấm pin vùng méo đường ghép**.
- **Mạng lò xo đàn hồi thưa ổn định số học UTM (`Elastic Mass-Spring Regularization` — [mass_spring.py](../../../../packages/spatial_grid_index/spatial_grid_index/mass_spring.py)):**
  - Lắp ráp vector hóa ma trận thưa đối xứng xác định dương (`CSR`, loại bỏ vòng lặp `lil_matrix`) kết hợp **dịch tâm cục bộ và giải trên không gian độ dịch chuyển $\boldsymbol{\delta} = \mathbf{p} - \mathbf{p}^{(0)}$** ($A \boldsymbol{\delta} = \tilde{\mathbf{b}} - A \tilde{\mathbf{p}}^{(0)}$), triệt tiêu hoàn toàn lỗi mất chữ số có nghĩa `IEEE-754 float64` và lỗi dừng sớm `rtol * ||b||` ở tọa độ UTM `EPSG:32649` ($Y \approx 1.263 \times 10^6\text{ m}$).
  - Ở quy mô $M = 5,000$ tấm pin, **`Sparse CG` ($O(I \cdot M)$)** giải xong trong **`1.72 ms`** (`13` vòng lặp, sai số cực đại so với nghiệm đặc `< 1.93 × 10⁻⁸ m`), nhanh gấp **`730.2×`** so với **`Dense np.linalg.solve` ($O(M^3)$, `1,254.17 ms`)** và giảm **`689.9×` bộ nhớ ma trận** (`0.28 MB` vs `190.73 MB`). Ở quy mô toàn trạm **`TNDL` ($M = 50,825$ tấm, `75,926` cạnh)** — nơi ma trận đặc đòi hỏi **`19.71 GB RAM` (tràn bộ nhớ)** — `Sparse CG` giải chính xác chỉ trong **`20.44 ms`** với **`2.51 MB RAM`** (tiết kiệm **`7,841×` bộ nhớ**).
- **Chuẩn hóa liên module & Tăng tốc nạp `spatial_grid_index` ([index.py](../../../../packages/spatial_grid_index/spatial_grid_index/index.py)):**
  - Đồng nhất chuẩn hóa `.lower()` cho cả `block_code` lẫn `string_code` giữa `.gpkg` (`'Block1'`) và `PostGIS` (`'block1'`); kiểm chứng **`1,178` `BoundaryLandmark` (`589` cặp `_START` / `_END`)** trên cả 4 nhà máy đạt **`0` trường hợp đảo dấu** (`pin_index_anchor(START) <= pin_index_anchor(END)` đạt `100%`).
  - Vector hóa hàm trích xuất 4 đỉnh `[TL, TR, BR, BL]` bằng `shapely.minimum_rotated_rectangle` (C/GEOS), rút ngắn thời gian nạp toàn bộ `145,979` đa giác của 4 nhà máy từ `~38s` xuống **`~4.2s`** (nhanh gấp **`~9×`**).

### 1.2. Đồng bộ kết quả `task2_1` & Vá trọn bộ Lỗ hổng Phương pháp luận (`Đầu việc 4.1B` — Không train lại Full AI 1)
1. **Vá Lỗ hổng 1 (`Val -> Strict Untouched Test`):** Chấm độc lập trọng số `ai1_ortho_obb_best.pt` trên **`96` ảnh `Strict_Untouched_Test`** (`137` ảnh Full Test trừ `41` ảnh Subset30 Test; gồm `16,527` tấm pin và `1,178` tấm méo thật chưa từng tham gia bất kỳ bước khảo sát chọn mô hình nào): đạt **`Ultralytics mAP@50 = 98.55%`** (`Precision = 96.35%`, `Recall = 97.50%`, lệch vỏn vẹn `-0.08%` so với `Full Test 98.63%`) và dẫn đầu tuyệt đối về `Recall` vùng méo thật (**`65.96%`**, vượt `YOLOv8s-OBB` `+2.21%` và vượt `No-SeamAug` `+3.91%`).
2. **Vá Lỗ hổng 3 (Kiểm toán phân bổ `BIM2` cảm biến `DJI_P1` & `TNDL`):** Xuất bảng kiểm toán chi tiết theo từng nhà máy của bộ V3 chính thức (`ai1_v3_split_by_plant_audit.csv`), chứng minh `BIM2` (`DJI_P1`, `100m`, `1.25 cm/px`) có **`7` mảnh (`585` tấm) trong `Val`** (đạt `100.0%` Skew-Recall) và **`19` mảnh (`1,816` tấm) độc lập trong `Test`** (đạt `93.72%` trên ô cắt và **`99.89%`** trên toàn trạm `21,418` tấm `BIM2`).
3. **Đồng bộ 3 chiều `145,979` tấm pin chuẩn V3 (`4.1B-2`):** Xác nhận khớp tuyệt đối `100%` số lượng tấm pin, dải khóa `mvt_id = 1..145,979` và `5,955` tấm `is_distorted_recovered` giữa 4 tệp `data/gpkg/*_completed.gpkg`, `SpatialGridIndex` và container CSDL **`solargis_postgis`** đang vận hành.
4. **Vá Lỗ hổng 4 (Khảo sát 2 tầng Chương 2 & Tỷ lệ nén GeoTIFF $\rightarrow$ PMTiles):** Lập bảng số liệu công bố quốc tế trên **`DOTAv1.0` (`1024×1024`)** kèm chú thích biên giới học thuật cho Chương 2; đồng thời đo chính xác dung lượng 4 tệp `.tif` gốc (**`7,454.44 MB` / `6.94 GiB`**) đối chiếu với 4 gói `.pmtiles` (**`77.82 MB`**, nén gấp **`95.8×`**, tiết kiệm **`98.96%`** dung lượng lưu trữ; số ô tile chuẩn sau PR #65: **`22,899 → 4,578` ô**, giảm **`80.01%`** so với `z14-22`, riêng viền rỗng `z15-21` bị `--exclude` cắt bỏ là **`22.01%`** từ `5,870 → 4,578` ô).

---

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Hiệu quả khử biến dạng của `Mass-Spring (Sparse CG)` & `Topological KD-Tree Snapping` trên 4 trang trại
| Mã nhà máy | Lưới chuẩn V3 (`GT`) | Hộp AI 1 trong AOI | Nút lưới sau nắn | Khớp mã `module_id` (%) | `Collinearity RMS` (Thô $\rightarrow$ `Mass-Spring` $\rightarrow$ `Snapped`, cm) | `Pitch-U Std` $\Delta u$ (Thô $\rightarrow$ `Mass-Spring` $\rightarrow$ `Snapped`, cm) | `Pitch-V Std` $\Delta v$ (Thô $\rightarrow$ `Mass-Spring` $\rightarrow$ `Snapped`, cm) | Thời gian xử lý |
| :---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |
| **TN19** | `36,739` | `36,702` | `36,697` | **`99.88%`** (`36,696`) | `3.17` $\rightarrow$ `2.91` $\rightarrow$ **`0.00`** | `2.07` $\rightarrow$ `1.29` $\rightarrow$ **`0.22`** | `0.94` $\rightarrow$ `0.26` $\rightarrow$ **`0.01`** | `3.52 s` |
| **TNDL** | `50,825` | `50,829` | `50,816` | **`99.98%`** (`50,816`) | `4.79` $\rightarrow$ `4.47` $\rightarrow$ **`0.00`** | `0.94` $\rightarrow$ `1.43` $\rightarrow$ **`0.08`** | `1.35` $\rightarrow$ `0.31` $\rightarrow$ **`0.00`** | `4.40 s` |
| **TT12** | `36,997` | `37,860` | `36,581` | **`98.83%`** (`36,564`) | `9.86` $\rightarrow$ `9.47` $\rightarrow$ **`0.00`** | `2.74` $\rightarrow$ `1.88` $\rightarrow$ **`0.94`** | `3.35` $\rightarrow$ `1.73` $\rightarrow$ **`0.00`** | `3.66 s` |
| **BIM2** | `21,418` | `21,423` | `21,397` | **`99.89%`** (`21,395`) | `2.77` $\rightarrow$ `2.61` $\rightarrow$ **`0.00`** | `1.06` $\rightarrow$ `1.94` $\rightarrow$ **`0.00`** | `1.26` $\rightarrow$ `0.32` $\rightarrow$ **`0.04`** | `1.88 s` |
| **Tổng / TB** | **`145,979`** | **`146,814`** | **`145,491`** | **`99.65%`** (`145,471`) | `5.15` $\rightarrow$ `4.87` $\rightarrow$ **`0.00 cm`** | `1.70` $\rightarrow$ `1.64` $\rightarrow$ **`0.31 cm`** | `1.72` $\rightarrow$ `0.66` $\rightarrow$ **`0.01 cm`** | **`13.46 s`** |

> *Phân tích học thuật về đánh đổi giữa độ thẳng hàng lý tưởng (`Collinearity = 0.00 cm`) và sai số tâm so với lưới QGIS vẽ tay (`centroid_rmse_to_gt_cm` trong `topological_snapping_4plants.csv`):* Do bước `Topological Snapping` chiếu cứng mọi tấm pin cùng hàng lên hằng số tọa độ `v_ideal` theo hệ trục PCA của chuỗi, `Collinearity RMS = 0.00 cm` đạt được theo đúng định nghĩa hình học (giúp lưới thẳng hàng hơn, không đồng nghĩa tọa độ tâm từng tấm luôn chính xác hơn so với lưới tham chiếu); trên các chuỗi dài hàng trăm mét có độ võng thực địa/nét vẽ tay QGIS nhẹ (`5–12 cm`), bước nắn cứng làm `centroid_rmse_to_gt_cm` tăng ở 3/4 nhà máy (`TN19: 5.05 → 12.95 cm`, `TNDL: 3.90 → 5.62 cm`, `TT12: 11.44 → 12.33 cm`; riêng `BIM2` giảm `4.44 → 2.89 cm`). Ngược lại, bước trung gian `Mass-Spring (Sparse CG)` bảo toàn tâm rất sát lưới gốc (`TN19: 5.00 cm`, `TNDL: 4.18 cm`, `TT12: 11.02 cm`). Do đó, hệ thống tách rõ 2 vai trò: `Mass-Spring` dùng cho tinh chỉnh mượt đám mây tọa độ UAV (Module 2), còn `Topological Snapping` dùng để chuẩn hóa thẳng hàng khi điền khuyết bản đồ số CAD/GIS (Module 1).

### 2.2. Đánh giá riêng trên các dãy bàn pin chứa đường ghép ảnh bị méo (`Seamline Distorted Strings`)
| Mã nhà máy | Số dãy chứa vùng méo | Số tấm đánh giá | `Seamline Collinearity RMS` (Thô $\rightarrow$ `Mass-Spring` $\rightarrow$ `Snapped`, cm) | `Seamline Pitch-U RMS` (Thô $\rightarrow$ `Mass-Spring` $\rightarrow$ `Snapped`, cm) |
| :---: | :---: | ---: | :---: | :---: |
| **TN19** | `49` | `5,920` | `3.09` $\rightarrow$ `2.75` $\rightarrow$ **`0.00 cm`** | `2.97` $\rightarrow$ `1.37` $\rightarrow$ **`0.56 cm`** |
| **TNDL** | `32` | `4,840` | `6.90` $\rightarrow$ `6.32` $\rightarrow$ **`0.00 cm`** | `1.45` $\rightarrow$ `1.53` $\rightarrow$ **`0.27 cm`** |
| **TT12** | `214` | `29,989` | `10.73` $\rightarrow$ `10.31` $\rightarrow$ **`0.00 cm`** | `3.20` $\rightarrow$ `2.41` $\rightarrow$ **`1.12 cm`** |
| **BIM2** | `11` | `2,078` | `6.16` $\rightarrow$ `5.84` $\rightarrow$ **`0.00 cm`** | `2.77` $\rightarrow$ `2.22` $\rightarrow$ **`0.00 cm`** |

Chi tiết số liệu: [metrics/topological_snapping_4plants.csv](metrics/topological_snapping_4plants.csv), [metrics/topological_snapping_distorted_seamline.csv](metrics/topological_snapping_distorted_seamline.csv).

![Hiệu quả khử biến dạng của Mass-Spring và Topological Snapping trên 4 nhà máy](figures/collinearity_and_pitch_4plants.png)

![Minh chứng trực quan trước và sau nắn lưới trên hệ trục nội tại PCA](figures/topological_snapping_seamline_before_after.png)

---

### 2.3. Đối chứng độ phức tạp giải thuật `Sparse CG` ($O(I \cdot M)$) vs `L-BFGS` ($O(I \cdot M)$) vs `Dense np.linalg.solve` ($O(M^3)$)
*(Kết hợp cùng benchmark `cKDTree` `5,000` truy vấn `median 5 lượt` đạt `0.0555s – 0.0685s`, nhanh gấp `3.1× – 11.4×` vét cạn NumPy C / `676× – 1,437×` vòng `for` Python $O(M \times N)$ đã hoàn thành tại [task3_1_spatial_index/README.md](../task3_1_spatial_index/README.md)).*

| Kịch bản đám mây tấm pin | Số tấm (`M`) | Số cạnh lò xo (`|E|`) | `Sparse CG` (`ms` / vòng lặp) | `Sparse L-BFGS-B` (`ms` / vòng lặp) | `Dense np.linalg.solve` $O(M^3)$ (`ms`) | Tăng tốc `CG` vs `Dense` | RAM `CSR` $O(M)$ vs `Dense` $O(M^2)$ | Sai số $\|\mathbf{p}_{\text{CG}} - \mathbf{p}_{\text{Dense}}\|_\infty$ |
| :--- | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Strip_Cloud_250` *(1 ảnh UAV)* | `250` | `433` | **`0.94 ms`** (`13 it`) | `4.08 ms` (`14 it`) | `8.77 ms` | **`9.3×`** | `0.014 MB` vs `0.48 MB` (`-34.7×`) | `1.26 × 10⁻⁸ m` |
| `Strip_Cloud_500` *(2 ảnh UAV)* | `500` | `871` | **`0.96 ms`** (`13 it`) | `4.30 ms` (`13 it`) | `15.19 ms` | **`15.8×`** | `0.028 MB` vs `1.91 MB` (`-69.2×`) | `1.42 × 10⁻⁸ m` |
| `Strip_Cloud_1000` *(Nửa dải bay)* | `1,000` | `1,746` | **`1.08 ms`** (`13 it`) | `5.45 ms` (`14 it`) | `42.06 ms` | **`38.8×`** | `0.055 MB` vs `7.63 MB` (`-138.2×`) | `1.75 × 10⁻⁸ m` |
| `Strip_Cloud_2000` *(1 dải bay)* | `2,000` | `3,496` | **`1.23 ms`** (`13 it`) | `7.20 ms` (`14 it`) | `315.29 ms` | **`256.0×`** | `0.111 MB` vs `30.52 MB` (`-276.1×`) | `1.89 × 10⁻⁸ m` |
| `Strip_Cloud_3000` *(Dải bay dài)* | `3,000` | `5,246` | **`1.43 ms`** (`13 it`) | `9.21 ms` (`14 it`) | `482.35 ms` | **`336.9×`** | `0.166 MB` vs `68.66 MB` (`-414.0×`) | `1.70 × 10⁻⁸ m` |
| `Strip_Cloud_5000` *(Cụm Block)* | `5,000` | `8,746` | **`1.72 ms`** (`13 it`) | `11.91 ms` (`13 it`) | `1,254.17 ms` | **`730.2×`** | `0.277 MB` vs `190.73 MB` (`-689.9×`) | `1.93 × 10⁻⁸ m` |
| `Strip_Cloud_10000` *(2 Block)* | `10,000` | `17,496` | **`2.41 ms`** (`13 it`) | `18.82 ms` (`13 it`) | *Skip (`762.9 MB`)* | — | `0.553 MB` vs `762.94 MB` (`-1,380×`) | — |
| **`TN19_Full_Plant`** *(Toàn trạm)* | **`36,739`** | **`63,693`** | **`20.59 ms`** (`14 it`) | `112.43 ms` (`14 it`) | *OOM (`10.30 GB`)* | — | **`2.02 MB`** vs `10,297.8 MB` (**`-5,102×`**) | — |
| **`TNDL_Full_Plant`** *(Toàn trạm)* | **`50,825`** | **`75,926`** | **`20.44 ms`** (`12 it`) | `135.01 ms` (`13 it`) | *OOM (`19.71 GB`)* | — | **`2.51 MB`** vs `19,708.1 MB` (**`-7,841×`**) | — |

Chi tiết số liệu: [metrics/mass_spring_solver_benchmark.csv](metrics/mass_spring_solver_benchmark.csv). *(Ghi chú: Cột `Sparse CG` ở Bảng 2.3 là thời gian riêng pha giải hệ `solve_ms`; khi tính cả pha dựng ma trận thưa `assembly_csr_ms`, tổng thời gian `sparse_cg_total_ms` tương ứng `3.63 ms` tại `M=3,000`, `5.81 ms` tại `M=5,000` và `62.83 ms` trên toàn trạm `TNDL 50,825` tấm — vẫn cực nhanh và chỉ dùng `2.51 MB` RAM).*

![Đối chứng độ phức tạp thời gian và bộ nhớ Sparse CG vs Dense](figures/mass_spring_cg_vs_dense_benchmark.png)

---

## 3. Kiểm toán Phương pháp luận & Đồng bộ Liên Module (`Đầu việc 4.1B`)

### 3.1. Bảng Khảo sát Tầng 1 Công bố Quốc tế trên `DOTAv1.0` (Đặt tại Chương 2 — Vá Lỗ hổng 4)
> *Chú thích biên giới học thuật (Chương 2):* Các chỉ số trong Bảng 3.1 được tổng hợp từ công bố gốc trên tập viễn thám đa đối tượng `DOTAv1.0` (`15` lớp: máy bay, tàu thuyền, xe cộ...) và `MS COCO` để sàng lọc lý thuyết trước khi thực nghiệm nội bộ trên dữ liệu tấm pin mặt trời ở Chương 4–5.

| Họ kiến trúc | Mô hình công bố | Nguồn trích dẫn học thuật | Tập chuẩn công bố | `Params (M)` | `GFLOPs @1024` | Chỉ số công bố | Phân tích giới hạn khi áp vào ảnh Ortho ĐMT (`350–426` tấm/mảnh) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Họ 1:** Dense Anchor OBB | `Rotated RetinaNet (R50-FPN, 1x Le90)` | Lin et al. (ICCV 2017) / MMRotate Zoo | `DOTAv1.0` | `36.4` | `209.2` | `68.42% mAP@50` (`69.51%` CSL) | Lưới anchor xoay đặc tốn `>200 GFLOPs`, dễ lệch góc trên vật thể xếp khít. |
| **Họ 2:** 2-Stage R-CNN OBB | `Oriented R-CNN (R50-FPN, 1x Le90)` | Xie et al. (ICCV 2021) / MMRotate Zoo | `DOTAv1.0` | `41.1` | `211.4` | `75.69% mAP@50` | Midpoint Offset RPN nặng gấp `3.6×` FLOPs; phụ thuộc `mmcv._ext` khó xuất ONNX thuần. |
| **Họ 3:** Transformer HBB | `RT-DETR-L (HGNetv2)` | Zhao et al. (CVPR 2024) / Ultralytics | `COCO val2017` | `32.8` | `274.3` | `53.0% mAP@50:95` | Trần cứng `300 object queries` + không dự đoán góc xoay $\theta$; bão hòa bắt buộc khi mảnh có `>300` tấm. |
| **Họ 4:** Anchor-Free OBB (v8) | `YOLOv8s-OBB (C2f)` | Ultralytics OBB Benchmark (2023) | `DOTAv1.0 test` | `11.4` | `76.3` | `79.5% mAP@50` | Xử lý tốt mật độ cao (`max_det=1000`), nhưng khối `C2f` nặng hơn `24%` FLOPs và thiếu chú ý không gian. |
| **Họ 4:** **Anchor-Free OBB (v11 — Chọn)** | **`YOLO11s-OBB (C3k2 + C2PSA)`** | **Ultralytics OBB Benchmark (2024)** | **`DOTAv1.0 test`** | **`9.7`** | **`57.9`** | **`79.5% mAP@50`** | **Giảm `14.9%` tham số & `24.1%` FLOPs; `C2PSA` bám sát biên tấm pin rách dọc đường ghép `Seamline`.** |

Chi tiết số liệu: [metrics/chapter2_dotav1_external_benchmark.csv](metrics/chapter2_dotav1_external_benchmark.csv), [metrics/obb_generations_v8_vs_v11_hardware_profile.csv](metrics/obb_generations_v8_vs_v11_hardware_profile.csv).

---

### 3.2. Kiểm chứng `Strict Untouched Test` (`96` ảnh khóa độc lập) & Phân bổ Đa Cảm biến `DJI_P1` (Vá Lỗ hổng 1 & 3)
- Trên **`96` ảnh `Strict_Untouched_Test`** (`16,527` tấm pin, `1,178` tấm méo thật `meta=1`, hoàn toàn `0%` giao với `41` ảnh `Subset30 Test`):
  - Chấm bằng `model.val()` chuẩn Ultralytics: **`Precision = 96.35%`**, **`Recall = 97.50%`**, **`mAP@50 = 98.55%`**, **`mAP@50:95 = 86.94%`** (nhất quán chặt chẽ với `98.63%` trên `Full Test 137 ảnh`).
  - *Chú thích sai khác phần cứng 1 tấm (`0.06%`) trên `Full Test 137 ảnh`:* Khi chấm lại trên máy cục bộ (`ai1_strict_untouched_test_audit.csv`), `YOLO11s-OBB` khớp **`1,144 / 1,696`** tấm méo (`67.45%`, `+3.42%` / `+58` tấm so với `No-SeamAug`), chênh đúng `1` tấm so với kết quả chấm trên Colab GPU L4 (`compare_v8_vs_v11_v3.csv`: `1,145 / 1,696`, `67.51%`, `+3.48%` / `+59` tấm) do khác biệt làm tròn dấu phẩy động giữa môi trường GPU.
  - Đối sánh `Skew-IoU@0.50` giữa 3 trọng số Full trên chính `96` ảnh khóa độc lập:
    - **`YOLO11s-OBB (Full V3 — Đề xuất)`**: `Skew-Recall = 96.55%`, `Normal Recall = 98.89%`, **`Seamline Recall = 65.96%` (`777/1,178`)**.
    - `YOLOv8s-OBB (Full V3)`: `Skew-Recall = 96.09%`, `Normal Recall = 98.57%`, `Seamline Recall = 63.75%` (`751/1,178`, thấp hơn `-2.21%`).
    - `YOLO11s-OBB (Ablation No-SeamAug)`: `Skew-Recall = 96.05%`, `Normal Recall = 98.66%`, `Seamline Recall = 62.05%` (`731/1,178`, thấp hơn `-3.91%`).

| Tập dữ liệu (`Full V3`) | **TN19** (`DJI_ZH20T`) | **TNDL** (`DJI_ZH20T`) | **TT12** (`DJI_ZH20T`) | **BIM2** (`DJI_P1`, `100m`) | **Tổng cộng** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`Train`** *(Gốc + SeamAug + Neg)* | `174` ảnh (`54,309` hộp) | `400` ảnh (`94,932` hộp) | `172` ảnh (`42,957` hộp) | `330` ảnh (`42,698` hộp) | **`1,076` ảnh (`234,896` hộp)** |
| **`Val`** *(Chọn mô hình — Skew-Recall)* | `30` ảnh (`99.88%`) | `2` ảnh (`97.35%`) | `29` ảnh (`96.03%`) | **`7` ảnh (`100.00%`)** | **`68` ảnh (`15,847` hộp)** |
| **`Test`** *(137 ảnh / 96 ảnh Strict)* | `21` / `15` (`98.66%`) | `48` / `34` (`99.94%`) | `49` / `34` (`94.44%`) | **`19` / `13` (`93.72%` ô; `99.89%` toàn trạm)** | **`137` / `96` ảnh (`24,270` hộp)** |

Chi tiết số liệu: [metrics/ai1_strict_untouched_test_audit.csv](metrics/ai1_strict_untouched_test_audit.csv), [metrics/ai1_per_plant_val_test_audit.csv](metrics/ai1_per_plant_val_test_audit.csv), [metrics/ai1_v3_split_by_plant_audit.csv](metrics/ai1_v3_split_by_plant_audit.csv).

![Đối chứng tỷ lệ nén PMTiles, Strict Untouched Test và phân rã theo cảm biến](figures/geotiff_vs_pmtiles_and_strict_test.png)

---

### 3.3. Kiểm chứng đồng bộ 3 chiều `145,979` tấm pin V3 (`.gpkg` $\leftrightarrow$ `SpatialGridIndex` $\leftrightarrow$ `PostGIS`)
| Mã nhà máy | Tổng tấm `.gpkg` V3 | Tấm khôi phục PCA | Dải khóa `mvt_id` | `SpatialGridIndex` (`Candidates` / `Lattices` / `Landmarks`) | Chuẩn hóa `block_code.lower()` | Bản ghi thực trong `solargis_postgis` | Đồng bộ 3 chiều |
| :---: | ---: | ---: | :---: | :---: | :---: | ---: | :---: |
| **TN19** | `36,739` | `195` | `1..36,739` | `36,739` / `148` / `296` | `True` (`100%`) | **`36,739`** | **`100% PASS`** |
| **BIM2** | `21,418` | `282` | `36,740..58,157` | `21,418` / `34` / `68` | `True` (`100%`) | **`21,418`** | **`100% PASS`** |
| **TNDL** | `50,825` | `259` | `58,158..108,982` | `50,825` / `125` / `250` | `True` (`100%`) | **`50,825`** | **`100% PASS`** |
| **TT12** | `36,997` | `5,219` | `108,983..145,979` | `36,997` / `282` / `564` | `True` (`100%`) | **`36,997`** | **`100% PASS`** |
| **Tổng** | **`145,979`** | **`5,955`** | **`1..145,979`** | **`145,979` / `589` / `1,178`** | **`True`** | **`145,979`** | **`100% PASS`** |

Chi tiết số liệu: [metrics/v3_145979_three_way_sync.csv](metrics/v3_145979_three_way_sync.csv), [metrics/raw_geotiff_vs_pmtiles_compression.csv](metrics/raw_geotiff_vs_pmtiles_compression.csv), [metrics/verification_results_task4_1b.json](metrics/verification_results_task4_1b.json).

---

## 4. Lệnh tái lập cục bộ & Colab L4 (Reproducibility)
```powershell
# 1. Chạy bộ kiểm thử đơn vị & hợp đồng API spatial_grid_index
pytest packages\spatial_grid_index\tests -v

# 2. Chạy benchmark độ phức tạp Sparse CG O(I*M) vs L-BFGS vs Dense O(M^3)
python packages\spatial_grid_index\benchmarks\bench_mass_spring_solvers.py

# 3. Chạy nắn lưới tô-pô & đo Collinearity RMS / Pitch Std trên 4 nhà máy
python modules\module1_ortho_pipeline\scripts\07_week4_topological_snapping.py

# 4. Chạy kiểm toán phương pháp luận 4.1B (Strict Untouched Test, đồng bộ 145.979 tấm PostGIS, bảng DOTAv1 & nén PMTiles)
python modules\module1_ortho_pipeline\scripts\08_week4_methodology_audit_4_1b.py
```
