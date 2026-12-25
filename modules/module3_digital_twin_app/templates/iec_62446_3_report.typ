// =============================================================================
// Mẫu Biên bản Kiểm định Nhiệt Điện mặt trời theo chuẩn Quốc tế IEC TS 62446-3:2017
// Được biên dịch bởi Rust Backend bên trong tokio::task::spawn_blocking
// =============================================================================

#let data = json(sys.inputs.at("data_file", default: "report_data.json"))
#let plant = data.plant
#let camp = data.campaign
#let summary = data.summary

// Chèn khoảng trắng độ rộng 0 sau các ký tự phân tách để Typst tự xuống dòng gọn trong ô, chống tràn cột
#let wrap_token(s) = {
  str(s)
    .replace("_", "_\u{200B}")
    .replace("(", "(\u{200B}")
    .replace(")", ")\u{200B}")
    .replace(",", ",\u{200B}")
    .replace(";", ";\u{200B}")
    .replace("|", "|\u{200B}")
    .replace("/", "/\u{200B}")
}

// Định dạng số thực cố định 2 chữ số thập phân (tránh +10 thay vì +10.00)
#let fmt2(v) = {
  let n = calc.round(float(v), digits: 2)
  let neg = n < 0
  let a = calc.abs(n)
  let whole = int(calc.floor(a))
  let frac = int(calc.round((a - whole) * 100))
  let w = if frac >= 100 { whole + 1 } else { whole }
  let f = if frac >= 100 { 0 } else { frac }
  let f_str = if f < 10 { "0" + str(f) } else { str(f) }
  (if neg { "-" } else { "" }) + str(w) + "." + f_str
}

#let fmt_signed2(v) = {
  let n = calc.round(float(v), digits: 2)
  (if n >= 0 { "+" } else { "" }) + fmt2(n)
}

#set page(
  paper: "a4",
  margin: (x: 1.15cm, y: 1.55cm),
  header: align(right)[
    #text(size: 8.5pt, fill: luma(100))[
      *SOLARGIS DIGITAL TWIN* — #plant.plant_code · Biên bản Kiểm định Nhiệt IEC TS 62446-3:2017
    ]
  ],
  footer: [
    #line(length: 100%, stroke: 0.5pt + luma(180))
    #v(2pt)
    #grid(
      columns: (1fr, 1fr),
      align(left)[#text(size: 8pt, fill: luma(90))[Hệ thống Bản sao số & AI Đa luồng (HUCE) · Chuẩn #data.generated_at]],
      align(right)[#text(size: 8pt, fill: luma(90))[Trang #context counter(page).display("1 / 1", both: true)]],
    )
  ],
)

#set text(font: ("DejaVu Sans", "Liberation Sans", "Libertinus Serif"), size: 9.5pt, lang: "vi")

#align(center)[
  #text(size: 14pt, weight: "bold")[BIÊN BẢN SÀNG LỌC PHÂN HẠNG KHUYẾT TẬT NHIỆT SƠ BỘ] \
  #v(2pt)
  #text(size: 9.5pt, fill: luma(70))[Sàng lọc phân hạng CoA sơ bộ tự động (Preliminary CoA Screening — IEC TS 62446-3:2017 & IEA PVPS Task 13) — Cần kỹ sư O&M xác nhận hiện trường]
]

#v(0.35cm)

