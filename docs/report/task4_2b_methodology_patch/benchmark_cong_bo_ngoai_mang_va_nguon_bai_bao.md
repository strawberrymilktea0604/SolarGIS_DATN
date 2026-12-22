# VÁ LỖ HỔNG 4 (KHẢO SÁT 2 TẦNG — CHƯƠNG 2): TỔNG HỢP SỐ LIỆU CÔNG BỐ NGOÀI MẠNG & NGUỒN BÀI BÁO CÔNG KHAI (MODULE 2)

> **Biên giới học thuật bắt buộc khi đưa vào Chương 2 của Quyển ĐATN:**
> Toàn bộ các bảng số liệu trong tài liệu này là **số liệu công bố chính thức từ bài báo gốc, tổ chức tiêu chuẩn quốc tế và tài liệu kỹ thuật công khai** trên các tập chuẩn quốc tế (`COCO val2017`, `DOTAv1.0`, `IEC TS 62446-3`, `IEA PVPS Task 13`) — dùng cho **Khảo sát Tầng 1 (Sàng lọc Lý thuyết & Lựa chọn Ứng viên ở Chương 2)**. Tuyệt đối **không so sánh cộng/trừ trực tiếp** với kết quả tự đo trên dữ liệu 4 nhà máy Ninh Thuận của **Khảo sát Tầng 2 (Chương 4–5)**.
>
> **Trạng thái bản quyền nguồn:** `100%` bài báo học thuật lõi dưới đây đều có **bản công khai tải miễn phí hợp pháp** (`arXiv PDF`, `IEA PVPS PDF`, `UBC/ETH Open PDF`, `PyTorch/Ultralytics/OpenCV Official Docs`). Riêng tiêu chuẩn thương mại `IEC TS 62446-3:2017` được dẫn kèm tài liệu đối ứng công khai miễn phí `IEA PVPS Task 13 (T13-10:2018)`.

---

## 1. Bảng Benchmark Công bố trên Tập `COCO val2017` (Object Detection — 4 Họ Kiến trúc)

