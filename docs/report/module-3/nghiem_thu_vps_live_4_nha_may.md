# BÁO CÁO TỔNG KẾT NGHIỆM THU VPS LIVE 4 NHÀ MÁY (`https://solargis.id.vn`)

- **Thời điểm đo kiểm:** `2026-12-25T07:30:16Z` (`14:30 ICT`).
- **Phạm vi:** Nghiệm thu thực tế toàn trình qua Internet công cộng (Cloudflare HTTPS `Full (Strict)` + Cloudflare R2 `PMTiles`) trên đủ **04 nhà máy** (`TN19`, `BIM2`, `TNDL`, `TT12`), **không chạy giả lập** (`mode=REAL_AI`, `DJI_DIRP_NATIVE_SDK` cô lập subprocess).
- **Tệp số liệu gốc:** [week7_live_vps_4plants_benchmark.json](metrics/week7_live_vps_4plants_benchmark.json).
- *Ghi chú phạm vi:* Toàn bộ số liệu dưới đây được truy vấn trực tiếp qua HTTPS công cộng từ VPS. Các lệnh nội bộ Docker (`docker logs`, `psql`, `redis-cli`) cần quyền SSH trực tiếp trên máy chủ VPS nếu cần đính kèm thêm vào Phụ lục.

---

## 1. Benchmark Hạ tầng Production, SSE & API Core

| Hạng mục | Endpoint | Kết quả | Độ trễ thực đo (Internet → Cloudflare → VPS) | Chi tiết xác minh |
| :--- | :--- | :---: | :---: | :--- |
| **Frontend WASM / HTML** | `GET /` | `HTTP 200` | `372,96 ms` | `2.070 B`, `Server: cloudflare` *(lần nghiệm thu trước đã xác nhận đủ 4 header: `HSTS`, `X-Frame-Options`, `nosniff`, `Referrer-Policy`)* |
| **Healthcheck DB + Redis** | `GET /api/health` | `HTTP 200` | Trung vị **`466,35 ms`** (`437,14 / 466,35 / 498,11`) | `db_ping_ms = 0,26 ms`, `postgis_connected = true`, `redis_connected = true` |
| **Danh mục 4 nhà máy** | `GET /api/plants` | `HTTP 200` | Trung vị **`531,99 ms`** (`1.141,81 / 359,95 / 531,99`) | Đúng **`145.979` tấm pin** (`TN19: 36.739`, `BIM2: 21.418`, `TNDL: 50.825`, `TT12: 36.997`) |
| **SSE Realtime Stream** | `GET /api/events/stream` | `HTTP 200` | **`511,55 ms`** | `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `Content-Encoding: None` (tắt gzip đúng chuẩn SSE) |

---

## 2. Benchmark Cloudflare R2 `PMTiles` (`HTTP 206 Byte-Range` + CORS)

Kiểm tra trực tiếp với `Origin: https://solargis.id.vn`, đọc `16 KB` header (`bytes=0-16383`) và `32 KB` chunk (`bytes=16384-49151`):

| Nhà máy | URL R2 Public | Kích thước (bytes) | Header `16 KB` (`HTTP 206`) | Chunk `32 KB` (`HTTP 206`) | Magic | CORS `ACAO` |
| :---: | :--- | ---: | ---: | ---: | :---: | :--- |
| **`TN19`** | `https://cdn.solargis.id.vn/tn19_ortho.pmtiles` | `12.716.707` | `271,88 ms` | `150,66 ms` | `PMTiles` | `https://solargis.id.vn` |
| **`BIM2`** | `https://cdn.solargis.id.vn/bim2_ortho.pmtiles` | `24.847.586` | `173,49 ms` | `194,42 ms` | `PMTiles` | `https://solargis.id.vn` |
| **`TNDL`** | `https://cdn.solargis.id.vn/tndl_ortho.pmtiles` | `19.036.758` | `159,78 ms` | `147,91 ms` | `PMTiles` | `https://solargis.id.vn` |
| **`TT12`** | `https://cdn.solargis.id.vn/tt12_ortho.pmtiles` | `21.209.527` | `206,30 ms` | `200,97 ms` | `PMTiles` | `https://solargis.id.vn` |
| **Tổng cộng** | — | **`77.810.578` (`77,81 MB`)** | TB **`202,86 ms`** | TB **`173,49 ms`** | **4/4 PASS** | **4/4 PASS** |

