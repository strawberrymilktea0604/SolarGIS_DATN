//! Tab 4 — Kiểm chứng kỹ thuật & thông số SLA thời gian thực.

use leptos::{
    component, event_target_value, expect_context, view, IntoView, SignalGet, SignalSet,
};

use crate::components::primitives::{DataRow, SectionHeader};
use crate::state::{AppSignals, UiAsyncMode};

#[component]
pub(super) fn SlaSandboxPanelBody() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    view! {
        <div class="panel-section">
            <SectionHeader title="4 Trạng thái Async UI (Test)" />
            <div class="form-grid-2">
                <button
                    class=move || if signals.ui_async_mode.get() == UiAsyncMode::Normal { "filter-row active" } else { "filter-row" }
                    on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Normal)
                >
                    <span>"Loaded (Normal)"</span>
                </button>
                <button
                    class=move || if signals.ui_async_mode.get() == UiAsyncMode::Loading { "filter-row active" } else { "filter-row" }
                    on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Loading)
                >
                    <span>"Loading Skeleton"</span>
                </button>
                <button
                    class=move || if signals.ui_async_mode.get() == UiAsyncMode::Empty { "filter-row active" } else { "filter-row" }
                    on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Empty)
                >
                    <span>"Empty State"</span>
                </button>
                <button
                    class=move || if signals.ui_async_mode.get() == UiAsyncMode::Error { "filter-row active" } else { "filter-row" }
                    on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Error)
                >
                    <span>"Error / Degraded"</span>
                </button>
            </div>
        </div>

        <div class="panel-section">
            <SectionHeader title="Chuẩn hóa nhiệt lượng IEC 62446-3" />
            <div class="kv-row">
                <span class="kv-key">"Bức xạ thử nghiệm (G)"</span>
                <span class="kv-val">{move || format!("{:.0} W/m2", signals.sla_irradiance_override.get())}</span>
            </div>
            <input
                type="range"
                min="400"
                max="1100"
                step="25"
                style="width: 100%; margin: 6px 0; accent-color: var(--accent-brand);"
                prop:value=move || signals.sla_irradiance_override.get().to_string()
                on:input=move |ev| {
                    if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                        signals.sla_irradiance_override.set(v);
                    }
                }
            />
            {move || {
                let g = signals.sla_irradiance_override.get().max(1.0);
                let sample_dt = 12.0;
                let norm_dt = sample_dt * (1000.0 / g);
                view! {
                    <DataRow label="Mẫu ΔT đo được" value="12.0 C" />
                    <DataRow
                        label="ΔT quy chuẩn 1.000 W/m2"
                        value=format!("{:.2} C", norm_dt)
                        tone_color={if norm_dt >= 20.0 { "var(--coa-3)" } else { "var(--coa-2)" }}
                    />
                }
            }}
        </div>

        <div class="panel-section">
            <SectionHeader title="SLA Hiệu năng WebGL / WASM" />
            <DataRow label="Feature-State Sync" value=format!("{:.2} ms", signals.sync_latency_ms.get()) />
            <DataRow label="WASM Filter (Vec<f64>)" value=format!("{:.2} ms", signals.filter_latency_ms.get()) />
            <DataRow label="Số Faults trong RAM" value=signals.fault_cache.get().len().to_string() />
        </div>
    }
}
