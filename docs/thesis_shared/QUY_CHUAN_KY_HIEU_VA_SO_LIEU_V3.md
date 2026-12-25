# QUY CHUẨN KÝ HIỆU TOÁN HỌC, CHỮ VIẾT TẮT & BỘ SỐ LIỆU KHÓA CỨNG V3 (SAU MỐC M2)

Tài liệu này khóa cứng **tên đề tài, bảng chữ viết tắt, ký hiệu toán học và bộ số liệu thực nghiệm chuẩn V3** để cả 03 quyển thuyết minh 7 chương cá nhân (`SV1`, `SV2`, `SV3`) và bộ Slide bảo vệ chung đồng nhất tuyệt đối 100%.

---

## 1. TÊN ĐỀ TÀI CHUNG & 03 TÊN QUYỂN THUYẾT MINH CÁ NHÂN

- **Tên chung trên Slide bảo vệ nhóm:**
  *Hệ thống bản sao số và trí tuệ nhân tạo đa luồng trong giám sát, định vị khuyết tật nhà máy điện mặt trời từ dữ liệu UAV.*
- **Quyển riêng SV1 — Phạm Hồng Thái (`0127067`, Module 1 – 33%):**
  *Phát hiện tấm pin xoay hướng và tái cấu trúc tô-pô lưới bản sao số vùng biến dạng đường ghép trên ảnh trực giao UAV.*
- **Quyển riêng SV2 — Lã Minh Khánh (`4004267`, Module 2 – 33%):**
  *Chẩn đoán khuyết tật nhiệt theo chuẩn IEC TS 62446-3 và định vị cấp tấm pin từ cặp ảnh UAV đa cảm biến.*
- **Quyển riêng SV3 — Nguyễn Hải Cường (`0174067`, Module 3 – 34%):**
  *Phân tích thiết kế và xây dựng nền tảng bản sao số hiệu năng cao quản lý, giám sát khuyết tật nhà máy điện mặt trời.*

---

## 2. DANH MỤC CHỮ VIẾT TẮT THỐNG NHẤT

| Viết tắt | Thuật ngữ tiếng Anh | Nghĩa tiếng Việt chuẩn trong quyển |
| :--- | :--- | :--- |
| `AGL` | Above Ground Level | Độ cao bay tương đối so với mặt đất |
| `AL` | Active Learning | Học chủ động ưu tiên chọn mẫu có độ bất định cao để chuyên gia thẩm định |
| `AOI` | Area of Interest | Vùng ranh giới khu vực quan tâm (nhà máy) |
| `CI/CD` | Continuous Integration / Continuous Delivery | Tích hợp liên tục và phân phối liên tục qua đường ống kiểm thử/đóng gói tự động |
| `CoA` | Classes of Abnormality | Phân hạng mức độ bất thường nhiệt (`CoA 1, 2, 3` theo IEC TS 62446-3) |
| `CORS` | Cross-Origin Resource Sharing | Cơ chế kiểm soát chia sẻ tài nguyên khác nguồn trên trình duyệt |
| `CSR` | Compressed Sparse Row | Định dạng lưu trữ ma trận thưa nén theo hàng |
| `DBSCAN` | Density-Based Spatial Clustering of Applications with Noise | Thuật toán phân cụm không gian dựa trên mật độ có nhiễu |
| `DLT` | Direct Linear Transformation | Phép biến đổi tuyến tính trực tiếp |
| `DSR` | Design Science Research | Phương pháp nghiên cứu khoa học thiết kế |
| `ECC` | Enhanced Correlation Coefficient | Hệ số tương quan tăng cường dùng trong căn chỉnh ảnh quang học |
| `FFI` | Foreign Function Interface | Giao diện lời gọi hàm ngoại lai đa ngôn ngữ |
| `GCS` | Ground Control Station | Trạm điều khiển và xử lý mặt đất tại hiện trường |
| `GIST` | Generalized Search Tree | Cấu trúc chỉ mục cây tìm kiếm tổng quát (R-Tree trong PostGIS) |
| `GSD` | Ground Sample Distance | Độ phân giải không gian mặt đất trên mỗi điểm ảnh (`cm/px`) |
| `HBB` | Horizontal Bounding Box | Hộp giới hạn chữ nhật ngang không xoay |
| `ICPs` | Independent Check Points | Tập điểm kiểm tra độc lập |
| `LRF` | Laser Range Finder | Cảm biến đo khoảng cách bằng tia Laser trên cụm camera UAV |
| `MVT` | Mapbox Vector Tiles | Chuẩn mảnh bản đồ vector nhị phân Protobuf |
| `NCC` | Normalized Cross-Correlation | Tương quan chéo chuẩn hóa dùng trong so khớp mẫu ảnh |
| `NMS` | Non-Maximum Suppression | Thuật toán triệt tiêu phi cực đại khử hộp trùng |
| `Non-IID` | Non-Independent and Identically Distributed | Dữ liệu không độc lập và không cùng phân phối giữa các nhà máy |
| `OBB` | Oriented Bounding Box | Hộp giới hạn xoay hướng theo góc nghiêng vật thể |
| `O&M` | Operations and Maintenance | Công tác vận hành và bảo trì nhà máy điện mặt trời |
| `PCA` | Principal Component Analysis | Phân tích thành phần chính |
| `PFL` | Personalized Federated Learning | Học liên kết cá nhân hóa (`FedPer / FedBN`) cho dữ liệu Non-IID đa trạm |
| `POA` | Plane of Array | Mặt phẳng nghiêng của giàn tấm pin quang điện |
| `QDQ` | Quantize-Dequantize | Đồ thị lượng tử hóa và giải lượng tử hóa `INT8` trong ONNX |
| `R-JPEG` | Radiometric JPEG | Định dạng ảnh JPEG nhúng ma trận bức xạ nhiệt 16-bit |
| `RTK` | Real-Time Kinematic | Định vị động thời gian thực độ chính xác cấp centimet |
| `SSE` | Server-Sent Events | Giao thức đẩy sự kiện thời gian thực một chiều qua HTTP |
| `SWA` | Stochastic Weight Averaging | Kỹ thuật trung bình hóa trọng số ngẫu nhiên |
| `UAV` | Unmanned Aerial Vehicle | Thiết bị bay không người lái |
| `UTM` | Universal Transverse Mercator | Hệ tọa độ chiếu phẳng Mercator ngang toàn cầu (`EPSG:32649`) |
| `WASM` | WebAssembly | Mã nhị phân thực thi hiệu năng cao trên trình duyệt Web |

