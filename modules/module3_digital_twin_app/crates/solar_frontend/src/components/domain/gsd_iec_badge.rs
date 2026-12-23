//! Kiểm định độ phân giải GSD (5x5 px/cell), góc nghiêng 30°, Bức xạ & Gió theo IEC TS 62446-3:2017

use leptos::{component, create_memo, view, IntoView, Signal, SignalGet};

const CELL_SIZE_CM: f64 = 15.6;
const MIN_PX_PER_CELL: f64 = 5.0;
const MIN_IRRADIANCE_WM2: f64 = 600.0;
const MAX_WIND_4BFT_MS: f64 = 7.9;
const OBLIQUE_ANGLE_DEG: f64 = 30.0;

#[derive(Clone, PartialEq)]
struct IecMetrics {
    gsd_cm: f64,
    px_per_cell: f64,
    px_per_cell_30deg: f64,
    gsd_ok: bool,
    gsd_30deg_ok: bool,
    irr: f64,
    irr_ok: bool,
    wind_ms: f64,
    wind_ok: bool,
    max_alt_m: u32,
    is_rgb_only: bool,
}

fn color_for_status(is_rgb_only: bool, ok: bool) -> &'static str {
    if is_rgb_only {
        "color: var(--accent);"
    } else if ok {
        "color: var(--coa-1);"
    } else {
        "color: var(--coa-3);"
    }
}

fn build_iec_banner(m: &IecMetrics) -> (&'static str, String) {
    if m.is_rgb_only {
        return (
            "alert-banner info",
            "DJI_P1 là cảm biến RGB full-frame chuyên dụng lập bản đồ trực giao Orthomosaic (Module 1), không tích hợp cảm biến nhiệt IEC TS 62446-3.".to_string(),
        );
    }
    if !m.gsd_ok {
        return (
            "alert-banner danger",
            format!("CẢNH BÁO GSD: Dưới ngưỡng tối thiểu 5x5 px/cell theo IEC TS 62446-3. Khuyến nghị hạ độ cao bay xuống <= {}m.", m.max_alt_m),
        );
    }
    if !m.wind_ok {
        return (
            "alert-banner warn",
            format!("CẢNH BÁO GIÓ MẠNH ({:.1} m/s > {MAX_WIND_4BFT_MS:.1} m/s / 4 Bft): Đối lưu làm mát bề mặt gây giảm ΔT đo được theo IEC TS 62446-3.", m.wind_ms),
        );
    }
    if !m.irr_ok {
        return (
            "alert-banner warn",
            format!("CẢNH BÁO BỨC XẠ THẤP ({:.0} W/m2 < {MIN_IRRADIANCE_WM2:.0} W/m2): Sai số chuẩn hóa ΔT về 1.000 W/m2 sẽ tăng cao.", m.irr),
        );
    }
    if !m.gsd_30deg_ok {
        return (
            "alert-banner warn",
            format!(
                "Đạt chuẩn nadir ({:.1} px/cell), nhưng góc nghiêng 30° chỉ còn {:.1} px/cell (< 5,0 do cos 30°).",
                m.px_per_cell, m.px_per_cell_30deg
            ),
        );
    }
    (
        "alert-banner info",
        "Đạt chuẩn đo nhiệt định lượng IEC TS 62446-3 (GSD >= 5x5 px/cell cả nadir & 30°, G >= 600 W/m2, gió <= 7,9 m/s).".to_string(),
    )
}

#[component]
pub fn GsdIecBadge(
    #[prop(into)] camera_model: Signal<String>,
    #[prop(into)] altitude_m: Signal<f64>,
    #[prop(into)] irradiance_wm2: Signal<f64>,
    #[prop(optional, into)] wind_speed_ms: Option<Signal<f64>>,
) -> impl IntoView {
    let metrics = create_memo(move |_| {
        let cam = camera_model.get();
        let alt = altitude_m.get().clamp(10.0, 200.0);
        let factor = match cam.as_str() {
            "DJI_M2EA" => 12.0 / 90.0, // f=9.0mm, p=12um -> 0.1333 cm/px/m
            "DJI_P1" => 0.0125,        // RGB survey
            _ => 12.0 / 135.0,         // DJI_ZH20T: f=13.5mm, p=12um -> 0.08889 cm/px/m
        };
        let gsd_cm = alt * factor;
        let px_per_cell = CELL_SIZE_CM / gsd_cm.max(0.1);
        let px_per_cell_30deg = px_per_cell * OBLIQUE_ANGLE_DEG.to_radians().cos();
        let is_rgb_only = cam == "DJI_P1";
        let gsd_ok = !is_rgb_only && px_per_cell >= MIN_PX_PER_CELL;
        let gsd_30deg_ok = !is_rgb_only && px_per_cell_30deg >= MIN_PX_PER_CELL;
        let max_alt_m = match cam.as_str() {
            "DJI_M2EA" => 23,
            _ => 35,
        };
        let irr = irradiance_wm2.get();
        let wind_ms = wind_speed_ms.map(|s| s.get()).unwrap_or(0.0);
        IecMetrics {
            gsd_cm,
            px_per_cell,
            px_per_cell_30deg,
            gsd_ok,
            gsd_30deg_ok,
            irr,
            irr_ok: irr >= MIN_IRRADIANCE_WM2,
            wind_ms,
            wind_ok: wind_ms <= MAX_WIND_4BFT_MS,
            max_alt_m,
            is_rgb_only,
        }
    });

    view! {
        <div style="display: flex; flex-direction: column; gap: 8px;">
            <div class="kpi-grid-2">
                <div class="kpi-cell">
                    <div class="kpi-cell-label">
                        {move || if metrics.get().is_rgb_only { "GSD Ảnh RGB (Ortho)" } else { "GSD Ảnh nhiệt (ước tính)" }}
                    </div>
                    <div class="text-mono-lg" style=move || {
                        let m = metrics.get();
                        color_for_status(m.is_rgb_only, m.gsd_ok)
                    }>
                        {move || format!("{:.2} cm/px", metrics.get().gsd_cm)}
                    </div>
                </div>
                <div class="kpi-cell">
                    <div class="kpi-cell-label">
                        {move || if metrics.get().is_rgb_only { "Kênh cảm biến nhiệt" } else { "Mật độ Cell pin (15.6cm)" }}
                    </div>
                    <div class="text-mono-lg" style=move || {
                        let m = metrics.get();
                        color_for_status(m.is_rgb_only, m.gsd_ok)
                    }>
                        {move || {
                            let m = metrics.get();
                            if m.is_rgb_only {
                                "RGB Only".to_string()
                            } else {
                                format!("{:.1} x {:.1} px", m.px_per_cell, m.px_per_cell)
                            }
                        }}
                    </div>
                    {move || {
                        let m = metrics.get();
                        (!m.is_rgb_only).then(|| view! {
                            <div style="font-size: 10px; color: var(--text-muted); margin-top: 2px;">
                                {format!("Góc 30°: {:.1} x {:.1} px", m.px_per_cell_30deg, m.px_per_cell_30deg)}
                            </div>
                        })
                    }}
                </div>
            </div>

            {move || {
                let m = metrics.get();
                let (cls, msg) = build_iec_banner(&m);
                view! { <div class=cls>{msg}</div> }
            }}
        </div>
    }
}
