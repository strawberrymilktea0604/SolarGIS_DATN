//! Kiểm định độ phân giải GSD (5x5 px/cell) & Bức xạ theo IEC TS 62446-3:2017

use leptos::*;

#[component]
pub fn GsdIecBadge(
    #[prop(into)] camera_model: Signal<String>,
    #[prop(into)] altitude_m: Signal<f64>,
    #[prop(into)] irradiance_wm2: Signal<f64>,
) -> impl IntoView {
    let metrics = create_memo(move |_| {
        let cam = camera_model.get();
        let alt = altitude_m.get().clamp(10.0, 200.0);
        let factor = match cam.as_str() {
            "DJI_M2EA" => 0.133,
            "DJI_P1" => 0.028,
            _ => 0.0888, // DJI_ZH20T
        };
        let gsd_cm = alt * factor;
        let px_per_cell = 16.5 / gsd_cm.max(0.1);
        let gsd_ok = px_per_cell >= 5.0;
        let irr = irradiance_wm2.get();
        let irr_ok = irr >= 600.0;
        (gsd_cm, px_per_cell, gsd_ok, irr, irr_ok)
    });

    view! {
        <div style="display: flex; flex-direction: column; gap: 8px;">
            <div class="kpi-grid-2">
                <div class="kpi-cell">
                    <div class="kpi-cell-label">"GSD Ảnh nhiệt (ước tính)"</div>
                    <div class="text-mono-lg" style=move || {
                        if metrics.get().2 { "color: var(--coa-1);" } else { "color: var(--coa-3);" }
                    }>
                        {move || format!("{:.2} cm/px", metrics.get().0)}
                    </div>
                </div>
                <div class="kpi-cell">
                    <div class="kpi-cell-label">"Mật độ Cell pin (16.5cm)"</div>
                    <div class="text-mono-lg" style=move || {
                        if metrics.get().2 { "color: var(--coa-1);" } else { "color: var(--coa-3);" }
                    }>
                        {move || format!("{:.1} x {:.1} px", metrics.get().1, metrics.get().1)}
                    </div>
                </div>
            </div>

            {move || {
                let (_, _, gsd_ok, irr, irr_ok) = metrics.get();
                if !gsd_ok {
                    view! {
                        <div class="alert-banner danger">
                            "CẢNH BÁO GSD: Dưới ngưỡng tối thiểu 5x5 px/cell theo IEC TS 62446-3. Khuyến nghị hạ độ cao bay xuống <= 37m."
                        </div>
                    }.into_view()
                } else if !irr_ok {
                    view! {
                        <div class="alert-banner warn">
                            {format!("CẢNH BÁO BỨC XẠ THẤP ({:.0} W/m2 < 600 W/m2): Sai số chuẩn hóa ΔT về 1.000 W/m2 sẽ tăng cao.", irr)}
                        </div>
                    }.into_view()
                } else {
                    view! {
                        <div class="alert-banner info">
                            "Đạt chuẩn đo nhiệt định lượng IEC TS 62446-3 (GSD >= 5x5 px/cell và G >= 600 W/m2)."
                        </div>
                    }.into_view()
                }
            }}
        </div>
    }
}
