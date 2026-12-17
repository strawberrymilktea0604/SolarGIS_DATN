//! Tối đa 3 lớp HUD nổi trên bản đồ MapLibre WebGL (DESIGN.md Mục 4)

use leptos::{
    component, expect_context, view, IntoView, Show, SignalGet, SignalGetUntracked, SignalSet,
    SignalUpdate,
};

use crate::components::icons::{IconCompass, IconMaximize, IconMinus, IconPlus, IconX};
use crate::map_bridge::{adjust_map_zoom, filter_modules_on_webgl, fly_to_lng_lat};
use crate::state::{find_plant_preset, AppSignals};

#[component]
pub fn MapHudOverlays() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    let reset_filter = move |_| {
        signals.active_filter.set("ALL".to_string());
        let faults = signals.fault_cache.get_untracked();
        let is_latest = signals.is_latest_campaign.get_untracked();
        let (cnt, dt) = filter_modules_on_webgl(&faults, is_latest, "ALL");
        signals.filtered_count.set(cnt);
        signals.filter_latency_ms.set(dt);
    };

    view! {
        // 1. HUD Trên-Trái: Ngữ cảnh đang xem + Trạng thái SSE + Bộ lọc hoạt động
        <div class="hud-overlay hud-top-left">
            <span class="text-mono-sm" style="color: var(--accent-info);">
                {move || signals.selected_plant_code.get()}
            </span>

            <span style="color: var(--border-default);">"/"</span>

            <span class="text-mono-sm text-secondary">
                {move || {
                    let f = signals.active_filter.get();
                    if f == "ALL" {
                        "Tất cả CoA 1-3".to_string()
                    } else if f == "COA_1" {
                        format!("Lọc: CoA 1 (Ẩn {} lỗi)", signals.filtered_count.get())
                    } else {
                        format!("Lọc: {} ({})", f, signals.filtered_count.get())
                    }
                }}
            </span>

            <Show when=move || {
                signals.selected_campaign_id.get().is_some() && !signals.is_latest_campaign.get()
            }>
                    <span
                        class="qc-badge corrected"
                        title="Chế độ xem lịch sử: cô lập trạng thái theo từng đợt bay"
                    >
                        {move || if signals.clean_map_mode.get() { "LỊCH SỬ ĐỢT BAY" } else { "LỊCH SỬ · Ghost-Free" }}
                    </span>
                <button
                    class="btn-ghost"
                    style="height: 20px; padding: 0 5px; font-size: 11px; color: var(--accent-info);"
                    on:click=move |_| {
                        signals.selected_campaign_id.set(None);
                        signals.is_latest_campaign.set(true);
                    }
                >
                    "Về mới nhất"
                </button>
            </Show>

            <Show when=move || signals.active_filter.get() != "ALL">
                <button
                    class="btn-ghost"
                    style="height: 20px; padding: 0 4px; color: var(--text-secondary);"
                    title="Xóa bộ lọc"
                    on:click=reset_filter
                >
                    <IconX size=12 />
                </button>
            </Show>

            <Show when=move || signals.sse_connected.get() && !signals.clean_map_mode.get()>
                <span
                    class="text-mono-sm"
                    style="display: inline-flex; align-items: center; gap: 4px; color: var(--coa-1); padding-left: 4px; border-left: 1px solid var(--border-subtle);"
                >
                    <span class="health-dot ok"></span>
                    "SSE Live"
                </span>
            </Show>
        </div>

        // 1b. Cảnh báo QC dải bay (Aisle-Intrusion > 8% hoặc có quan sát ngoài lưới CAD không ghép được như TT12_39M)
        {move || {
            let warn_opt = signals.strip_qc_warning.get();
            let unmatched = signals.unmatched_observations_count.get();
            let aisle_warn = signals.aisle_intrusion_warning.get();
            let banner_text = warn_opt.or_else(|| {
                if aisle_warn || unmatched > 0 {
                    Some(format!(
                        "Cảnh báo QC dải bay: {} quan sát ngoài lưới CAD / Aisle-Intrusion vượt ngưỡng — Cần bay thấp hơn hoặc bổ sung CAD khu vực này.",
                        unmatched
                    ))
                } else {
                    None
                }
            });
            banner_text.map(|msg| view! {
                <div
                    class="hud-overlay"
                    role="alert"
                    style="position: absolute; top: 54px; left: 12px; max-width: 560px; background: rgba(120, 53, 15, 0.92); border: 1px solid #f59e0b; color: #fef3c7; padding: 8px 10px; border-radius: 6px; display: flex; align-items: flex-start; gap: 8px; font-size: 12px; line-height: 1.4; z-index: 20;"
                >
                    <span style="flex: 1;">{msg}</span>
                    <button
                        class="btn-ghost"
                        style="height: 20px; padding: 0 4px; color: #fde68a; flex-shrink: 0;"
                        title="Ẩn cảnh báo QC dải bay"
                        on:click=move |_| {
                            signals.strip_qc_warning.set(None);
                            signals.aisle_intrusion_warning.set(false);
                            signals.unmatched_observations_count.set(0);
                        }
                    >
                        <IconX size=12 />
                    </button>
                </div>
            })
        }}

        // 2. HUD Trên-Phải: Zoom +/-, Reset tâm nhà máy & Chế độ Clean Map (Alt+P)
        <div class="hud-overlay hud-top-right">
            <button
                class="hud-icon-btn"
                title="Phóng to (+)"
                on:click=move |_| adjust_map_zoom(1.0)
            >
                <IconPlus size=15 />
            </button>
            <button
                class="hud-icon-btn"
                title="Thu nhỏ (-)"
                on:click=move |_| adjust_map_zoom(-1.0)
            >
                <IconMinus size=15 />
            </button>
            <button
                class="hud-icon-btn"
                title="Về tâm nhà máy"
                on:click=move |_| {
                    let preset = find_plant_preset(&signals.selected_plant_code.get_untracked());
                    fly_to_lng_lat(preset.center_lon, preset.center_lat, preset.default_zoom);
                }
            >
                <IconCompass size=15 />
            </button>
            <button
                class=move || if signals.clean_map_mode.get() { "hud-icon-btn active" } else { "hud-icon-btn" }
                title="Chế độ Clean Map (Alt+P)"
                on:click=move |_| signals.clean_map_mode.update(|v| *v = !*v)
            >
                <IconMaximize size=15 />
            </button>
        </div>

        // 3. HUD Dưới-Trái: Chú giải IEC CoA 1-2-3 & Tọa độ Con trỏ / Độ trễ WASM
        <div class="hud-overlay hud-bottom-left">
            <div style="display: flex; align-items: center; gap: 12px; font-size: 11px; color: var(--text-secondary);">
                <span style="display: inline-flex; align-items: center; gap: 5px;">
                    <span class="swatch" style="background: var(--coa-1);"></span>
                    "CoA 1"
                </span>
                <span style="display: inline-flex; align-items: center; gap: 5px;">
                    <span class="swatch" style="background: var(--coa-2);"></span>
                    "CoA 2"
                </span>
                <span style="display: inline-flex; align-items: center; gap: 5px;">
                    <span class="swatch" style="background: var(--coa-3);"></span>
                    "CoA 3"
                </span>
            </div>

            <div
                class="text-mono-sm text-muted"
                style="display: flex; align-items: center; justify-content: space-between; gap: 12px; font-size: 11px; border-top: 1px solid var(--border-subtle); padding-top: 4px;"
            >
                <span>
                    {move || format!("{:.5}, {:.5}", signals.cursor_lat.get(), signals.cursor_lon.get())}
                </span>
                <span>
                    {move || {
                        if signals.clean_map_mode.get() {
                            format!("Z {:.1}", signals.map_zoom.get())
                        } else {
                            format!("Z {:.1} · WASM {:.1}ms", signals.map_zoom.get(), signals.filter_latency_ms.get())
                        }
                    }}
                </span>
            </div>
        </div>
    }
}