---

## 3. DANH MỤC KÝ HIỆU TOÁN HỌC THỐNG NHẤT

| Ký hiệu | Đơn vị / Miền giá trị | Ý nghĩa định nghĩa thống nhất |
| :---: | :---: | :--- |
| $\vec{u}, \vec{v}$ | Vector đơn vị $\in \mathbb{R}^2$ | Vector chỉ phương dọc hàng pin và vector pháp tuyến vuông góc hàng pin của từng String |
| $\Delta u, \Delta v$ | $\text{m}$ | Bước nhảy tâm tấm pin dọc theo trục hàng ($\vec{u}$) và vuông góc hàng ($\vec{v}$) |
| $\text{Cov}_r(u, \text{ID\_Pin})$ | — | Hiệp phương sai dọc theo từng hàng $r$ dùng để khóa dấu $\vec{u}$ chống bất định $\pm 180^\circ$ |
| $G_{\text{POA}}$ | $\text{W/m}^2$ | Cường độ bức xạ mặt trời trên mặt phẳng giàn pin (chuẩn IEC yêu cầu $G_{\text{POA}} \ge 600\text{ W/m}^2$) |
| $\varepsilon$ | Không thứ nguyên (`0,85`) | Hệ số phát xạ bức xạ nhiệt của mặt kính cường lực tấm pin ở góc chụp nadir |
| $T_{\max}, T_{\text{median\_string}}$ | $^\circ\text{C}$ | Nhiệt độ cực đại vùng lỗi và nhiệt độ trung vị tham chiếu của chuỗi pin |
| $\Delta T_{\text{measured}}$ | $^\circ\text{C}$ | Độ chênh lệch nhiệt độ đo thực tế: $\Delta T_{\text{measured}} = T_{\max} - T_{\text{median\_string}}$ |
| $\Delta T_{\text{norm}}$ | $^\circ\text{C}$ | Độ chênh lệch nhiệt độ quy chuẩn về $1000\text{ W/m}^2$ theo Điều 7.4 IEC TS 62446-3: $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \times (1000 / G_{\text{POA}})^x$ ($x = 1,5$ cho điểm nóng cục bộ `SingleHotSpot`; $x = 1,0$ cho bất thường diện rộng `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`) |
| $K$ | $\mathbb{R}^{3\times 3}$ | Ma trận thông số nội tại camera sau quy đổi gốc tâm quang học OpenCV (`P = K`) |
| $H_{\text{thermal}\rightarrow\text{rgb}}^{(h)}$ | $\mathbb{R}^{3\times 3}$ | Ma trận đồng đăng ký cảm biến Nhiệt sang RGB hiệu chuẩn tại tầng độ cao $h$ |
| $H_t$ | $\mathbb{R}^{3\times 3}$ | Ma trận chiếu phối cảnh `8-DoF Homography` từ khung ảnh $t$ xuống mặt phẳng `EPSG:32649` |
| $\kappa_8(A)$ | Không thứ nguyên | Số điều kiện của ma trận hệ phương trình DLT trước và sau chuẩn hóa đẳng hướng Hartley |
| $C_{ij}$ | $[0, 1]$ | Chi phí ghép cặp Hungarian giữa hộp lỗi dự đoán $i$ và tấm pin ứng viên $j$ trong bán kính $r = 0,524\text{ m}$ |
| $\Delta X(\%)$ | $\%$ | Độ chênh lệch tương đối: $\Delta X(\%) = \frac{X_{\text{đề xuất}} - X_{\text{cơ sở}}}{X_{\text{cơ sở}}} \times 100\%$ |

