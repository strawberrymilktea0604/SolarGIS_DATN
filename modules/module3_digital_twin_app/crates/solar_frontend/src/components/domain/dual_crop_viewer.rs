//! Trình xem song song Dual-Crop (Ảnh Nhiệt Radiometric vs Ảnh RGB)

use leptos::{component, create_memo, view, IntoView, Signal, SignalGet};

#[component]
pub fn DualCropViewer(
    #[prop(into)] thermal_url: Signal<Option<String>>,
    #[prop(into)] rgb_url: Signal<Option<String>>,
    #[prop(into)] bbox_thermal_px: Signal<Option<serde_json::Value>>,
    #[prop(into)] temp_max_c: Signal<Option<f64>>,
    #[prop(into)] module_id: Signal<String>,
) -> impl IntoView {
    let bbox_style = create_memo(move |_| {
        let val = bbox_thermal_px.get()?;
        // Ảnh cắt từ `save_nadir_fault_crops()` (multiview_agg.py) được cắt theo bbox + pad_ratio=0.35
        // ở mỗi phía -> kích thước tổng = 1 + 2*0.35 = 1.70x bbox => hộp lỗi nằm chính giữa ảnh cắt:
        // left = 0.35/1.70 ≈ 20.6%, top = 20.6%, width = 1/1.70 ≈ 58.8%, height = 58.8%.
        // Tránh lỗi lấy tọa độ pixel tuyệt đối trên ảnh 640x512 (VD: x=310, y=240) rồi gắn trực tiếp "%".
        if let Some(obj) = val.as_object() {
            let is_pct = obj
                .get("normalized_pct")
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            if is_pct {
                let x = obj.get("x").and_then(|v| v.as_f64()).unwrap_or(20.6).clamp(0.0, 90.0);
                let y = obj.get("y").and_then(|v| v.as_f64()).unwrap_or(20.6).clamp(0.0, 90.0);
                let w = obj.get("w").and_then(|v| v.as_f64()).unwrap_or(58.8).clamp(8.0, 95.0);
                let h = obj.get("h").and_then(|v| v.as_f64()).unwrap_or(58.8).clamp(8.0, 95.0);
                return Some(format!("left: {:.1}%; top: {:.1}%; width: {:.1}%; height: {:.1}%;", x, y, w, h));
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
