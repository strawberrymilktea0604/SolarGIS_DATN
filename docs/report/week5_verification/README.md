# Báo cáo Kiểm thử Xác minh Tuần 5 (4 Bước — Chạy trên Docker thật nhánh `fix/week4-audit-reconcile-and-docs-sync`)

Tất cả 4 hạng mục kiểm thử ưu tiên sau kiểm toán Tuần 4 đã được thực thi trực tiếp trên hệ thống Docker đang chạy (`solargis_frontend`, `solargis_backend`, `solargis_ai_worker` chế độ `REAL_AI` + `DJI SDK Ready=True`, `solargis_redis`, `solargis_postgis`).

---

## Bước 1 — Kiểm tra trực quan `20` candidate điền khuyết (Module 1) & ma trận ngưỡng IEC

- **Script:** [verify_week5_step1_gap_candidates.py](../../../modules/module1_ortho_pipeline/scripts/verify_week5_step1_gap_candidates.py)
- **Minh chứng:** [step1_gap_candidates_contact_sheet.png](figures/step1_gap_candidates_contact_sheet.png) | [step1_gap_candidates_and_iec.json](metrics/step1_gap_candidates_and_iec.json) | [step1_gap_candidates_all.csv](metrics/step1_gap_candidates_all.csv)
- **Kết quả candidate điền khuyết (từ bộ ONNX cục bộ `ai1_onnx_predictions`):**
  - Tổng: **`77` candidate mới** (`TN19: 1`, `TNDL: 0`, `TT12: 73`, `BIM2: 3`). *(Lưu ý: `20` candidate trong README `task4_1` đến từ thư mục PyTorch `ai1_predictions` không lưu cục bộ).*
  - Contact-sheet `20` mẫu đại diện (`TN19=1`, `BIM2=3`, `TT12=16` rải đều) đối chiếu trực tiếp trên nền `PMTiles z=21`:
    - **`18/20` mẫu (`90%`)** (`#1` TN19, `#2–#4` BIM2, `#5–#15`, `#18–#20` TT12) rơi đúng vào **tấm pin thật bị thiếu** trong lưới `.gpkg` màu xanh lơ.
    - **`2/20` mẫu (`10%`)** (`#16` `conf=0,60` vùng lóa/vũng nước seamline; `#17` `conf=0,44` mép mờ seamline) ở mức biên cần duyệt QC.
- **Ma trận ngưỡng IEC TS 62446-3:2017 (Table 3 & Annex A.1 — `cos(30°) = 0,866`):**
  - `DJI_ZH20T`: tại `30,0 m` đạt cả **nadir (`5,85 px/cell`)** lẫn **góc nghiêng `30°` (`5,07 px/cell`)**; tại `31,0 m` đạt nadir (`5,66`) nhưng hơi dưới ở `30°` (`4,90`); tại `35,0 m` sát biên nadir (`5,01`) và không đạt ở `30°` (`4,34`).
  - `DJI_M2EA`: chỉ đạt đủ cả nadir & `30°` ở `20,0 m` (`5,85` / `5,07 px/cell`).
  - Khoảng trống UI hiện tại đã ghi nhận rõ: `GsdIecBadge` chưa cảnh báo tốc độ gió `> 4 Bft (7,9 m/s)` và chưa xét hệ số `cos(30°)`.

---

## Bước 2 — Giải mã nhị phân MVT Protobuf & đối chiếu tương đương (`PostGIS` vs `Rust Axum`)

- **Script:** [verify_week5_step2_mvt_equivalence.py](../../../modules/module3_digital_twin_app/scripts/verify_week5_step2_mvt_equivalence.py) (bộ giải mã MVT v2 thuần Python, không phụ thuộc thư viện ngoài; đã nâng cấp thêm giải mã `geom_type` + `geometry` và ghi `git_commit_sha`)
- **Minh chứng:** [step2_mvt_equivalence_audit.json](metrics/step2_mvt_equivalence_audit.json)

**Kết quả chạy lại trên `main` (commit `55be6bb`, Docker đang chạy):**