---

## 4. BỘ SỐ LIỆU CHUẨN V3 KHÓA CỨNG SAU MỐC GIỮA KỲ M2 (4 NHÀ MÁY NINH THUẬN)

### 4.1. Thống kê quy mô lưới Bản sao số chuẩn V3 (`EPSG:32649`) & Bản đồ `.pmtiles`

| Mã trạm | Tên nhà máy | Công suất (`MWp`) | Cảm biến Ortho (Module 1) | Số tấm gốc QGIS | Số tấm khôi phục vùng méo (`PCA`) | Tổng số tấm chuẩn V3 (`PostGIS`) | Dung lượng `.pmtiles` (`-z 15-21`) |
| :---: | :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **`TN19`** | Thuận Nam 19 | `49,0` | `DJI_ZH20T` (`87m`, `2,94 cm/px`) | `36.544` | `+195` | **`36.739`** | `12,72 MB` |
| **`BIM2`** | BIM 2 | `250,0` | `DJI_P1` (`100m`, `1,25 cm/px`) | `21.136` | `+282` | **`21.418`** | `24,85 MB` |
| **`TNDL`** | Thuận Nam Đức Long | `50,0` | `DJI_ZH20T` (`87m`, `2,94 cm/px`) | `50.566` | `+259` | **`50.825`** | `19,04 MB` |
| **`TT12`** | Thiên Tân 1.2 | `100,0` | `DJI_ZH20T` (`87m`, `2,94 cm/px`) | `31.778` | `+5.219` | **`36.997`** | `21,21 MB` |
| **TỔNG** | **04 Nhà máy** | **`449,0`** | **Đa cảm biến (`ZH20T` & `P1`)** | **`140.024`** | **`+5.955`** *(18 dãy ngược)* | **`145.979`** | **`77,81 MB`** *(`4.578` ô, `-80,01%` vs `z14-22`; `-22,01%` viền rỗng `z15-21`)* |

