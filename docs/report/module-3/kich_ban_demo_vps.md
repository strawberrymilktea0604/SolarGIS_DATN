# KỊCH BẢN DEMO LIVE TRÊN VPS (`https://solargis.id.vn`)

> **Trạng thái nền tảng đã nghiệm thu (`2026-12-25`):**
> - Website: `https://solargis.id.vn` (`HTTP 200`, Cloudflare HTTPS + 4 security headers)
> - Healthcheck: `/api/health` (`db_ping_ms = 0.28`, PostGIS + Redis connected)
> - Dữ liệu lưới CAD nền: **`145.979` tấm pin** (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`)
> - Bản đồ nền Ortho `PMTiles`: Cloudflare R2 `https://cdn.solargis.id.vn/*.pmtiles` (`HTTP 206` + CORS đúng `https://solargis.id.vn`)
> - Luồng thời gian thực SSE: `/api/events/stream` (`HTTP 200`, `text/event-stream`, tắt gzip)

---

## 1. Danh mục cặp ảnh mẫu chọn lọc (Phân chia theo từng Nhà máy — Độ cao)

Tất cả cặp ảnh được đối chiếu từ `data/raw/Dataset gốc/` với nhãn ground-truth `DatasetThermal_15m_split` (`0=SingleHotSpot`, `1=MultiHotSpot`, `2=Bypass`, `3=ModuleOpenCircuit`).

### 1.1. `TN19` — Thuận Nam 19 (`DJI_ZH20T`, RTK, Landscape)

| Độ cao | Phân loại | Thư mục con | Cặp tệp (`_T` + `_W`) | Nhãn GT (`DatasetThermal_15m_split`) | Dung lượng |
| :---: | :---: | :--- | :--- | :--- | ---: |
| **31M** | **Có lỗi** | `Thuận Nam 19/31M T1` | `DJI_20260411083812_0292_T.JPG` + `DJI_20260411083812_0292_W.JPG` | **10 boxes** (`SingleHotSpot`, `MultiHotSpot`, `Bypass`) · `train` | 10,97 MB |
| **31M** | **Có lỗi** | `Thuận Nam 19/31M T1` | `DJI_20260411083900_0316_T.JPG` + `DJI_20260411083900_0316_W.JPG` | **11 boxes** (`SingleHotSpot`, `MultiHotSpot`, `Bypass`) · `train` | 10,96 MB |
| **31M** | **Không nhãn (tham khảo)** | `Thuận Nam 19/31M T1` | `DJI_20260411083814_0293_T.JPG` + `DJI_20260411083814_0293_W.JPG` | Không có trong nhãn (`unlabeled`) | 10,90 MB |
| **35M** | **Có lỗi** *(ưu tiên demo)* | `Thuận Nam 19/35M T3` | `DJI_20260411104247_0212_T.JPG` + `DJI_20260411104247_0212_W.JPG` | **9 boxes** (`SingleHotSpot`, `MultiHotSpot`, `Bypass`) · **`test`** | 10,77 MB |
| **35M** | **Có lỗi** | `Thuận Nam 19/35M T4` | `DJI_20260411112148_0474_T.JPG` + `DJI_20260411112148_0474_W.JPG` | **3 boxes** (`SingleHotSpot`, `Bypass`) · **`test`** | 10,77 MB |
| **35M** | **Không nhãn (tham khảo)** | `Thuận Nam 19/35M T1` | `DJI_20260411094851_0012_T.JPG` + `DJI_20260411094851_0012_W.JPG` | Không có trong nhãn (`unlabeled`) | 10,05 MB |
| **42M** | **Có lỗi** | `Thuận Nam 19/42M T4` | `DJI_20260411122254_0113_T.JPG` + `DJI_20260411122254_0113_W.JPG` | **3 boxes** (`Bypass`) · **`test`** | 10,79 MB |
| **42M** | **Không nhãn (tham khảo)** | `Thuận Nam 19/42M T2` | `DJI_20260411115417_0001_T.JPG` + `DJI_20260411115417_0001_W.JPG` | Không có trong nhãn (`unlabeled`) | 11,64 MB |

### 1.2. `BIM2` — BIM 2 (`DJI_M2EA`, Non-RTK, đánh số `_T/_W` liền kề)

> *Lưu ý:* `DJI_M2EA` lưu ảnh nhiệt và ảnh RGB theo số thứ tự kế nhau (VD: `DJI_0161_T.JPG` đi với `DJI_0162_W.JPG`).

| Độ cao | Phân loại | Thư mục con | Cặp tệp (`_T` + `_W`) | Nhãn GT (`DatasetThermal_15m_split`) | Dung lượng |
| :---: | :---: | :--- | :--- | :--- | ---: |
| **20M** | **Có lỗi** *(ưu tiên demo)* | `BIM2/20M` | `DJI_0161_T.JPG` + `DJI_0162_W.JPG` | **1 box** (`SingleHotSpot`) · **`test`** (`BIM2__20M`) | 18,53 MB |
| **20M** | **Có lỗi** | `BIM2/20M` | `DJI_0163_T.JPG` + `DJI_0164_W.JPG` | **1 box** (`SingleHotSpot`) · **`test`** (`BIM2__20M`) | 17,73 MB |
| **20M** | **Không nhãn (tham khảo)** | `BIM2/20M` | `DJI_0001_T.JPG` + `DJI_0002_W.JPG` | Không có trong nhãn (`unlabeled`) | 16,00 MB |
| **30M (GSD3)** | **Có lỗi** *(ưu tiên demo)* | `BIM2/GSD3 T1` | `DJI_0128_T.JPG` + `DJI_0129_W.JPG` | **2 boxes** (`SingleHotSpot`, `MultiHotSpot`) · **`test`** (`BIM2__SGD3`) | 17,09 MB |
| **30M (GSD3)** | **Có lỗi** | `BIM2/GSD3 T1` | `DJI_0130_T.JPG` + `DJI_0131_W.JPG` | **2 boxes** (`SingleHotSpot`, `MultiHotSpot`) · **`test`** (`BIM2__SGD3`) | 17,08 MB |
| **30M (GSD3)** | **Không nhãn (tham khảo)** | `BIM2/GSD3 T1` | `DJI_0002_T.JPG` + `DJI_0003_W.JPG` | Không có trong nhãn (`unlabeled`) | 17,04 MB |

### 1.3. `TNDL` — Thuận Nam Đức Long (`DJI_ZH20T`, RTK, ít lỗi thực tế)

| Độ cao | Phân loại | Thư mục con | Cặp tệp (`_T` + `_W`) | Nhãn GT (`DatasetThermal_15m_split`) | Dung lượng |
| :---: | :---: | :--- | :--- | :--- | ---: |
| **34M (GSD3)** | **Có lỗi** *(ưu tiên demo)* | `Thuận Nam Đức Long/GSD3 T1` | `DJI_20260411150321_0189_T.JPG` + `DJI_20260411150321_0189_W.JPG` | **2 boxes** (`MultiHotSpot`) · **`test`** | 10,62 MB |
| **34M (GSD3)** | **Có lỗi** | `Thuận Nam Đức Long/GSD3 T1` | `DJI_20260411150319_0188_T.JPG` + `DJI_20260411150319_0188_W.JPG` | **1 box** (`MultiHotSpot`) · **`test`** | 10,52 MB |
| **34M (GSD3)** | **Không nhãn (tham khảo)** | `Thuận Nam Đức Long/GSD3 T1` | `DJI_20260411145707_0002_T.JPG` + `DJI_20260411145707_0002_W.JPG` | Không có trong nhãn (`unlabeled`) | 11,18 MB |

### 1.4. `TT12` — Thiên Tân 1.2 (`DJI_ZH20T`, RTK, ĐMT mặt đất `HardAGC` 39m)

| Độ cao | Phân loại | Thư mục con | Cặp tệp (`_T` + `_W`) | Nhãn GT (`DatasetThermal_15m_split`) | Dung lượng |
| :---: | :---: | :--- | :--- | :--- | ---: |
| **39M (GSD1)** | **Có lỗi** | `Thiên Tân/GSD1 T6` | `DJI_20260412093018_0005_T.JPG` + `DJI_20260412093018_0005_W.JPG` | **3 boxes** (`SingleHotSpot`, `MultiHotSpot`, `Bypass`) · `train` | 9,91 MB |
| **39M (GSD1)** | **Có lỗi** | `Thiên Tân/GSD1 T4` | `DJI_20260412101440_0035_T.JPG` + `DJI_20260412101440_0035_W.JPG` | **2 boxes** (`MultiHotSpot`, `Bypass`) · `valid` | 9,97 MB |
| **39M (GSD1)** | **Không lỗi (0 box GT)** | `Thiên Tân/GSD1 T5` | `DJI_20260412095835_0021_T.JPG` + `DJI_20260412095835_0021_W.JPG` | **`0` box GT** (`valid`) | 10,32 MB |
| **39M (GSD1)** | **Không lỗi (0 box GT)** | `Thiên Tân/GSD1 T5` | `DJI_20260412095839_0023_T.JPG` + `DJI_20260412095839_0023_W.JPG` | **`0` box GT** (`valid`) | 10,03 MB |

---

## 2. Kịch bản Trình diễn Live (~5–7 phút trên `https://solargis.id.vn`)

### Bước 1 — Trình bày kiến trúc & bản đồ nền R2 (`~1 phút`)
1. Mở **`https://solargis.id.vn`** (mở DevTools `Network` nếu muốn minh họa `HTTP 206` từ `https://cdn.solargis.id.vn/*.pmtiles`).
2. Chuyển nhanh qua 4 nhà máy (`TN19` → `BIM2` → `TNDL` → `TT12`), chỉ ra tổng **`145.979` tấm pin** và nền Ortho tải theo byte-range (`PMTiles` trên Cloudflare R2).
3. Nhắc nhanh `/api/events/stream` đang mở luồng SSE realtime (`200 text/event-stream`, tắt gzip).

### Bước 2 — Demo luồng phát hiện lỗi chuẩn (`TN19 — 35M` hoặc `31M`, `~2 phút`)
1. Chọn **`TN19`**, tạo đợt bay mới (VD: `DEMO_TN19_35M`).
2. Upload 2 cặp ảnh:
   - `Thuận Nam 19/35M T3/DJI_20260411104247_0212_{T,W}.JPG` (nhiều lớp lỗi `test`: `SingleHotSpot`, `MultiHotSpot`, `Bypass`).
   - `Thuận Nam 19/35M T4/DJI_20260411112148_0474_{T,W}.JPG` (ca `test` bổ sung).
3. Quan sát UI tự cập nhật realtime qua **SSE** (không cần F5): tấm pin đổi màu `CoA 2 / CoA 3`, bảng lỗi hiện thông số $\Delta T_{\text{measured}}$, $\Delta T_{1000\text{W/m}^2}$, trạng thái `AUTO_VERIFIED` / `PENDING_QC` và ảnh crop `_T/_W`.

### Bước 3 — Demo Human-in-the-Loop & Điểm nối Active Learning `7.0B-Web` (`~1 phút`)
1. Bấm vào 1 tấm lỗi trên `DEMO_TN19_35M`, chọn **`HUMAN_CONFIRMED`** (hoặc sửa lớp rồi **`HUMAN_CORRECTED`**).
2. Mở tab mới gọi trực tiếp:
   - `https://solargis.id.vn/api/campaigns/<campaign_id>/al_dataset_export?format=json`
   - `https://solargis.id.vn/api/campaigns/<campaign_id>/al_dataset_export?format=yolo`
3. Chỉ rõ gói JSON trả `solargis.al_export.v1` + `thermal_filename` + `mean_aisle_intrusion_rate` và file `.txt` xuất nhãn **YOLO-OBB 8 tọa độ** sẵn sàng nạp lại vào vòng lặp Active Learning (`qc_active_learning.py`).

### Bước 4 — Demo khác biệt cảm biến & trạm ít lỗi (`BIM2` & `TNDL`, `~1 phút`)
1. **Minh họa `BIM2` (`DJI_M2EA` Non-RTK):** Upload `BIM2/GSD3 T1/DJI_0128_T.JPG + DJI_0129_W.JPG` (hoặc `BIM2/20M/DJI_0161_T.JPG + DJI_0162_W.JPG`) để cho thấy hệ thống xử lý cả ảnh đặt tên nối tiếp `_T/_W` khác cảm biến `ZH20T`.
2. **Minh họa `TNDL` (`34M`):** Upload `Thuận Nam Đức Long/GSD3 T1/DJI_20260411150321_0189_{T,W}.JPG` (ca `MultiHotSpot` trên tập `test`).

### Bước 5 — Demo tính trung thực khoa học & HUD cảnh báo QC (`TT12 — 39M`, `~1 phút`)
1. Chọn **`TT12`**, tạo đợt bay `DEMO_TT12_39M`, upload 1 cặp **không lỗi GT** (`Thiên Tân/GSD1 T5/DJI_20260412095835_0021_{T,W}.JPG`) và 1 cặp **có lỗi GT** (`Thiên Tân/GSD1 T6/DJI_20260412093018_0005_{T,W}.JPG`).
2. Giải thích rõ cho Hội đồng: do **`TT12` bay ở `39m` (`4,50 px/cell < 5×5` theo IEC Annex A.1) kèm bão hòa `HardAGC`**, nếu AI bỏ sót hoặc `Aisle-Intrusion > 8%`, hệ thống **chủ động bật cảnh báo QC dải bay trên HUD** (và lưu bền vững vào Redis) để nhắc kỹ sư bay thấp hơn (`31–35m`) và kiểm tra thủ công — không kết luận sai là "nhà máy không có lỗi".

### Bước 6 (Tùy chọn) — Dọn đợt bay demo sau khi kết thúc
- Có thể giữ lại `DEMO_TN19_35M` làm dữ liệu mẫu trên VPS, hoặc xóa các campaign nháp trống bằng `DELETE /api/plants/{plant_code}/campaigns/empty`.
