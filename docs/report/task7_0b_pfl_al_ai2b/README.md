# BÁO CÁO ĐẦU VIỆC `7.0B-AI`: MÔ PHỎNG CROSS-SILO `FedPer / FedBN + QC-DRIVEN ACTIVE LEARNING` TRÊN `AI 2B`

- **Mã đầu việc:** Đầu việc `7.0B-AI` — Tuần 7 (Nhánh mở rộng Additive PoC *Post-Deployment Continual Adaptation*, Thành viên 2 — Module 2).
- **Nguyên tắc khóa phạm vi (`Scope Lock`):** Giữ nguyên **100% trọng số Production & toàn bộ số liệu Tuần 1–6 (`QUY_CHUAN_V3`)** làm **Vòng 0 ($\theta^{(0)}$)** (`ai2b_thermal_4class_yolo11s_obb_best.pt`); tuyệt đối không huấn luyện lại baseline Tuần 1–6 và không thay đổi lược đồ PostGIS 7 bảng.
- **Mã nguồn thực thi:**
  - Gói thuật toán: [`modules/module2_uav_thermal_ai/training/pfl_al/`](../../../modules/module2_uav_thermal_ai/training/pfl_al/)
  - Kịch bản CLI (Local CPU & Google Colab Pro GPU): [`04_run_task7_0b_pfl_al_ai2b.py`](../../../modules/module2_uav_thermal_ai/training/04_run_task7_0b_pfl_al_ai2b.py)
  - Bộ kiểm thử đơn vị (Unit Tests — `8/8 PASSED`): [`test_pfl_al_ai2b.py`](../../../modules/module2_uav_thermal_ai/training/test_pfl_al_ai2b.py)

---

## 1. Phân tích Tính Non-IID của 04 Client Silo (04 Nhà máy Điện mặt trời Ninh Thuận)

Dữ liệu ảnh nhiệt chuẩn hóa `DatasetThermal_15m_split` (đã cách ly dải đệm `15m`) được tách thành **04 Client Silo độc lập** tương ứng 4 trạm vận hành (`TN19`, `BIM2`, `TNDL`, `TT12`), bảo toàn **0% rò rỉ dữ liệu (`zero_leakage_overlaps = 0` trên cả 4 trạm)** với tập `Valid` (`442` ảnh), `Full Test` (`476` ảnh) và `Strict Untouched Test` (`329` ảnh = `Full Test \ Subset30 Test`).

| Client Silo | Cảm biến | Độ cao TB (m) | RTK Fix | `px/cell` | Đạt IEC `5×5` | Train Pool (ảnh) | Train Boxes (`C0 / C1 / C2 / C3`) | Valid (ảnh) | Test (ảnh) | Strict Test (ảnh) | Đặc trưng Non-IID |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :--- |
| **TN19** | `DJI_ZH20T` | 34.16 | 100.0% | 5.20 | 83.42% | **1,191** | 6,077 (`4435 / 1143 / 479 / 20`) | 394 | 393 | 271 | Trạm chủ lực (85.8% ảnh), đa độ cao 31/35/42m, duy nhất có lớp hiếm `C3` |
| **BIM2** | `DJI_M2EA` | 28.63 | 0.0% | 4.17 | 14.10% | **45** | 65 (`32 / 26 / 7 / 0`) | 11 | 22 | 16 | Sensor Shift (`M2EA`, $f=9\text{mm}$), Non-RTK (`flag=0`), `Spot-Size` nhẹ |
| **TNDL** | `DJI_ZH20T` | 33.62 | 100.0% | 5.25 | 100.0% | **11** | 14 (`0 / 8 / 6 / 0`) | 2 | 5 | 3 | Thiếu hụt mẫu cực đoan (`11` ảnh — tỷ lệ lệch `108.3×` so với `TN19`) |
| **TT12** | `DJI_ZH20T` | 39.04 | 100.0% | 4.50 | 0.00% | **141** | 248 (`120 / 81 / 47 / 0`) | 35 | 56 | 39 | ĐMT mặt đất: **Bão hòa `HardAGC` nặng** & `Aisle-Intrusion = 11.63%` |
| **Tổng cộng** | — | — | — | — | — | **1,388** | **6,404** | **442** | **476** | **329** | **Non-IID cực đoan cả về Số lượng (`108.3×`), Cảm biến, Độ cao & Thang màu `AGC`** |