### 4.2. Các chỉ số thực nghiệm tham chiếu chéo liên Module (Không viết lệch khi nhắc tới Module khác)
- **Module 1 (SV1):** Bộ cắt mảnh Ortho V3 gồm **`927` mảnh gốc** (`1.076` train có `SeamAug`, `BIM2 Val = 7` ảnh / `585` hộp, `TNDL Val = 2`); `AI 1 (YOLO11s-OBB)` đạt **`98,63% mAP@50`** (Full Test; `98,55%` Strict Test; tiết kiệm `-22,90% GFLOPs` và `-14,97%` tham số so với `YOLOv8s-OBB`; `SeamlineShift` tăng `+3,48%` Recall vùng méo; `ONNX INT8 QDQ Static = 21,42 MiB`, `422,81 ms` CPU, `ΔmAP@50 = +0,0062%`); `cKDTree` `5.000` truy vấn mất **`0,0555 – 0,0685s`** (nhanh gấp **`3,1× – 11,4×`** vét cạn NumPy C / **`676× – 1.437×`** vét cạn Python thuần); `Sparse CG` giải `M = 3.000` trong **`1,43 ms`** (`3,63 ms` tổng gồm CSR) vs Dense `482,35 ms`; độ phủ khớp toàn trạm sau `Topological Snapping` đạt **`99,65%`** có trọng số (`145.471/145.979`; trung bình cộng 4 trạm `99,64%`, `BIM2` đạt `99,89%`), `Collinearity RMS -> 0,00 cm`, giảm **`90,05%`** khuyết lưới (`3,50% -> 0,35%`).
- **Module 2 (SV2):** Chia tập `footprint_strict 15m` đạt **`0,00%` rò rỉ** (`966` ảnh RGB, `2.306` ảnh Thermal); `AI 2A = 98,98% mAP@50` (`Strict Test = 99,46%` chấm trên Ultralytics `8.3.163` vs `8.4.224`, `8,64 ms`, `57,69 GFLOPs`, `ONNX INT8 = 9,59 MiB`), `AI 2B Overall = 69,60%` / `31m = 84,33% mAP@50` (`Strict Untouched 3 lớp = 79,15%`; `ONNX INT8 = 9,59 MiB`; *lưu ý: `ModuleOpenCircuit` có 0 mẫu Valid thực địa và 18 mẫu Test nằm trong tập chọn mô hình*); `Dual-Sensor` nâng tỷ lệ khớp `48,68% -> 79,25%` TB 3 độ cao TN19 (`75,83%` riêng 31m, `E2E 79,17%`); `Bidirectional Strip Homography + Negative-Space + Mass-Spring` trên `10.313 ICPs` đạt **`Median = 10,30 cm`**, **`P95 = 30,83 cm`** *(riêng `TT12` `109,96 cm` và `BIM2` `94,09 cm` duy trì QC thủ công)*, **`Mean IoU = 0,7473`**, **`RMSE_2D = 25,81 cm`** (`-93,3%` vs GPS thô); `Pruned Hungarian` trên `Golden Audit Set (N = 40)` đạt **`81,48%` độ chính xác trên nhóm tự xác nhận `AUTO_VERIFIED` (`22/27`)**, `13/40` chuyển `PENDING_QC`, Top-1 tổng thể `60%` (`+16,62%` trên nhóm tự xác nhận so với Greedy `64,86%`, `0,000%` xung đột gán trùng); `Multi-View` khử **`51,03%`** bản ghi trùng; Pipeline E2E Tuần 6 (`V6.3`, `171` cặp ảnh = 4 dải bay đại diện `stride = 1`) đồng bộ **`133` bản ghi / `131` tấm pin duy nhất** (`53 AUTO / 80 PENDING_QC = 60,15%` tổng bản ghi lỗi sau luật `LOW_DELTA_T < 2,0°C`, tương ứng `0,055%` tổng `145.979` tấm; `TN19: 116 [115 tấm]`, `BIM2: 12 [11 tấm]`, `TNDL: 5`, `TT12: 0` — kết quả âm có ý nghĩa vật lý tại `39m / 4,50 px/cell`, `Aisle-Intrusion = 11,63%`).
- **Module 3 (SV3):** `PostGIS ST_AsMVT` (đo trực tiếp `GIST` 10 ô `Z19` `37,97 KB/tile`: SQL **`8,56 ms/tile`** [`2,0s`] / **`8,75 ms`** [`30s`], HTTP Cache HIT **`Avg 2,48 – 3,15 ms`** tại `100–250 req/s` [`30s`, `P99 ≤ 5,82 ms`]; `500 req/s` tải ngắn `2,0s` đạt `Avg 5,26 ms` / `P95 13,90 ms`, còn tải bền `30s` bão hòa **`Avg 148,69 ms` / `P95 624,59 ms`** nhưng `0,00%` lỗi, RAM **`15,96–19,61 MiB`**; đối chứng `EXPLAIN ANALYZE` tại `TN19`: `Z18 = 63,65 ms / 646,74 KiB` nhanh hơn `140,33×` GeoJSON toàn trạm `8.931,47 ms`, `Z19 = 20,53 ms / 169,21 KiB` nhanh hơn `43,83×` GeoJSON `899,71 ms` trên cache ấm; nhẹ hơn `3,55×` & nhanh hơn `1,78×` MongoDB `2dsphere`); WASM sau `wasm-opt -Oz` đạt **`375,45 KB` raw / `149,81 KB` gzip-9** ở khung M1 tối giản Tuần 2 và **`990,25 KiB` raw / `343,91 KiB` gzip-6** ở bản UI SCADA đầy đủ Tuần 6; **đo trình duyệt thật `Edge / MapLibre 4.7.1` (`36.911` feature `TN19`, `120` lỗi, tách 2 môi trường):** *SwiftShader CPU* (`mvt_id` `0,143 ms` / `+1f = 35,52 ms` / `24,87 FPS` vs `promoteId` `0,067 ms` / `35,82 ms` / `25,81 FPS`) và *GPU thật Intel UHD D3D11* (`mvt_id` `0,237 ms` / `+1f = 6,96 ms` / **`144,02 FPS`**, P5 low `142,86` vs `promoteId` `0,137 ms` / `6,75 ms` / `144,01 FPS`); độ trễ đẩy màu lỗi `SSE` Tuần 6 (`V6.3`) đạt **`Median 5,22 ms` (`Max 27,78 ms` `< 100 ms`)**; xuất biên bản PDF thật bằng `Typst v0.12.0` CLI trong `spawn_blocking` đạt **`226,86 – 513,29 ms`** (mục tiêu CLI `< 550 ms`; `< 150 ms` áp dụng cho crate nhúng nội tiến trình).