| Ô Tile | `PostGIS` (B / SQL ms) | `Axum` (B / First / Warm Med ms) | Chênh byte | Feature (`PG` / `Axum`) | Lệch `mvt_id` | Lệch thuộc tính | **Lệch `geometry`** | `ETag 304` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Z18_TN19`** (`210335/122697`) | `659.266 B` / `271,24 ms` | `656.788 B` / `123,89 ms` / **`4,37 ms`** | `-2.478 B` (`-0,38%`) | **`8.384 / 8.384`** | **`0`** | **`0`** | **`0`** | `304` |
| **`Z19_TN19`** (`420670/245394`) | `171.910 B` / `51,50 ms` | `171.910 B` / `55,32 ms` / **`2,06 ms`** | **`0 B` (trùng khớp từng byte)** | **`2.238 / 2.238`** | **`0`** | **`0`** | **`0`** | `304` |

- **Kết luận giải mã (đã bao gồm `geometry`):** Cả `Z18` lẫn `Z19` đều trả **`0` lệch `mvt_id`, `0` lệch thuộc tính và `0` lệch `geometry`**. Chênh lệch `2.478 B` ở `Z18` đến từ thứ tự đóng gói protobuf/zigzag.

*(Số liệu lịch sử lần chạy trước khi thêm giải mã geometry: `Z18` `658.498 B` vs `639.704 B`, `8.384/8.384` feature, `0` lệch ID/thuộc tính.)*

---

## Bước 3 — Upload ảnh UAV DJI thật (`SOF + XMP + dispatch_redis=true`) & kiểm thử Retry/Idempotency

- **Script:** [verify_week5_step3_real_uav_upload.py](../../../modules/module3_digital_twin_app/scripts/verify_week5_step3_real_uav_upload.py)
- **Minh chứng:** [step3_real_uav_upload_idempotency.json](metrics/step3_real_uav_upload_idempotency.json)
- **Kết quả thực thi end-to-end (5 cặp ảnh thật `TN19/31M T1`, tổng `36,40 MB`):**
  - Upload HTTP: **`545,13 ms`** (server **`515,58 ms`**, thông lượng **`9,7 cặp/giây`** trên ảnh thật — thực tế hơn nhiều so với fixture `3,6 KB` ở Tuần 4).
  - Bóc tách metadata vào `raw_image_pairs`: **`5/5`** có `lrf_target_distance_m`, **`5/5`** `rtk_fix_flag = 50`, **`5/5`** `dewarp_applied_in_camera = true`.
  - Lần chạy Worker 1 (`REAL_AI + DJI SDK`): **`COMPLETED`** sau **`19,07 s`** (`0` bản ghi lỗi nhiệt trên 5 khung đầu).
  - Lần chạy lại / Replay job vào Redis: **`COMPLETED`** sau **`5,02 s`**, **`idempotent_no_duplicates = true`**.
  - Campaign tạm và tệp upload đã được dọn sạch sau kiểm thử.
  - *Chạy lại trên lô CÓ lỗi nhiệt thật (`commit 55be6bb`, `TN19/31M T1`: `_0315_`..`_0319_`, `57,67 MB`):* [step3_faulty_uav_replay_idempotency.json](metrics/step3_faulty_uav_replay_idempotency.json)
    - Upload HTTP: **`597,30 ms`** *(lượt chạy trước khi rebuild thêm `normalized_pct` là `540,01 ms`)*.
    - Worker lần 1 (`REAL_AI + DJI SDK`): **`COMPLETED`** sau **`12,08 s`** *(lượt trước rebuild là `12,13 s`)*, tạo **`37` log lỗi nhiệt**, tổng `observation_count = 43` (max `2`).
    - Phục vụ ảnh cắt qua NGINX (`/data/crops/...`): **`4/4` HTTP `200 image/jpeg`**.
    - Replay job qua Redis: **`COMPLETED`** sau **`12,09 s`**, giữ nguyên **`37` log lỗi** và tổng `observation_count = 43` (**`idempotent_log_count_equal: true`, `idempotent_obs_sum_equal: true`**).
    - *Đã rebuild `solargis_ai_worker` & xác nhận trực tiếp trên UI (`W5_DEMO_FAULTY_NORMALIZED_PCT_TN19`, `campaign_id = 5703d3e5-9523-4155-87c7-8dcb5763ec43`, giữ lại để demo):*
      - JSON `bbox_thermal_px` phát sinh đầy đủ **`"normalized_pct": true`** kèm `"raw_px"` sau kẹp biên (ví dụ `tn19_block2_string6_06179`: `x=21.1, y=20.5, w=57.93, h=58.54`).
      - Trên trình duyệt `http://localhost` (Inspector Drawer), **cả 2 ảnh `THERMAL IR` và `RGB VISUAL` tải `HTTP 200`**, khung đỏ hiển thị chuẩn tâm tấm pin giữa hai khe dọc liền kề.
      - Replay qua Redis vẫn bất biến: **`37` log lỗi**, **`observation_count_sum = 43`**.