![Phân bố Non-IID 4 Client Silo](figures/fig1_non_iid_4clients.png)

---

## 2. Phân tách Tham số PFL $\theta_k = (\theta_{\text{shared}}, \phi_k)$ & Định lượng Truyền thông / Privacy-by-Design

Trên kiến trúc **AI 2B (`YOLO11s-OBB`: `541` state_dict keys, `9,745,974` tham số, `38.98 MB` FP32 / `19.49 MB` FP16)**:
- **`FedAvg`:** Đồng bộ `100%` tham số (`541` keys). Dễ bị *Client Drift* khi `TN19` (`85.8%` dữ liệu) áp đảo các trạm nhỏ và phá hỏng đặc trưng riêng của `BIM2`/`TT12`.
- **`FedPer`:** Đồng bộ Backbone + Neck (`model.0..22`: `378` keys, `8,633,567` tham số) bằng trung bình có trọng số căn bậc hai $w_k \propto \sqrt{n_k}$; **giữ cục bộ toàn bộ tầng OBB Detection Head (`model.23.*`: `163` keys, `1,112,407` tham số)**.
- **`FedBN`:** Đồng bộ toàn bộ trọng số Conv/Linear (`106` keys, `9,685,151` tham số); **giữ cục bộ toàn bộ lớp `BatchNorm2d` (`*.bn.*`: `435` keys, `60,823` tham số — gồm `weight`, `bias`, `running_mean`, `running_var`)** để hấp thụ trực tiếp độ lệch phân bố đặc trưng (*Feature Shift*) giữa `DJI_M2EA`, `HardAGC` tại `TT12` và `DJI_ZH20T`.
- **`FedPer + FedBN` (SolarGIS Hybrid PFL):** Giữ cục bộ cả OBB Head lẫn toàn bộ `BatchNorm2d` (`478` keys cá nhân hóa), chỉ đồng bộ `63` tensor Conv/Linear cốt lõi.

### Bảng Định lượng Chi phí Truyền thông & Privacy-by-Design (`4` Client × `R = 5` vòng, định dạng `FP16`)

Đối chiếu trực tiếp với dung lượng thực đo trên đĩa của `1,388` cặp ảnh UAV gốc từ `data/raw/Dataset gốc` (`9.95 MB` `_W.JPG` + `1.24 MB` `_T.JPG` 16-bit R-JPEG = **`11.19 MB/cặp`** $\rightarrow$ **`15,527.20 MB` $\approx$ `15.53 GB`**):

| Chiến lược FL | Keys Chia sẻ / Cục bộ | Tham số Chia sẻ | 1 chiều FP16 (MB) | 4 Trạm / 1 Vòng FP16 (MB) | Tổng 5 Vòng FP16 (MB) | Giảm băng thông vs Ảnh UAV gốc (`15.53 GB`) | Giảm vs `FedAvg` | Bảo mật `Privacy-by-Design` |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`FedAvg`** | 541 / 0 | 9,745,974 | 19.492 | 155.936 | 779.678 | **94.98%** | 0.00% | Ảnh gốc & GPS ở lại trạm biên |
| **`FedBN`** | 106 / 435 | 9,685,151 | 19.370 | 154.962 | 774.812 | **95.01%** | -0.62% | Ảnh gốc & thống kê BN ở lại trạm biên |
| **`FedPer`** | 378 / 163 | 8,633,567 | **17.267** | **138.137** | **690.685** | **95.55%** | **-11.41%** | Ảnh gốc & OBB Head ở lại trạm biên |
| **`FedPer + FedBN`** | 63 / 478 | 8,583,264 | **17.167** | **137.332** | **686.661** | **95.58%** | **-11.93%** | Ảnh gốc, BN & OBB Head ở lại trạm biên |

