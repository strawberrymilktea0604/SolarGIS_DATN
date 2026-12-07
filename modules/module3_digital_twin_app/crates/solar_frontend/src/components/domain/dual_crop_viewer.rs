//! Trình xem song song Dual-Crop (Ảnh Nhiệt Radiometric vs Ảnh RGB)

use leptos::*;

#[component]
pub fn DualCropViewer(
    #[prop(into)] thermal_url: Signal<Option<String>>,
    #[prop(into)] rgb_url: Signal<Option<String>>,
    #[prop(into)] bbox_thermal_px: Signal<Option<serde_json::Value>>,
    #[prop(into)] temp_max_c: Signal<Option<f64>>,
    #[prop(into)] module_id: Signal<String>,
) -> impl IntoView {
    let bbox_style = create_memo(move |_| {
        let Some(val) = bbox_thermal_px.get() else {
            return None;
        };
        // Hỗ trợ cả mảng [x1, y1, x2, y2] hoặc object {x, y, w, h}
        if let Some(arr) = val.as_array() {
            if arr.len() >= 4 {
                let x = arr[0].as_f64().unwrap_or(20.0).clamp(0.0, 90.0);
                let y = arr[1].as_f64().unwrap_or(20.0).clamp(0.0, 90.0);
                let w = arr[2].as_f64().unwrap_or(28.0).clamp(8.0, 80.0);
                let h = arr[3].as_f64().unwrap_or(28.0).clamp(8.0, 80.0);
                return Some(format!(
                    "left: {}%; top: {}%; width: {}%; height: {}%;",
                    x, y, w, h
                ));
            }
        }
        if let Some(obj) = val.as_object() {
            let x = obj.get("x").and_then(|v| v.as_f64()).unwrap_or(24.0).clamp(0.0, 90.0);
            let y = obj.get("y").and_then(|v| v.as_f64()).unwrap_or(24.0).clamp(0.0, 90.0);
            let w = obj.get("w").and_then(|v| v.as_f64()).unwrap_or(30.0).clamp(8.0, 80.0);
            let h = obj.get("h").and_then(|v| v.as_f64()).unwrap_or(30.0).clamp(8.0, 80.0);
            return Some(format!(
                "left: {}%; top: {}%; width: {}%; height: {}%;",
                x, y, w, h
            ));
        }
        None
    });

    view! {
        <div class="dual-crop-grid">
            <div class="crop-frame">
                <span class="crop-tag">"THERMAL IR"</span>
                {move || match thermal_url.get() {
                    Some(url) if !url.trim().is_empty() => view! {
                        <img src=url alt="Thermal Crop" />
                        {bbox_style.get().map(|st| view! {
                            <div class="hotspot-bbox-overlay" style=st></div>
                        })}
                    }.into_view(),
                    _ => view! {
                        <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; text-align: center;">
                            <span class="text-mono-sm" style="color: var(--coa-2);">
                                {move || temp_max_c.get().map(|t| format!("Tmax {:.1} C", t)).unwrap_or_else(|| "IR CROP READY".to_string())}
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
                    Some(url) if !url.trim().is_empty() => view! {
                        <img src=url alt="RGB Crop" />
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