---

## Bước 4 — Đánh giá lại Task `4.2` trên Ground Truth độc lập (`UAV ↔ Orthomosaic .pmtiles z=21`)

- **Script:** [verify_week5_step4_independent_gt_4_2.py](../../../modules/module2_uav_thermal_ai/mapping/verify_week5_step4_independent_gt_4_2.py)
- **Minh chứng:** [step4_independent_gt_4_2.json](metrics/step4_independent_gt_4_2.json) | [step4_independent_gt_4_2.csv](metrics/step4_independent_gt_4_2.csv)
- **Nguyên tắc:** Tạo GT (`H_uav_to_ortho_utm`) **TRƯỚC** khi chạy `project_strip()`, **không** lọc theo đầu ra projector hay `IoU >= 0,55`.

| Kịch bản | Khung đăng ký độc lập | Số tấm đánh giá (`N`) | `Median` (cm) | `P95` (cm) | `RMSE_2D` (cm) | `Mean IoU` | `Unmatched >52,4 cm` | `PENDING_QC` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`TN19_42M`** | `1 / 6` | `579` | **`19,55`** | `57,06` | `28,53` | **`0,6133`** | **`7,60%`** | `0,00%` |
| **`BIM2_30M`** | `1 / 6` | `133` | `51,12` | `95,18` | `57,21` | `0,5551` | `47,37%` | `4,55%` |
| **`TN19_31M`** | `2 / 6` | `592` | `375,66` | `410,69` | `288,30` | `0,1521` | `75,51%` | `17,39%` |
| **`TN19_35M`** | `1 / 6` | `387` | `618,54` | `638,03` | `621,95` | `0,0000` | `100,00%` | `50,00%` |
| **`TNDL_34M`** | `2 / 6` | `159` | `585,38` | `636,35` | `532,71` | `0,0059` | `100,00%` | `20,00%` |
| **`TT12_39M`** | `0 / 6` | `0` | — | — | — | — | — | **`60,00%`** |

- **Phát hiện quan trọng & trung thực học thuật:**
  1. Phép đăng ký chéo tự động `UAV ↔ Orthomosaic` (khác mùa/chênh góc chụp) chỉ đăng ký được **`7 / 36` khung** lấy mẫu (`TT12`: `0/6`), và các khung `TN19_31M`, `TN19_35M`, `TNDL_34M` xuất hiện độ lệch nguyên **3,76–6,19 m** (tương ứng dịch đúng `1–3` hàng/lối đi hoặc sai số lever-arm giữa phép đăng ký NCC tự động khác mùa và đầu ra `strip_homography`).
  2. Riêng `TN19_42M` đạt **`Median = 19,55 cm`**, `Mean IoU = 0,6133`, `Unmatched = 7,6%`.
  3. **Kết luận cho báo cáo ĐATN:** Kết quả `Median = 10,30 cm` của Task `4.2` vẫn chỉ nên trình bày là **độ chính xác tái chiếu nội khung (`30% hold-out`)**; muốn khẳng định độ chính xác định danh tuyệt đối `0%` tự quy chiếu trên toàn bộ 4 nhà máy, cần gắn thêm **điểm GCP/tấm pin đánh dấu thủ công trực quan** (ví dụ `20–30` cặp `UAV ↔ Ortho` do con người xác nhận) thay vì chỉ tin cậy phép đăng ký NCC tự động — xem **Bước 5** bên dưới.