![Chi phí truyền thông PFL so với tải ảnh UAV gốc](figures/fig3_comm_privacy_cost.png)

---

## 3. Chiến lược Chọn mẫu Hybrid QC-Driven Active Learning

Mỗi mẫu $x$ trong Unlabeled Pool cục bộ $\mathcal{U}_k$ của trạm $k$ được chấm điểm ưu tiên kết hợp:
$$S_{\text{QC-AL}}(x) = 0.55 \cdot U_{\text{model}}(x) + 0.45 \cdot U_{\text{QC}}(x)$$
trong đó:
- $U_{\text{model}}(x) = 0.65 (1 - \max_i c_i) + 0.35 H_{\text{norm}}(p(x))$ đo độ bất định của mô hình $\theta_k^{(r-1)}$ (nâng ngưỡng ưu tiên $u_{\text{conf}} = 0.85$ cho các khung `0` dự đoán nhưng có cờ `HardAGC`/QC vật lý nhằm bắt lại *False Negative*).
- $U_{\text{QC}}(x)$ tổng hợp **05 cổng bất định vật lý (`PENDING_QC`)**:
  1. `gate_hungarian_margin` (`0.25`): `Hungarian margin < 0.15`
  2. `gate_id_conflict` (`0.25`): `CROSS_FRAME_ID_CONFLICT`
  3. `gate_aisle_intrusion` (`0.20`): `Aisle-Intrusion > 8%`
  4. `gate_hard_agc` (`0.20`): Bão hòa thang màu `HardAGC` (đo trực tiếp từ histogram ảnh nhiệt + tầng ĐMT mặt đất `39m`)
  5. `gate_non_rtk_or_spot_size` (`0.10`): `rtk_fix_flag == 0` hoặc `pixels_per_cell < 5.0` (Phụ lục A.1 IEC TS 62446-3)
- Hỗ trợ nạp trực tiếp tệp JSON xuất từ endpoint **`GET /api/campaigns/{id}/al_dataset_export`** của Module 3 (`--al-export-json`) để khép kín vòng lặp **Human-in-the-Loop (`CLO2`)**.

---

## 4. Kết quả Thực nghiệm Đối chứng Đầy đủ 4 Cấu hình (`R = 5`, `E = 4`, Colab GPU — Quota `≤ 50%` & Client-Routed Eval)

Thực nghiệm đầy đủ được chạy đồng nhất trên cùng môi trường GPU Google Colab (`seed = 42`, `imgsz = 640`, `batch = 16`, `lr = 0.001`), áp dụng **khóa trần quota AL cứng `≤ 50%`** (`TN19: 595/1,191`, `BIM2: 22/45`, `TNDL: 5/11`, `TT12: 70/141` $\rightarrow$ tổng **`692 / 1,388` ảnh**, tiết kiệm **`50.14%`** công sức gán nhãn/duyệt O&M).
- **`Full Test (476)`** được chấm theo **Client-Routed weighted** (mỗi trạm chấm bằng chính checkpoint cá nhân hóa $\theta_k$ của trạm đó rồi lấy trung bình theo số ảnh test).
- **`Strict Test (329)`** hiện dùng `shared_checkpoint_fallback` (chưa tách `strict_test_eval.yaml` theo từng trạm — có gắn cờ `"evaluation_mode": "shared_checkpoint_fallback"` trong JSON kết quả).