### 4.3. Quy ước công thức Năng suất bay khảo sát (`ha/giờ`) thống nhất liên Module (Task 6.2)
- Công thức chung cho cảm biến nhiệt `DJI_ZH20T` (`640×512`, `v = 5,0 m/s`, `sidelap = 0,70`, hệ số hiệu dụng quay đầu hai đầu dải bay $\eta = 0,85$):
  $$\text{Swath} = 640 \times \frac{\text{GSD}_{\text{thermal}}}{100}, \quad \text{Năng suất (ha/giờ)} = \text{Swath} \times (1 - 0,70) \times 5,0 \times \frac{3600}{10000} \times 0,85$$
- Bảng chuẩn thống nhất cả TV1 & TV2: **`31m = 8,10 ha/giờ`** *(tại độ cao danh định `31,00 m`: `GSD = 2,756 ≈ 2,76 cm/px`; tại độ cao thực địa trung bình TN19 `30,99 m`: `GSD = 2,755 ≈ 2,75 cm/px`, năng suất `8,09 ha/giờ`)*, **`35m = 9,14 ha/giờ`**, **`42m = 10,97 ha/giờ`**, **`87m (Thermal) = 22,72 ha/giờ`** (`87m Ortho RGB ZH20T = 72,98 ha/giờ` với `v = 8,0 m/s`, `sidelap = 0,75`, `100m Ortho RGB DJI P1 = 78,34 ha/giờ` với `v = 10,0 m/s`, `sidelap = 0,75`).

### 4.4. Quy ước đơn vị dung lượng bộ nhớ & lưu trữ (`MB/MiB`, `KB/KiB`)
- **Hệ nhị phân (`1 KiB = 1.024 B`, `1 MiB = 1.048.576 B`):** Áp dụng thống nhất cho trọng số AI (`.pt`, `.onnx`: `AI 1 INT8 = 21,42 MiB`, `AI 2A/2B INT8 = 9,59 MiB`), gói biên dịch WebAssembly (`990,25 KiB` raw / `343,91 KiB` gzip-6), tệp PDF đầu ra (`51,15 KiB`) và RAM/VRAM tiến trình.
- **Hệ thập phân (`1 KB = 1.000 B`, `1 MB = 1.000.000 B`):** Áp dụng cho dung lượng lưu trữ/truyền tải mạng (`.pmtiles`: tổng `77,81 MB` chính xác / `77,82 MB` tổng làm tròn từng tệp; payload MVT/GeoJSON trong benchmark HTTP). Khi một bảng trong báo cáo ghi `MB`/`KB` theo công cụ đo, cần chú thích rõ hệ đếm ngay dưới bảng để tránh nhầm lẫn `~2,4%–4,8%`.