---

## Bước 5 — Đánh giá độc lập trên 36 cặp Ground Truth trực quan (`UAV _W.JPG ↔ Ortho Z21 / .gpkg V3`)

- **Dữ liệu & Minh chứng:**
  - Bộ tọa độ GT: [manual_gt_uav_ortho.csv](metrics/manual_gt_uav_ortho.csv) (`36` cặp điểm phủ đủ 4 nhà máy, **0% NCC, 0% `strip_homography`**)
  - Bảng đánh giá tách riêng từng nhà máy/độ cao: [manual_gt_eval_4_2_and_5_2.csv](metrics/manual_gt_eval_4_2_and_5_2.csv) | [manual_gt_eval_4_2_and_5_2.json](metrics/manual_gt_eval_4_2_and_5_2.json)
  - 3 contact sheet trực quan: [manual_gt_sheet_1.png](figures/manual_gt_sheet_1.png) (`MG01–MG12`) | [manual_gt_sheet_2.png](figures/manual_gt_sheet_2.png) (`MG13–MG24`) | [manual_gt_sheet_3.png](figures/manual_gt_sheet_3.png) (`MG25–MG36`)
  - 36 thẻ phóng to riêng từng điểm: thư mục `figures/manual_gt_cards/` (`MG01_TN19_31M.png` … `MG36_TT12_39M.png`).
  - *Trạng thái xác nhận:* Đã ký xác nhận trực tiếp trong `manual_gt_uav_ortho.csv` và đồng bộ sang `manual_gt_eval_4_2_and_5_2.json` (**`Khánh`: `19` điểm, `Thái`: `17` điểm** — tổng `36/36` điểm; lưu ý CSV hiện đang lưu ở bảng mã `cp1252`, nên lưu lại UTF-8 khi tiện).

| Kịch bản | Nhà máy | Số điểm (`N`) | `Median 2D` (cm) | `P95` (cm) | `RMSE 2D` (cm) | `Mean IoU` | Khớp đúng `module_id` | `AUTO_VERIFIED` đúng | Bị chặn `PENDING_QC` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`TN19_31M`** | `TN19` | `3` | **`16,63`** | `44,82` | `30,43` | `0,5760` | **`3/3 (100%)`** | `—` (`0` AUTO) | `3` |
| **`TN19_42M`** | `TN19` | `4` | `314,67` | `621,35` | `438,50` | `0,6922` | `2/4 (50%)` | `2/4 (50%)` | `0` |
| **`BIM2_30M`** | `BIM2` | `12` | **`10,84`** | `108,89` | `56,21` | **`0,7585`** | **`11/12 (91,67%)`** | **`10/11 (90,91%)`** | `1` |
| **`TNDL_34M`** | `TNDL` | `9` | `522,96` | `538,18` | `440,87` | `0,0372` | `0/9 (0%)` | `—` (`0` AUTO) | **`9/9`** |
| **`TT12_39M`** | `TT12` | `8` | `124,67` | `328,33` | `212,61` | `0,6957` | `4/8 (50%)` | **`4/5 (80%)`** | **`3/3` ca lệch lớn** |

- **Kết luận chính (tách bạch theo từng kịch bản, không gộp chung):**
  1. Cổng an toàn `PENDING_QC` (CLO2) chặn **100% các ca trượt hệ thống lớn**: `TNDL_34M_idx00` (`3/3`), `TNDL_34M_idx19` (`6/6`), và `TT12_39M_idx00` (`3/3`).
  2. Tại các vùng neo biên ổn định, sai số thật rất thấp: `BIM2_30M` đạt **`Median = 10,84 cm`**, khớp đúng `module_id` **`11/12 (91,67%)`**; `TN19_31M` đạt **`Median = 16,63 cm`**, khớp đúng **`3/3`**.
  3. Ghi nhận rõ 4 ca `AUTO_VERIFIED` bị lệch 1 hàng để đưa vào mục *Failure Cases* (Chương 5): `TN19_42M` phía Tây đường (`MG06`, `MG07`, `~620 cm`), `BIM2_30M_idx21` mép trên (`MG17`, `182,1 cm`), và `TT12_39M_idx14` sát seamline (`MG34`, `211,3 cm`).