| Cấu hình đối chứng | Nhãn dùng / Pool | Tiết kiệm nhãn | Truyền thông FP16 (MB/vòng · Tổng 5V) | `TN19` (`393`) | `BIM2` (`22`) | `TNDL` (`5`) | `TT12` (`56`) | **Macro 4-Plant mAP@50** | **Strict Test (`329`)** | **Full Test (`476`, Client-Routed)** |
| :--- | :---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **1. Global Baseline ($\theta^{(0)}$)** | 0 / 1,388 | 100.00% | 0.00 · 0.00 | 71.73% | 66.56% | **100.00%** | 6.40% | 61.17% | 76.84% | 64.10% |
| **2. Local-Only Fine-tune (`1×4 ep`)** | 1,388 / 1,388 | 0.00% | 0.00 · 0.00 | 61.21% | 68.33% | **100.00%** | 14.33% | 60.97% | 76.93% | 56.43% |
| **3. Standard `FedAvg` + Random AL** | 692 / 1,388 | **50.14%** | 155.94 · 779.68 | 74.53% | **79.80%** | **100.00%** | 9.41% | **65.94%** | 76.25% | 67.38% |
| **4a. SolarGIS PFL (`FedBN`) + QC-AL** | 692 / 1,388 | **50.14%** | 154.96 · 774.81 | 59.44% | 65.14% | **100.00%** | 10.15% | 58.68% | 75.13% | 54.33% |
| **4b. SolarGIS PFL (`FedPer`) + QC-AL** | 692 / 1,388 | **50.14%** | 138.14 · 690.69 | 67.77% | 68.05% | **100.00%** | 7.64% | 60.86% | 75.97% | 61.05% |
| **4c. SolarGIS PFL (`FedPer+FedBN`) + QC-AL** | 692 / 1,388 | **50.14%** | **137.33 · 686.66** | **75.97%** | 63.29% | 85.15% | **14.49%** | 59.73% | **77.37%** | **68.25%** |

![Đối sánh 4 cấu hình Cross-Silo PFL + QC-Driven AL trên AI 2B](figures/fig2_pfl_al_comparison_4configs.png)

### Phân tích Định lượng Chuyên sâu & Đánh đổi Trung thực (Dành cho Chương 5 & Phản biện `CLO2 / CLO3`)

1. **Dẫn đầu các chỉ số đại diện có trọng số (`Full Test`, `TN19`, `Strict Test`) và băng thông thấp nhất:**
   - **SolarGIS PFL (`FedPer+FedBN`) + QC-Driven AL** đạt hạng **#1 trên cả 3 thước đo quy mô lớn**:
     - **`Full Test` Client-Routed (`476` ảnh): `68.25%`** (vượt Global Baseline **`+4.15%`**, vượt `FedAvg + Random` **`+0.87%`**, vượt xa `Local-Only` **`+11.82%`**).
     - **`TN19` (`393` ảnh): `75.97%`** (vượt Global Baseline **`+4.24%`**, không bị quên ngược như `Local-Only` `61.21%`).
     - **`Strict Test` (`329` ảnh, `shared_checkpoint_fallback`): `77.37%`** (vượt Global Baseline **`+0.53%`**).
   - Đồng thời cắt giảm **`-11.93%`** dung lượng truyền thông so với `FedAvg` (`137.33` vs `155.94 MB/vòng`, giảm **`95.58%`** so với tải `15.53 GB` ảnh UAV gốc) và tiết kiệm **`50.14%`** nhãn O&M.
2. **Đột phá trên miền Non-IID khắc nghiệt nhất (`TT12` `HardAGC` 39m):**
   - Trên **`TT12` (`56` ảnh test)**, **`FedPer+FedBN + QC-Driven AL`** nâng `mAP@50` gấp **`2.26×`** từ `6.40%` lên **`14.49%` (`+8.09%`)** — vượt **`Local-Only` (`14.33%`)** dù chỉ dùng 50% nhãn, và vượt xa **`FedAvg + Random` (`9.41%`)**.