### 4.5. Số liệu chốt Tuần 7 (`7.0`, `7.0B-AI`, `7.0B-Web`, `7.0B-Geo`)
- **Hạ tầng Lai & Live VPS (`7.0` — `https://solargis.id.vn`):**
  - `NGINX Single-Origin` nén gói WASM UI đầy đủ giảm **`65,21%`** (`1.014.018 B → 352.731 B`, tức `990,25 KiB` raw / `344,46 KiB` gzip-6; phân biệt với khung M1 tối giản Tuần 2 `375,45 KB` raw).
  - `PMTiles HTTP 206` (`4/4` gói, tổng chính xác **`77.810.578 B = 77,81 MB`**): Local NGINX `Header 16 KB` `p50 = 5,16 ms` (`Chunk 32 KB` `p50 = 6,00 ms`); Cloudflare R2 công cộng (`https://cdn.solargis.id.vn`, `ACAO: https://solargis.id.vn`) lần đo live `25/12` đạt `Header 16 KB` TB `202,86 ms` (`Chunk 32 KB` TB `173,49 ms`).
  - CI tự động (`GitHub Actions`: `16/16` unit test Rust offline + `pytest` 3 phân hệ + push `ghcr.io` theo `sha-<7>` & `latest`) và CD bán tự động (`docker compose pull && up -d` theo SHA trên VPS).
  - Lưu ý trích dẫn độ trễ `SSE`: số `511,55 ms` ở Tuần 7 là thời gian **mở kết nối HTTPS qua Internet**; SLA đẩy sự kiện `< 100 ms` trích số nội bộ Tuần 6 (**`Median 5,22 ms`, `Max 27,78 ms`**).
  - Nghiệm thu live 4 nhà máy (`DEMO_TN19_35M`, `DEMO_BIM2_20M`, `DEMO_TNDL_34M`, `DEMO_TT12_39M`, `DJI_DIRP_NATIVE_SDK` cô lập subprocess `0` crash): **`10` bản ghi lỗi ghép chuẩn CAD** (`TN19: 7`, `TNDL: 3`) và **`24` quan sát ngoài lưới CAD** được chủ động bật cảnh báo QC trên HUD (`TN19: 4`, `BIM2: 15`, `TT12: 5`).
- **Hồ sơ Non-IID, Kiểm toán `TT12` & Kiểm chứng Trực quan (`7.0B-Geo`):**
  - Hồ sơ 4 trạm khớp `100%` chuẩn V3 (`145.979` tấm, `+5.955` PCA, `18` dãy ngược, `133` lỗi thật Tuần 6 = `116 / 12 / 5 / 0`); `TT12` chịu `14,11%` méo seamline (`+5.219` tấm), `BIM2` dùng `DJI_P1/M2EA` Non-RTK (`luma = 126,19` vs `171,58` của `TT12`).
  - Kiểm toán mẫu phân tầng độc lập `TT12`: nhánh **PCA V3** đạt **`79/80 = 98,75%`** Visual Precision so với `16/20 = 80,00%` của ứng viên ONNX-only dư (khác cỡ mẫu `N=80` vs `N=20`).
  - `Warped UAV RGB over Ortho Z21`: `8/8` ca đối chiếu trực quan Tầng 1 (`ECC = 0,1943 – 0,4157`; **`6/8` ca đạt `ECC ≥ 0,30`**, `2` ca tương quan yếu `TN19_0070: 0,1943` và `BIM2_DJI_0047: 0,2403` tách riêng chẩn đoán).
- **Mô phỏng Cross-Silo `PFL + QC-Driven AL` trên `AI 2B` (`7.0B-AI` — Colab GPU, quota `≤ 50%`):**
  - `692/1.388` ảnh train (tiết kiệm **`50,14%`** nhãn); băng thông `FP16` của `FedPer+FedBN` là **`137,33 MB/vòng`** (`686,66 MB / 5 vòng`, **`-11,93%`** vs `FedAvg`, giảm **`95,58%`** vs `15.527,20 MB` ảnh UAV gốc, TB `11,187 ≈ 11,19 MB/cặp`).
  - Phân biệt rõ 2 chế độ đánh giá `Global Baseline`: **`69,60%`** (pooled 4 lớp Tuần 2) vs **`64,10%`** (Client-Routed weighted `476` ảnh trên Colab GPU Tuần 7).
  - **`4c. FedPer+FedBN + QC-Driven AL`** đạt: `Full Test (476, Client-Routed)` = **`68,25%`** (`+4,15%` vs Global, `+0,87%` vs `FedAvg+Random 67,38%`), `TN19` = **`75,97%`**, `TT12 HardAGC` = **`14,49%`** (`2,26×` so với `6,40%`), `Strict Test (329, shared_checkpoint_fallback)` = **`77,37%`**; còn `Macro 4-Plant` = `59,73%` (thấp hơn `FedAvg+Random 65,94%` do phương sai cỡ mẫu siêu nhỏ tại `TNDL` `5` ảnh và `BIM2` `22` ảnh).