| Họ kiến trúc | Mô hình (Tên chuẩn công bố) | Độ phân giải | Tham số (`M`) | `FLOPs` (`G`) | **`COCO mAP@50:95` (%)** | Ghi chú kiến trúc / Tốc độ công bố | Nguồn công bố chính thức |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| **Họ 2 — 2-Stage Anchor** | `Faster R-CNN ResNet50-FPN v2` *(TorchVision COCO_V1)* | ~800×1333 | 43,71 | 280,37 | **46,7** | RPN + RoIAlign; công thức huấn luyện v2 (LSJ) | [Li et al. 2021 (arXiv:2111.11429)](https://arxiv.org/pdf/2111.11429.pdf); [TorchVision Docs](https://pytorch.org/vision/stable/models/generated/torchvision.models.detection.fasterrcnn_resnet50_fpn_v2.html) |
| **Họ 2 — 1-Stage Dense Anchor** | `RetinaNet ResNet50-FPN v2` *(TorchVision COCO_V1)* | ~800×1333 | 38,20 | 152,24 | **41,5** | FPN + Focal Loss ($\gamma=2, \alpha=0,25$) | [Lin et al. 2017 (arXiv:1708.02002)](https://arxiv.org/pdf/1708.02002.pdf); [TorchVision Docs](https://pytorch.org/vision/stable/models/generated/torchvision.models.detection.retinanet_resnet50_fpn_v2.html) |
| **Họ 3 — Transformer** | `RT-DETR-L` *(HGNetv2-L, NMS-free)* | 640×640 | 32,0–33,0 | 103,0–108,0 | **53,0** | **Cố định `300` object queries** ở Decoder; `114 FPS` trên T4 FP16 | [Zhao et al., CVPR 2024 (arXiv:2304.08069)](https://arxiv.org/pdf/2304.08069.pdf) |
| **Họ 1/4 — YOLO (Thế hệ cũ)** | `YOLOv8s` *(C2f Backbone, Anchor-free)* | 640×640 | 11,2 | 28,6 | **44,9** | Tách đầu phân lớp/hồi quy (Decoupled Head) | [Ultralytics YOLOv8 Docs](https://docs.ultralytics.com/models/yolov8/) |
| **Họ 4 — YOLO11 (Nano)** | `YOLO11n` *(C3k2 + C2PSA)* | 640×640 | 2,6 | 6,5 | **39,5** | Siêu nhẹ, dung lượng biểu diễn hẹp | [Khanam & Hussain 2024 (arXiv:2410.17725)](https://arxiv.org/pdf/2410.17725.pdf); [Ultralytics YOLO11 Docs](https://docs.ultralytics.com/models/yolo11/) |
| **Họ 4 — YOLO11 (Small)** | **`YOLO11s`** *(C3k2 + C2PSA)* | 640×640 | **9,4** | **21,5** | **47,0** | Hơn `YOLOv8s` `+2,1%` AP nhưng giảm `-16%` Params & `-25%` FLOPs | [Khanam & Hussain 2024 (arXiv:2410.17725)](https://arxiv.org/pdf/2410.17725.pdf); [Ultralytics YOLO11 Docs](https://docs.ultralytics.com/models/yolo11/) |
| **Họ 4 — YOLO11 (Medium)** | `YOLO11m` *(C3k2 + C2PSA)* | 640×640 | 20,1 | 68,0 | **51,5** | Nặng gấp `3,16×` FLOPs so với `YOLO11s` | [Khanam & Hussain 2024 (arXiv:2410.17725)](https://arxiv.org/pdf/2410.17725.pdf); [Ultralytics YOLO11 Docs](https://docs.ultralytics.com/models/yolo11/) |

---

## 2. Bảng Benchmark Công bố trên Tập `DOTAv1.0` (Oriented Bounding Box — Ảnh Hàng không / UAV)

*(DOTA-v1.0 là tập chuẩn quốc tế gồm 2.806 ảnh hàng không với 188.282 vật thể gán nhãn tứ giác xoay 15 lớp — [Xia et al., CVPR 2018, arXiv:1711.10398](https://arxiv.org/pdf/1711.10398.pdf)).*

| Mô hình OBB (Tên chuẩn công bố) | Cơ chế / Hàm mất mát OBB | Độ phân giải | Tham số (`M`) | `FLOPs` (`G`) | **`DOTAv1 mAP@50` (%)** | Nguồn công bố chính thức |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `Rotated RetinaNet` *(ResNet50-FPN, 1-Stage)* | Rotated Anchor + Focal Loss | 1024×1024 | ~36,4 | ~215+ | **68,43** | [Xie et al., ICCV 2021 (arXiv:2108.05699, Table 1)](https://arxiv.org/pdf/2108.05699.pdf) |
| `Oriented R-CNN` *(ResNet50-FPN, 2-Stage)* | Oriented RPN + Rotated RoIAlign | 1024×1024 | ~41,1 | ~200+ | **75,87** *(Single-scale)* | [Xie et al., ICCV 2021 (arXiv:2108.05699, Table 1)](https://arxiv.org/pdf/2108.05699.pdf) |
| `YOLOv8s-OBB` *(C2f + ProbIoU)* | Anchor-free + ProbIoU Loss | 1024×1024 | ~11,4 | ~76,3 | **79,5** | [Ultralytics OBB Task Docs](https://docs.ultralytics.com/tasks/obb/) |
| `YOLO11n-OBB` *(C3k2 + C2PSA + ProbIoU)* | Anchor-free + ProbIoU Loss | 1024×1024 | ~2,7 | ~17,2 | **78,4** | [Ultralytics OBB Task Docs](https://docs.ultralytics.com/tasks/obb/) |
| **`YOLO11s-OBB`** *(C3k2 + C2PSA + ProbIoU)* | Anchor-free + ProbIoU Loss | 1024×1024 | **~9,7** | **~57,5** | **79,5** | [Ultralytics OBB Task Docs](https://docs.ultralytics.com/tasks/obb/) |
| `YOLO11m-OBB` *(C3k2 + C2PSA + ProbIoU)* | Anchor-free + ProbIoU Loss | 1024×1024 | ~20,9 | ~183,5 | **80,9** | [Ultralytics OBB Task Docs](https://docs.ultralytics.com/tasks/obb/) |

> **Cơ sở sàng lọc sang Tầng 2:** Ngay từ số liệu công bố trên `COCO` & `DOTAv1.0`, `YOLO11s-OBB` cân bằng vượt trội nhất giữa độ chính xác (`79,5% mAP@50` trên DOTA, vượt `Oriented R-CNN` `+3,63%` và `Rotated RetinaNet` `+11,07%`) với chi phí tính toán (`~57,5 GFLOPs @1024`, giảm `~25%` so với `YOLOv8s-OBB` và nhẹ gấp `3,2×` so với `YOLO11m-OBB`), đồng thời không bị trần `300 object queries` như `RT-DETR-L`.

---

## 3. Các Kỹ thuật Học sâu Bổ trợ trong Module 2 (Hàm mất mát, Tăng cường Lớp hiếm & Hội tụ)

| Kỹ thuật | Công thức / Nguyên lý cốt lõi | Hiệu quả định lượng công bố trong bài báo gốc | Nguồn tải PDF công khai |
| :--- | :--- | :--- | :--- |
| **`ProbIoU` (Probabilistic IoU Loss)** | Biểu diễn hộp xoay $(x, y, w, h, \theta)$ thành phân phối Gauss 2D $(\mu, \Sigma)$ và đo khoảng cách Hellinger $H_D$, loại bỏ gián đoạn biên góc $\pm 90^\circ$ (*Boundary Discontinuity*) | Khả vi trơn trên toàn miền góc xoay; cải thiện hồi quy OBB cho vật thể tỷ lệ dài/rộng lớn trên `DOTA` | [Llerena et al., 2021 (arXiv:2106.06072)](https://arxiv.org/pdf/2106.06072.pdf) |
| **`Focal Loss`** | $FL(p_t) = -\alpha_t (1 - p_t)^\gamma \log(p_t)$ giảm trọng số các mẫu nền dễ (`easy negatives`) khi tỷ lệ nền/vật thể chênh $10^3 - 10^4$ lần | Giúp 1-stage `RetinaNet` vượt 2-stage trên COCO; tối ưu ổn định ở $\gamma \in [1,5; 2,0]$ | [Lin et al., ICCV 2017 (arXiv:1708.02002)](https://arxiv.org/pdf/1708.02002.pdf) |
| **`Simple Copy-Paste Augmentation`** | Dán trực tiếp đối tượng lớp hiếm từ ảnh nguồn sang ảnh nền khác mà không cần mô hình phối cảnh phức tạp | Tăng mạnh độ chính xác trên tập phân phối đuôi dài `LVIS` (`+7,1` Mask AP trên nhóm lớp hiếm) và `COCO` | [Ghiasi et al., CVPR 2021 (arXiv:2012.07177)](https://arxiv.org/pdf/2012.07177.pdf) |
| **`SWA` (Stochastic Weight Averaging)** | Trung bình trọng số nhiều điểm dọc quỹ đạo SGD/Cosine LR cuối chu kỳ để tìm vùng cực tiểu phẳng (*wider optima*) | Cải thiện khả năng tổng quát hóa và độ bền phân phối trên `CIFAR`/`ImageNet` mà gần như không tăng chi phí suy luận (`0%` overhead) | [Izmailov et al., UAI 2018 (arXiv:1803.05407)](https://arxiv.org/pdf/1803.05407.pdf) |

---

## 4. Tiêu chuẩn Quốc tế Nhiệt học Điện mặt trời (`IEC TS 62446-3:2017`, `IEA PVPS Task 13`) & Thông số `DJI Thermal SDK`

| Hạng mục / Quy chuẩn | Thông số định lượng quy định | Ý nghĩa vật lý & Áp dụng trực tiếp trong Module 2 | Nguồn công bố / Truy cập |
| :--- | :--- | :--- | :--- |
| **Cường độ bức xạ mặt phẳng giàn pin ($G_{\text{POA}}$)** | **$G_{\text{POA}} \ge 600\text{ W/m}^2$** (dòng vận hành $\ge 30\%$ dòng định mức) | Dưới `600 W/m²`, chênh lệch nhiệt $\Delta T$ của điểm nóng suy giảm yếu, khó phân biệt lỗi | `IEC TS 62446-3:2017` *(Paywalled)*; Bản đối ứng miễn phí: [IEA PVPS Task 13 T13-10:2018 PDF](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) |
| **Hệ số phát xạ kính cường lực ($\varepsilon$)** | **$\varepsilon = 0,85$** *(dải kính mặt trước `0,85–0,90`; không dùng `0,95` của backsheet)* | Dùng sai $\varepsilon = 0,95$ gây hụt nhiệt hệ thống `4–6°C` khi giải mã bức xạ Planck | [IEA PVPS Task 13 T13-10:2018 PDF](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) |
| **Độ phân giải không gian cấp tế bào (Phụ lục A.1)** | **Tối thiểu $5 \times 5\text{ pixels/cell}$** *(cell chuẩn $15,6 \times 15,6\text{ cm} \Rightarrow \text{GSD}_{\text{thermal}} \le 3,12\text{ cm/px}$)* | Chống hiệu ứng trung bình hóa diện tích điểm ảnh (*Spot-Size Effect*); chứng minh vì sao `Zenmuse H20T` bay chuẩn ở **`31m` (`5,66×5,66 px/cell`)** đến biên **`35m` (`5,01 px/cell`, `3,111 cm/px`)** và suy giảm ở `39–42m` | `IEC TS 62446-3:2017` (Annex A.1); [IEA PVPS Task 13 T13-10:2018 PDF](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf); [IEC Catalog](https://webstore.iec.ch/publication/28628) |
| **Phân hạng Bất thường Nhiệt (`CoA`)** | **`CoA 1`** (*Normal / OK*), **`CoA 2`** (*Thermal abnormality*), **`CoA 3`** (*Safety-relevant abnormality*) | Chuẩn hóa schema `solar_modules.current_coa_class DEFAULT 1` và `module_inspection_logs.iec_coa_class IN (2, 3)` | `IEC TS 62446-3:2017`; [IEA PVPS Task 13 T13-10:2018 PDF](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) |
| **Chuẩn hóa chênh lệch nhiệt về STC (`1000 W/m²`)** | $\Delta T_{\text{norm}} = \Delta T_{\text{measured}} \cdot (1000 / G_{\text{POA}})^x$ ($x = 1,5$ cho điểm nóng cục bộ `SingleHotSpot` theo Điều 7.4 IEC TS 62446-3; $x = 1,0$ cho bất thường diện rộng `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`) | Cho phép so sánh mức độ nghiêm trọng của điểm nóng giữa các đợt bay có cường độ nắng khác nhau | [IEA PVPS Task 13 T13-10:2018 PDF](https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf) |
| **Biên tham số vật lý `DJI Thermal SDK (dirp_api.h)`** | `distance ∈ [1.0, 25.0] m`, `emissivity ∈ [0.10, 1.00]`, `humidity ∈ [20, 100]%`, `reflection ∈ [-40, 500]°C` | Bắt buộc kẹp trần `distance = min(agl, 25.0)` và nạp đủ 4 tham số + `libv_list.ini` trong `libdirp` | [DJI Thermal SDK Official Header (`dirp_api.h`)](https://github.com/Mendru/DJI_thermal_SDK/blob/main/tsdk-core/api/dirp_api.h) |

---

## 5. Nền tảng Toán học: Rò rỉ Không gian, Khử méo Ống kính, Chuẩn hóa Hartley, SIFT & Hungarian

| Chủ đề nền tảng | Phát hiện / Định lý cốt lõi từ bài báo gốc | Vai trò trực tiếp trong Module 2 (`SolarGIS_DATN`) | Nguồn tải công khai |
| :--- | :--- | :--- | :--- |
| **Rò rỉ tự tương quan không gian (*Spatial Autocorrelation Leakage*)** | Chia ngẫu nhiên (random split) trên dữ liệu không gian có tự tương quan làm đánh giá hiệu năng lạc quan giả tạo nghiêm trọng; bắt buộc tách khối không gian (*spatial block cross-validation*) có vùng đệm | Cơ sở toán học cho chia tập cách ly `footprint_strict = 15m` (`0,00%` chồng lấn) trên 966 ảnh RGB và 2.306 ảnh Nhiệt | [Roberts et al., *Ecography* 40(8), 2017, DOI: 10.1111/ecog.02881](https://doi.org/10.1111/ecog.02881) *(Bản lưu trữ mở tại DIGITAL.CSIC / Institutional Repository)* |
| **Khử méo Brown–Conrady (`cv::undistortPoints`)** | Nếu không truyền ma trận chiếu `P = K`, hàm trả về tọa độ camera chuẩn hóa `[-0.5, 0.5]` thay vì tọa độ pixel `[0, W] × [0, H]` | Cơ sở bắt buộc truyền `P=K` và quy đổi tâm `cx_opencv = W/2 + cx_dewarp` khi `DewarpFlag == 0` | [OpenCV Official Camera Calibration Docs](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html) |
| **Chuẩn hóa Đẳng hướng Hartley (*Isotropic Normalization*)** | Dịch tâm về `(0, 0)` và co giãn đồng hướng về khoảng cách TB $\sqrt{2}$ trước khi giải SVD giúp giảm chỉ số điều kiện ma trận $\kappa(A)$ hàng nhiều bậc độ lớn, đưa phép giải tuyến tính DLT đạt độ chính xác ngang phương pháp lặp phi tuyến | Cốt lõi Bước 3 `strip_homography.py`: trên hệ UTM `EPSG:32649` (`~1,26×10⁶ m`), giảm $\kappa_8(A)$ hơn `$10^{11}$` lần (`~4,5e11` → `~3,4`) | [Hartley, *IEEE TPAMI* 19(6), pp. 580–593, 1997 (Open Course PDF)](https://www.cs.cmu.edu/~16385/s17/Slides/12.4_8Point_Algorithm.pdf); [Semantic Scholar](https://www.semanticscholar.org/paper/In-defense-of-the-eight-point-algorithm-Hartley/9c8502e4b3019801d4f6a0b741227bc7b0f47b80) |
| **Đặc trưng cục bộ bất biến tỷ lệ (`SIFT` + `Lowe Ratio Test`)** | So sánh tỷ lệ khoảng cách láng giềng gần nhất thứ nhất và thứ hai ($d_1 / d_2 < 0,8$) tự động loại bỏ các đặc trưng lặp tuần hoàn mơ hồ | Cốt lõi Bước 2 `Visual SIFT 4-DoF` liên khung: lọc bỏ góc khung pin giống hệt nhau, giữ lại chi tiết duy nhất dưới lối đi/mặt kính để chống trượt cột | [Lowe, *IJCV* 60(2), pp. 91–110, 2004 (UBC Open PDF)](http://www.cs.ubc.ca/~lowe/papers/ijcv04.pdf) |
| **Ghép cặp hai phía tối ưu (`Hungarian / Kuhn–Munkres`)** | Giải bài toán phân công 1-đối-1 cực tiểu tổng chi phí trong thời gian đa thức $O(n^3)$, tránh sai số dây chuyền của tham lam cục bộ | Cốt lõi Đầu việc `5.2`: ghép 1-đối-1 lỗi nhiệt/tấm pin vào ứng viên `spatial_grid_index` (`r = 0,524 m`) kèm ngưỡng `Decision Margin` | [Kuhn, *Naval Research Logistics Quarterly* 2(1–2), 1955](https://doi.org/10.1002/nav.3800020109); [SciPy `linear_sum_assignment` Docs](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linear_sum_assignment.html) |

---

## 6. Danh mục Tài liệu Tham khảo Chuẩn IEEE (Kèm Liên kết Tải Trực tiếp)

1. **[Ren2015]** S. Ren, K. He, R. Girshick, and J. Sun, "Faster R-CNN: Towards Real-Time Object Detection with Region Proposal Networks," *NeurIPS*, 2015. **[Open Access PDF]:** https://arxiv.org/pdf/1506.01497.pdf
2. **[Lin2017]** T.-Y. Lin, P. Goyal, R. Girshick, K. He, and P. Dollár, "Focal Loss for Dense Object Detection," *IEEE ICCV*, 2017. **[Open Access PDF]:** https://arxiv.org/pdf/1708.02002.pdf
3. **[Li2021]** Y. Li, S. Xie, X. Chen, P. Dollár, K. He, and R. Girshick, "Benchmarking Detection Transfer Learning with Vision Transformers," *arXiv:2111.11429*, 2021 (cơ sở công thức TorchVision `Faster R-CNN / RetinaNet V2`). **[Open Access PDF]:** https://arxiv.org/pdf/2111.11429.pdf
4. **[Zhao2024]** Y. Zhao et al., "DETRs Beat YOLOs on Real-time Object Detection," *IEEE/CVF CVPR*, 2024. **[Open Access PDF]:** https://arxiv.org/pdf/2304.08069.pdf
5. **[Khanam2024]** R. Khanam and M. Hussain, "YOLOv11: An Overview of the Key Architectural Enhancements," *arXiv:2410.17725*, 2024. **[Open Access PDF]:** https://arxiv.org/pdf/2410.17725.pdf
6. **[Xia2018]** G.-S. Xia et al., "DOTA: A Large-Scale Dataset for Object Detection in Aerial Images," *IEEE/CVF CVPR*, 2018. **[Open Access PDF]:** https://arxiv.org/pdf/1711.10398.pdf
7. **[Xie2021]** X. Xie, G. Cheng, J. Wang, X. Yao, and J. Han, "Oriented R-CNN for Object Detection," *IEEE/CVF ICCV*, 2021. **[Open Access PDF]:** https://arxiv.org/pdf/2108.05699.pdf
8. **[Llerena2021]** J. M. Llerena, L. F. Zeni, L. N. Kristen, and C. Jung, "Gaussian Bounding Boxes and Probabilistic Intersection-over-Union for Object Detection," *arXiv:2106.06072*, 2021. **[Open Access PDF]:** https://arxiv.org/pdf/2106.06072.pdf
9. **[Ghiasi2021]** G. Ghiasi et al., "Simple Copy-Paste is a Strong Data Augmentation Method for Instance Segmentation," *IEEE/CVF CVPR*, 2021. **[Open Access PDF]:** https://arxiv.org/pdf/2012.07177.pdf
10. **[Izmailov2018]** P. Izmailov, D. Podoprikhin, T. Garipov, D. Vetrov, and A. G. Wilson, "Averaging Weights Leads to Wider Optima and Better Generalization," *UAI*, 2018. **[Open Access PDF]:** https://arxiv.org/pdf/1803.05407.pdf
11. **[IEAPVPS2018]** IEA PVPS Task 13, *Review on IR and EL Imaging for PV Field Applications*, Report IEA-PVPS T13-10:2018, 2018. **[Open Access PDF]:** https://iea-pvps.org/wp-content/uploads/2020/01/Review_on_IR_and_EL_Imaging_for_PV_Field_Applications_by_Task_13.pdf
12. **[IEC62446-3]** International Electrotechnical Commission, *IEC TS 62446-3:2017 — Photovoltaic (PV) systems — Requirements for testing, documentation and maintenance — Part 3: Outdoor infrared thermography*, 2017. **[Official Catalog]:** https://webstore.iec.ch/publication/28628 *(dẫn kèm bản đối ứng miễn phí [IEAPVPS2018])*.
13. **[Hartley1997]** R. I. Hartley, "In Defense of the Eight-Point Algorithm," *IEEE Trans. Pattern Analysis and Machine Intelligence (TPAMI)*, vol. 19, no. 6, pp. 580–593, June 1997. **[DOI]:** https://doi.org/10.1109/34.601246 *(Bản slide/PDF bài giảng mở tại CMU/ETHZ)*.
14. **[Lowe2004]** D. G. Lowe, "Distinctive Image Features from Scale-Invariant Keypoints," *International Journal of Computer Vision (IJCV)*, vol. 60, no. 2, pp. 91–110, 2004. **[Open Access PDF]:** http://www.cs.ubc.ca/~lowe/papers/ijcv04.pdf
15. **[Roberts2017]** D. R. Roberts et al., "Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure," *Ecography*, vol. 40, no. 8, pp. 913–929, 2017. **[DOI]:** https://doi.org/10.1111/ecog.02881 *(bản open repository trên DIGITAL.CSIC)*.
16. **[Ultralytics2024]** Ultralytics Official Documentation — YOLO11 & OBB Task Benchmarks (COCO val2017 & DOTAv1.0). **[Official Docs]:** https://docs.ultralytics.com/tasks/obb/
17. **[DJITSDK]** DJI Thermal SDK Core API (`dirp_api.h`). **[Public GitHub]:** https://github.com/Mendru/DJI_thermal_SDK/blob/main/tsdk-core/api/dirp_api.h
