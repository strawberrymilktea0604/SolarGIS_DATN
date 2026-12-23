//! Trình xem song song Dual-Crop (Ảnh Nhiệt Radiometric vs Ảnh RGB)

use leptos::{component, create_effect, create_memo, create_rw_signal, view, IntoView, Signal, SignalGet, SignalSet};

#[component]
pub fn DualCropViewer(
    #[prop(into)] thermal_url: Signal<Option<String>>,
    #[prop(into)] rgb_url: Signal<Option<String>>,
    #[prop(into)] bbox_thermal_px: Signal<Option<serde_json::Value>>,
    #[prop(into)] temp_max_c: Signal<Option<f64>>,
    #[prop(into)] module_id: Signal<String>,
) -> impl IntoView {
    let thermal_failed = create_rw_signal(false);
    let rgb_failed = create_rw_signal(false);

    create_effect(move |_| {
        let _ = thermal_url.get();
        thermal_failed.set(false);
    });
    create_effect(move |_| {
        let _ = rgb_url.get();
        rgb_failed.set(false);
    });

    let bbox_style = create_memo(move |_| {
        let val = bbox_thermal_px.get()?;
        // Ảnh cắt từ `save_nadir_fault_crops()` (multiview_agg.py) được cắt theo bbox + pad_ratio=0.35
        // ở mỗi phía -> kích thước tổng = 1 + 2*0.35 = 1.70x bbox => hộp lỗi nằm chính giữa ảnh cắt:
        // left = 0.35/1.70 ≈ 20.6%, top = 20.6%, width = 1/1.70 ≈ 58.8%, height = 58.8%.
        // Tránh lỗi lấy tọa độ pixel tuyệt đối trên ảnh 640x512 (VD: x=310, y=240) rồi gắn trực tiếp "%".
        if let Some(obj) = val.as_object() {
            let is_pct = obj
                .get("normalized_pct")
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false);
            if is_pct {
                let x = obj.get("x").and_then(serde_json::Value::as_f64).unwrap_or(20.6).clamp(0.0, 90.0);
                let y = obj.get("y").and_then(serde_json::Value::as_f64).unwrap_or(20.6).clamp(0.0, 90.0);
                let w = obj.get("w").and_then(serde_json::Value::as_f64).unwrap_or(58.8).clamp(8.0, 95.0);
                let h = obj.get("h").and_then(serde_json::Value::as_f64).unwrap_or(58.8).clamp(8.0, 95.0);
                return Some(format!("left: {x:.1}%; top: {y:.1}%; width: {w:.1}%; height: {h:.1}%;"));
            }
            if obj.contains_key("x") || obj.contains_key("corners") {
                return Some("left: 20.6%; top: 20.6%; width: 58.8%; height: 58.8%;".to_string());
            }
        }
        if let Some(arr) = val.as_array() {
            if arr.len() >= 4 {
                return Some("left: 20.6%; top: 20.6%; width: 58.8%; height: 58.8%;".to_string());
            }
        }
        None
    });

    view! {
        <div class="dual-crop-grid">
            <div class="crop-frame">
                <span class="crop-tag">"THERMAL IR"</span>
                {move || match thermal_url.get() {
                    Some(url) if !url.trim().is_empty() && !thermal_failed.get() => view! {
                        <img
                            src=url
                            alt="Thermal Crop"
                            on:error=move |_| thermal_failed.set(true)
                        />
                        {bbox_style.get().map(|st| view! {
                            <div class="hotspot-bbox-overlay" style=st></div>
                        })}
                    }.into_view(),
                    Some(url) if !url.trim().is_empty() => view! {
                        <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; text-align: center;">
                            <span class="text-mono-sm" style="color: var(--coa-2);">
                                {move || temp_max_c.get().map(|t| format!("Tmax {t:.1} C")).unwrap_or_else(|| "IR CROP 404".to_string())}
                            </span>
                            <span style="font-size: 10px; color: var(--text-muted);">
                                {move || format!("{} (Không tải được tệp ảnh)", module_id.get())}
                            </span>
                        </div>
                    }.into_view(),
                    _ => view! {
                        <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; text-align: center;">
                            <span class="text-mono-sm" style="color: var(--coa-2);">
                                {move || temp_max_c.get().map(|t| format!("Tmax {t:.1} C")).unwrap_or_else(|| "IR CROP READY".to_string())}
                            </span>
                            <span style="font-size: 10px; color: var(--text-muted);">
                                {move || format!("{} (Chưa gắn URI file)", module_id.get())}
                            </span>
                        </div>
                    }.into_view(),
                }}
            </div>

            <div class="crop-frame">
                <span class="crop-tag">"RGB VISUAL"</span>
                {move || match rgb_url.get() {
                    Some(url) if !url.trim().is_empty() && !rgb_failed.get() => view! {
                        <img
                            src=url
                            alt="RGB Crop"
                            on:error=move |_| rgb_failed.set(true)
                        />
                    }.into_view(),
                    Some(url) if !url.trim().is_empty() => view! {
                        <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; text-align: center;">
                            <span class="text-mono-sm" style="color: var(--text-secondary);">"RGB CROP 404"</span>
                            <span style="font-size: 10px; color: var(--text-muted);">
                                "Không tải được tệp ảnh trên đĩa"
                            </span>
                        </div>
                    }.into_view(),
                    _ => view! {
                        <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; text-align: center;">
                            <span class="text-mono-sm" style="color: var(--text-secondary);">"RGB CROP"</span>
                            <span style="font-size: 10px; color: var(--text-muted);">
                                "Đối chứng dị vật / bóng râm"
                            </span>
                        </div>
                    }.into_view(),
                }}
            </div>
        </div>
    }
}