---

## 3. Kết quả Thực nghiệm Live 4 Nhà máy (`REAL_AI`)

| Nhà máy | Chiến dịch & UUID | Cảm biến / Độ cao / GSD | Trạng thái | Lỗi ghép CAD (`CoA 2 / CoA 3`) | Phân bố `qc_status` | `Unmatched` / `Aisle-Intr` | `al_dataset_export` (`JSON` / `YOLO` ms) |
| :---: | :--- | :---: | :---: | :---: | :--- | :---: | :---: |
| **`TN19`** | `DEMO_TN19_35M`<br>`1ef3417d-8661-4169-879e-ef989e6d2947` | `DJI_ZH20T` · `35,0 m` · `3,11 cm/px` | `COMPLETED` | **`7`** (`4 / 3`) | `AUTO_VERIFIED: 5`<br>`HUMAN_CONFIRMED: 1`<br>`PENDING_QC: 1` | `4` / **`42,14%`**<br>(`warn=True`) | **`1` mẫu** (`confirmed=1`)<br>`228,13 ms` / `241,94 ms` |
| **`BIM2`** | `DEMO_BIM2_20M`<br>`1f370455-391f-4749-bf63-90eb97aa1544` | `DJI_M2EA` · `20,0 m` · `2,67 cm/px` | `COMPLETED` | **`0`** (`0 / 0`) | Cảnh báo QC dải bay trên HUD | `15` / `0,00%`<br>(`warn=False`) | `0` mẫu<br>`213,56 ms` / `237,20 ms` |
| **`TNDL`** | `DEMO_TNDL_34M`<br>`9b44aae8-08e4-43dd-8d75-63c69c1f3437` | `DJI_ZH20T` · `34,0 m` · `3,02 cm/px` | `COMPLETED` | **`3`** (`3 / 0`) | `HUMAN_CONFIRMED: 1`<br>`PENDING_QC: 2` | **`0`** / **`6,72%`**<br>(`warn=False`) | **`1` mẫu** (`confirmed=1`)<br>`222,00 ms` / `240,87 ms` |
| **`TT12`** | `DEMO_TT12_39M`<br>`afdc9e2b-f282-483f-9d24-27475bcb2c16` | `DJI_ZH20T` · `39,0 m` · `3,47 cm/px` | `COMPLETED` | **`0`** (`0 / 0`) | Cảnh báo QC dải bay trên HUD | `5` / `0,00%`<br>(`warn=False`) | `0` mẫu<br>`270,77 ms` / `239,13 ms` |

- Độ trễ API `GET /api/campaigns/:id/fault_states`: **`235,94 – 266,19 ms`** (ổn định trên cả 4 nhà máy).
- **Tổng số bản ghi lỗi ghép chuẩn CAD:** **`10` bản ghi** (`TN19: 7`, `TNDL: 3`) — **100% khớp** trạng thái trên bản đồ, bảng QC và PDF.
- **Tổng quan sát bất thường ngoài lưới CAD được hệ thống chủ động gắn cảnh báo QC:** **`24` quan sát** (`TN19: 4`, `BIM2: 15`, `TT12: 5`).

---

## 4. Chi tiết 10 Bản ghi Lỗi & Kiểm chứng Xuất nhãn `YOLO-OBB` 8 Tọa độ Live

### 4.1. Danh sách 10 bản ghi lỗi ghép thành công (`TN19` + `TNDL`)