---

## Bước 6 — Kiểm thử UI 5.3 trên trình duyệt thật & Đối chiếu `MIN_OBS_AUTO_VERIFY=1` vs `2`

- **Kiểm thử UI 5.3 trên `http://localhost` (1440×900, `commit 55be6bb`):** [step4_ui53_browser_verification.json](metrics/step4_ui53_browser_verification.json)
  - Tải trang: `TN19 · 36.739 tấm`, `DB 0.6ms`, `SSE Live`, **`0` lỗi console JS**.
  - Chuyển đợt bay `Hiện trạng mới nhất (MVT)` ↔ `M2 REAL_AI E2E (TN19 stride=1)`: HTTP `/fault_states` **`49 ms` / `40 ms`**, **lát đồng bộ WebGL = `1,20 ms` (`< 16 ms`)**, **tổng thời gian cập nhật UI chuyển đợt bay = `83 ms` / `102 ms`** *(hai chỉ số tách biệt)*, hiện nhãn `LỊCH SỬ · Ghost-Free`, **`0` Ghost State**.
  - Bộ lọc WASM: `CoA 3 (9 tấm)` **`2,0 ms`**, `CoA 2 (106 tấm)` **`0,0 ms`**, `Tất cả CoA 1-3` **`0,0 ms`**.
  - Inspector Drawer & các nút QC (`Xác nhận`, `Gán lại ID`, `Bác bỏ`) hiển thị đầy đủ; *phát hiện thực tế:* các campaign cũ có sẵn trong DB (`4a01fc62-...`, `19ebc8f8-...`) trả `HTTP 404` cho `/data/crops/...` do tệp ảnh cắt cũ không còn trên đĩa (trong khi luồng Bước 3 mới sinh trả `4/4 HTTP 200`).
- **Tác động `MIN_OBS_AUTO_VERIFY=1` vs `2` trên các dải `stride=1` thật trong PostGIS** *(quy ước thống nhất: mặc định vận hành **`=1`**, chế độ siết chặt tùy chọn qua biến môi trường **`=2`**)*: [step5_min_obs_auto_verify_comparison.json](metrics/step5_min_obs_auto_verify_comparison.json)

| Chiến dịch | Tổng log | `avg_obs` | `MIN_OBS=1` (`AUTO / PENDING`) | `MIN_OBS=2` (`AUTO / PENDING`) | Chuyển `PENDING_QC` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`TN19 stride=1`** | `118` | `1,97` | `94 / 24` (`79,7%` AUTO) | `61 / 57` (`51,7%` AUTO) | **`33`** |
| **`BIM2 stride=1`** | `12` | `2,42` | `6 / 6` (`50,0%` AUTO) | `3 / 9` (`25,0%` AUTO) | **`3`** |
| **`TNDL stride=1`** | `5` | `2,00` | `4 / 1` (`80,0%` AUTO) | `4 / 1` (`80,0%` AUTO) | **`0`** |

- **Kiểm thử ghi thật `sync_gpkg_to_postgis(..., dry_run=False)` trên DB tạm cô lập (`solargis_test_sync`, không chạm `solargis_db`):** [step5_postgis_sync_real_write_test.json](metrics/step5_postgis_sync_real_write_test.json)
  - Lần 1 (`INSERT` mới `tn19_onnx_completed.gpkg`): `inserted_new = 36.702`, `updated_existing = 0`, `db_total_after = 36.702`, `db_recovered_after = 158`, `elapsed = 75,55 s`.
  - Lần 2 (`Incremental Upsert` idempotent): **`inserted_new = 0`**, `updated_existing = 36.702`, `db_total_after = 36.702`, `db_recovered_after = 158`, **`elapsed = 8,14 s`** (**`idempotent_check_passed: true`**).