#rect(width: 100%, inset: 9pt, radius: 4pt, stroke: 0.6pt + luma(170), fill: rgb("#f8fafc"))[
  *1. Thông tin Nhà máy, Đợt bay & 4 Tham số Môi trường DJI Thermal SDK (`dirp`):*
  #v(4pt)
  #grid(
    columns: (1fr, 1fr),
    row-gutter: 4pt,
    column-gutter: 12pt,
    [*Nhà máy:* #plant.plant_code — #plant.plant_name],
    [*Mã chiến dịch:* #text(font: ("DejaVu Sans Mono", "DejaVu Sans"), size: 8.5pt)[#camp.campaign_id]],
    [*Tên đợt bay:* #camp.campaign_name],
    [*Ngày bay / Trạng thái:* #camp.flight_date (#camp.status)],
    [*Camera & Độ cao:* #camp.uav_camera_model · #camp.planned_altitude_m m (GSD #camp.gsd_thermal_cm #if camp.gsd_is_cell_level == true [cm/px — Cell-Level >= 5x5 px/cell] else if camp.gsd_is_cell_level == false [cm/px — Screening-Level < 5x5 px/cell] else [— Chưa có dữ liệu GSD])],
    [*Bức xạ $G_"POA"$ / Gió:* #camp.irradiance_wm2 W/m² · #camp.wind_speed_ms m/s],
    [*Phát xạ kính ($epsilon.alt$) / Phản xạ:* #camp.emissivity · #camp.reflected_temp_c °C],
    [*Môi trường / Độ ẩm:* #camp.ambient_temp_c °C · #camp.relative_humidity_pct %],
  )
]

#if camp.low_irradiance_warning [
  #v(4pt)
  #rect(width: 100%, inset: 7pt, radius: 4pt, stroke: 0.8pt + rgb("#d97706"), fill: rgb("#fef3c7"))[
    #text(weight: "bold", fill: rgb("#92400e"))[CẢNH BÁO IEC TS 62446-3:] Cường độ bức xạ đo được (#camp.irradiance_wm2 W/m²) thấp hơn ngưỡng chuẩn >= 600 W/m². Sai số khi quy đổi chuẩn hóa $Delta T_"norm"$ về 1.000 W/m² cần được kỹ sư lưu ý khi nghiệm thu.
  ]
]

#v(0.35cm)
*2. Thống kê Phân hạng IEC TS 62446-3 & Chỉ số Kiểm duyệt QC (`CLO2`):*
#v(4pt)

#table(
  columns: (1fr, 1fr, 1fr, 1fr),
  inset: 6pt,
  align: center,
  stroke: 0.5pt + luma(180),
  fill: (_, row) => if row == 0 { rgb("#e2e8f0") } else { none },
  [*Tổng tấm pin kiểm kê*], [*Bình thường (CoA 1)*], [*Bất thường (CoA 2)*], [*Nguy hiểm (CoA 3)*],
  [#plant.total_modules],
  [#summary.coa1_estimated],
  [#text(fill: rgb("#b45309"), weight: "bold")[#summary.coa2_count] #if summary.coa2_log_count != summary.coa2_count [\ #text(size: 7.5pt, fill: luma(90))[(#summary.coa2_log_count bản ghi)]]],
  [#text(fill: rgb("#be123c"), weight: "bold")[#summary.coa3_count] #if summary.coa3_log_count != summary.coa3_count [\ #text(size: 7.5pt, fill: luma(90))[(#summary.coa3_log_count bản ghi)]]],
)
#text(size: 7.8pt, fill: luma(90))[
  _Lưu ý:_ Bảng trên thống kê theo *tấm pin duy nhất* (lấy mức CoA nghiêm trọng nhất/tấm nên CoA 1 + CoA 2 + CoA 3 = #plant.total_modules). Tổng bản ghi lỗi hợp lệ: *#summary.active_faults* bản ghi trên *#summary.active_faulty_modules_count* tấm.
]

#v(4pt)
#table(
  columns: (1fr, 1fr, 1fr, 1fr, 1fr),
  inset: 6pt,
  align: center,
  stroke: 0.5pt + luma(180),
  fill: (_, row) => if row == 0 { rgb("#f1f5f9") } else { none },
  [*Tổng phát hiện (kể cả Reject)*], [*Chờ duyệt (`PENDING_QC`)*], [*Tỷ lệ cần QC (`CLO2`)*], [*Đã xác nhận / Gán lại*], [*Bác bỏ / Precision thực địa*],
  [#summary.total_logs],
  [#text(fill: rgb("#7e22ce"), weight: "bold")[#summary.pending_qc_count]],
  [#summary.human_review_ratio_pct% (trên #plant.total_modules tấm · Mục tiêu < 1,5%)],
  [#summary.human_confirmed_count / #summary.human_corrected_count],
  [#summary.qc_rejected_count / #if summary.online_precision_pct != none [#summary.online_precision_pct%] else [N/A (chưa duyệt)]],
)

#v(0.35cm)
*3. Danh mục Tấm pin Khuyết tật Nhiệt Cần Bảo trì O&M (#data.faults.len() bản ghi):*
#v(4pt)

#if data.faults.len() == 0 [
  #rect(width: 100%, inset: 10pt, radius: 4pt, stroke: 0.7pt + rgb("#d97706"), fill: rgb("#fffbeb"))[
    #text(weight: "bold", fill: rgb("#92400e"))[Không phát hiện / Không đủ dữ liệu đánh giá (`0` bản ghi ghép được trong đợt bay này):]
    Hệ thống không ghi nhận bản ghi khuyết tật nhiệt (`CoA 2/3`) nào được ghép thành công lên lưới bản sao số trong chiến dịch này. Kết quả `0` bản ghi không đồng nghĩa khẳng định 100% nhà máy không có lỗi — kỹ sư cần kiểm tra chất lượng dải bay, độ cao AGL thực đo và nhật ký QC trước khi nghiệm thu.
  ]
] else [
  #table(
    columns: (22pt, 1.55fr, 0.92fr, 0.62fr, 0.72fr, 0.74fr, 0.78fr, 1.47fr),
    inset: (x: 3.5pt, y: 4pt),
    stroke: 0.45pt + luma(185),
    align: (center, left, left, center, right, right, center, left),
    fill: (_, row) => if row == 0 { rgb("#0f172a") } else if calc.odd(row) { rgb("#f8fafc") } else { none },
    table.header(
      text(fill: white, weight: "bold", size: 7.5pt)[STT],
      text(fill: white, weight: "bold", size: 7.5pt)[Module ID / Vị trí],
      text(fill: white, weight: "bold", size: 7.5pt)[Hình thái lỗi],
      text(fill: white, weight: "bold", size: 7.5pt)[CoA / O&M],
      text(fill: white, weight: "bold", size: 7.5pt)[Tmax / Tref (°C)],
      text(fill: white, weight: "bold", size: 7.5pt)[ΔT đo / 1k (°C)],
      text(fill: white, weight: "bold", size: 7.5pt)[IoU / Margin],
      text(fill: white, weight: "bold", size: 7.5pt)[Trạng thái QC],
    ),
    ..data.faults.enumerate().map(((idx, r)) => (
      text(size: 7.5pt)[#(idx + 1)],
      text(size: 7pt)[#text(font: ("DejaVu Sans Mono", "DejaVu Sans"), weight: "bold", size: 6.8pt)[#wrap_token(r.module_id)] \ #text(fill: luma(60))[#r.block_code · #r.string_code (R#r.row_id P#r.pin_index)]],
      text(size: 7.5pt)[#wrap_token(r.fault_class)],
      text(size: 7.5pt, weight: "bold", fill: if r.iec_coa_class == 3 { rgb("#be123c") } else { rgb("#b45309") })[CoA #r.iec_coa_class \ #r.om_priority],
      text(size: 7.5pt)[#fmt2(r.temp_max_c) \ #text(fill: luma(80))[#fmt2(r.temp_median_ref_c)]],
      text(size: 7.5pt)[#fmt_signed2(r.temp_delta_measured_c) \ #text(weight: "bold")[#fmt_signed2(r.temp_delta_norm_1000wm2_c)]],
      text(size: 7pt)[IoU #r.spatial_iou_label \ M #r.hungarian_margin_label],
      text(size: 6.8pt)[#text(weight: "bold")[#r.qc_status]#if r.reviewer_note != "" [\ #text(fill: luma(75), size: 6.5pt)[#wrap_token(r.reviewer_note)]]],
    )).flatten()
  )
]

#if data.evidence_crops.len() > 0 [
  #v(0.4cm)
  #block(sticky: true, below: 4pt)[*4. Minh chứng Cặp ảnh Song song Nadir (Thermal IR / RGB) Tiêu biểu:*]
  #grid(
    columns: (1fr, 1fr),
    column-gutter: 10pt,
    row-gutter: 8pt,
    ..data.evidence_crops.map((ev) => rect(width: 100%, inset: 6pt, stroke: 0.5pt + luma(180))[
      #text(size: 7.5pt, weight: "bold")[#ev.module_id — CoA #ev.iec_coa_class (#ev.fault_class, #fmt_signed2(ev.temp_delta_norm_1000wm2_c) °C)]
      #v(3pt)
      #grid(
        columns: (1fr, 1fr),
        column-gutter: 4pt,
        if ev.crop_thermal_rel != "" { align(center)[#image(ev.crop_thermal_rel, width: 100%, height: 4.8cm, fit: "contain")] } else { rect(width: 100%, height: 4.8cm, stroke: 0.4pt + luma(200))[#align(center + horizon)[#text(size: 7.5pt)[Không có ảnh nhiệt]]] },
        if ev.crop_rgb_rel != "" { align(center)[#image(ev.crop_rgb_rel, width: 100%, height: 4.8cm, fit: "contain")] } else { rect(width: 100%, height: 4.8cm, stroke: 0.4pt + luma(200))[#align(center + horizon)[#text(size: 7.5pt)[Không có ảnh RGB]]] },
      )
    ])
  )
]

#v(0.6cm)
#grid(
  columns: (1fr, 1fr),
  align(center)[
    *Đại diện Vận hành O&M Nhà máy* \
    #text(size: 8.5pt, fill: luma(100))[(Ký, ghi rõ họ tên)]
  ],
  align(center)[
    *Kỹ sư Hậu kiểm QC & Giám sát AI* \
    #text(size: 8.5pt, fill: luma(100))[(Xác nhận dữ liệu IEC TS 62446-3)]
  ],
)