| # | Nhà máy | `mvt_id` | Hình thái lỗi | Phân hạng IEC | Ưu tiên O&M | Trạng thái QC |
| :-: | :---: | ---: | :--- | :---: | :---: | :---: |
| 1 | `TN19` | `8541` | `Bypass` | `CoA 3` | `HIGH` | **`HUMAN_CONFIRMED`** |
| 2 | `TN19` | `8903` | `Bypass` | `CoA 3` | `HIGH` | `AUTO_VERIFIED` |
| 3 | `TN19` | `8907` | `MultiHotSpot` | `CoA 2` | `MEDIUM` | `AUTO_VERIFIED` |
| 4 | `TN19` | `8908` | `SingleHotSpot` | `CoA 2` | `LOW` | `AUTO_VERIFIED` |
| 5 | `TN19` | `8911` | `SingleHotSpot` | `CoA 2` | `LOW` | `AUTO_VERIFIED` |
| 6 | `TN19` | `8912` | `Bypass` | `CoA 3` | `HIGH` | `AUTO_VERIFIED` |
| 7 | `TN19` | `16783` | `SingleHotSpot` | `CoA 2` | `LOW` | `PENDING_QC` |
| 8 | `TNDL` | `82012` | `MultiHotSpot` | `CoA 2` | `MEDIUM` | **`HUMAN_CONFIRMED`** |
| 9 | `TNDL` | `83151` | `SingleHotSpot` | `CoA 2` | `LOW` | `PENDING_QC` |
| 10 | `TNDL` | `83157` | `MultiHotSpot` | `CoA 2` | `MEDIUM` | `PENDING_QC` |

### 4.2. Dòng nhãn `YOLO-OBB` 8 tọa độ thực đo từ `GET /api/campaigns/:id/al_dataset_export?format=yolo`
- **`TN19` (`mvt_id=8541`, `Bypass`, `HUMAN_CONFIRMED`):**
  ```text
  2 0.211422 0.125938 0.260562 0.127676 0.263391 0.003457 0.214250 0.001719
  ```
- **`TNDL` (`mvt_id=82012`, `MultiHotSpot`, `HUMAN_CONFIRMED`):**
  ```text
  1 0.991313 0.193691 0.991750 0.123047 0.866469 0.121816 0.866031 0.192480
  ```
  → Khép kín hoàn toàn vòng lặp **Human-in-the-Loop (`CLO2`) → Active Learning (`7.0B-AI`)** trên môi trường live VPS.

---

## 5. Kết luận Nghiệm thu & Các Bug Live Đã Khắc phục trong Đợt Triển khai

1. **Đã xử lý triệt để 04 sự cố thực tế phát hiện trong quá trình demo live trên VPS:**
   - **Cô lập subprocess `DJI_DIRP_NATIVE_SDK` (`0722de0`):** Giải quyết hoàn toàn lỗi `SIGSEGV` trong `libdirp.so` (`dirp_destroy`) trên `BIM2` (`DJI_M2EA`) Linux x86_64 — worker chạy mượt **`0` crash**.
   - **Chuẩn hóa `YOLO-OBB` mixed-scale (`6b7a70a`):** Sửa lỗi kẹp `x = 1.000000` khi `normalized_pct: true` đi kèm `corners` pixel gốc (`640 × 512`).
   - **Hiển thị `Tỷ lệ cần QC (CLO2)` trên PDF (`6b7a70a`):** Bổ sung `round_4()` cho tỷ lệ nhỏ (`< 0,01%`), thực đo PDF `DEMO_TN19_35M` hiển thị đúng `0.0054% (trên 36739 tấm · Mục tiêu < 1,5%)`.
   - **Sửa biến Typst (`1352569`):** `#summary.total_modules` → `#plant.total_modules` trong `iec_62446_3_report.typ`.
2. **Đánh giá khoa học kết quả trên 4 trạm:**
   - **Đạt chuẩn RTK & IEC (`TN19`, `TNDL`):** Định vị chính xác `10` bản ghi lỗi, duyệt `HUMAN_CONFIRMED` và xuất đúng nhãn `YOLO-OBB` 8 tọa độ live + biên bản PDF IEC TS 62446-3.
   - **Giới hạn vật lý / thiếu dải chồng lấn (`BIM2`, `TT12`):** Phát hiện `15` (`BIM2`) và `5` (`TT12`) quan sát bất thường nhiệt ngoài lưới CAD và **chủ động bật cảnh báo QC dải bay trên HUD** thay vì gán sai tọa độ — phù hợp hoàn toàn với kết quả âm có ý nghĩa vật lý trên `TT12_39M` ở Tuần 6 (`task6_1`).
3. **Phán quyết nghiệm thu VPS Production (`7.0.5` & `7.0B-Web`):** **`ĐẠT (PASS)`** — sẵn sàng trình diễn trực tiếp trước Hội đồng.