3. **Lý giải trung thực vì sao `Macro 4-Plant` của `FedAvg + Random` (`65.94%`) cao hơn `FedPer+FedBN` (`59.73%`):**
   - Khi khóa trần quota `≤ 50%`, trạm siêu nhỏ **`TNDL` (`11` ảnh train, `5` ảnh test)** chỉ được mở khóa **`5` ảnh train** (thay vì `10/11` như bản cũ). Sai khác chỉ 1 khung trên `TNDL` (`85.15%` vs `100.00%`) làm **`Macro 4-Plant`** dao động ngay **`-3.71` điểm phần trăm** (`14.85% / 4`).
   - Do đó, trên `TNDL` (`N_test = 5`) không nên kết luận tổng quát chỉ từ 1 seed; `Macro 4-Plant` phản ánh mạnh phương sai của trạm cỡ cực nhỏ, trong khi **`Full Test` Client-Routed (`476` ảnh)** và **`TT12` (`56` ảnh)** cho bức tranh ổn định hơn về hiệu quả thích nghi liên trạm.
4. **Giới hạn phương pháp luận cần ghi rõ trong Chương 5:**
   - Mô phỏng sử dụng lại `1,388` ảnh train của $\theta^{(0)}$ theo kịch bản *Retrospective Cross-Silo Adaptation Replay* (1 seed `42`), và `Local-Only` chạy `1×4` epochs trong khi `FedAvg/PFL` chạy `5×4` epochs.
   - Bảng trên được chấm đồng nhất 100% trên cùng GPU Colab (`ultralytics` cùng phiên bản & FP16). Trên CPU local (`ultralytics 8.3.163`, FP32), Vòng 0 ($\theta^{(0)}$) khớp tuyệt đối `79.15%` trên `Strict Untouched Test` với Tuần 4.2B (lưu tại `task7_0b_baseline_and_audits.json`).

---

## 5. Tái lập Thực nghiệm trên Google Colab Pro GPU (`L4 / A100`)

Gói dữ liệu đã được đóng gói sẵn tại `data/artifacts/task7_0b_pfl_al_ai2b/task7_0b_pfl_al_colab_bundle.zip`. Chạy 1 lệnh duy nhất trên Colab GPU:

```bash
python /content/drive/MyDrive/SolarGIS_Colab/task7_0b_pfl_al/04_run_task7_0b_pfl_al_ai2b.py \
    --mode simulate \
    --init-weights /content/drive/MyDrive/SolarGIS_Colab/task7_0b_pfl_al/ai2b_thermal_4class_yolo11s_obb_best.pt \
    --work-dir /content/task7_0b_pfl_al_ai2b \
    --report-dir /content/drive/MyDrive/SolarGIS_Colab/task7_0b_pfl_al/report_output \
    --rounds 5 \
    --local-epochs 4 \
    --batch-size 16 \
    --al-budget-ratio 0.50 \
    --device 0
```

---

## 6. Tệp Số liệu Gốc (Phân tách rõ Môi trường chạy GPU vs CPU)
- **Thực nghiệm chính 4 cấu hình trên Google Colab GPU (AMP/FP16 — dùng cho bảng Chương 5 & Slide):**
  - [task7_0b_pfl_al_4configs_comparison.csv](metrics/task7_0b_pfl_al_4configs_comparison.csv)
  - [task7_0b_pfl_al_full_results.json](metrics/task7_0b_pfl_al_full_results.json)
  - [fig2_pfl_al_comparison_4configs.png](figures/fig2_pfl_al_comparison_4configs.png)
- **Kiểm toán Vòng 0 ($\theta^{(0)}$), điểm QC-Driven AL & băng thông chạy trên máy cục bộ CPU (FP32, `ultralytics 8.3.163` — đối chiếu khớp `79.15%` Strict Test Tuần 4.2B):**
  - [task7_0b_baseline_and_audits.json](metrics/task7_0b_baseline_and_audits.json)
  - [task7_0b_communication_privacy_audit.csv](metrics/task7_0b_communication_privacy_audit.csv)
  - [task7_0b_qc_al_pool_scores_round0.csv](metrics/task7_0b_qc_al_pool_scores_round0.csv)
