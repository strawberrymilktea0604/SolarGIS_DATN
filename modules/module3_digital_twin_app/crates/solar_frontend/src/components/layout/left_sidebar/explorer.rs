//! Tab 1 — Khám phá cây phân cấp Nhà máy / Block / String & bộ lọc lỗi WebGL.

use leptos::{
    component, create_rw_signal, event_target_checked, event_target_value, expect_context, view,
    CollectView, IntoView, SignalGet, SignalGetUntracked, SignalSet,
};
use solar_shared::QcStatus;
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::primitives::{
    format_vn_int, DataRow, EmptyState, KpiCell, SectionHeader, SkeletonPanel,
};
use crate::map_bridge::{
    filter_modules_on_webgl, fly_to_lng_lat, set_module_layers_visibility,
    set_ortho_layer_opacity, sync_fault_list_to_webgl,
};
use crate::state::{find_plant_preset, AppSignals, ExplorerTab};

#[component]
pub(super) fn ExplorerPanelBody() -> impl IntoView {
    let signals = expect_context::<AppSignals>();
    let sample_loading = create_rw_signal(false);

    let apply_filter = move |key: &'static str| {
        signals.active_filter.set(key.to_string());
        let faults = signals.fault_cache.get_untracked();
        let is_latest = signals.is_latest_campaign.get_untracked();
        let (cnt, dt) = filter_modules_on_webgl(&faults, is_latest, key);
        signals.filtered_count.set(cnt);
        signals.filter_latency_ms.set(dt);
    };

    let load_sample_faults = move |_| {
        sample_loading.set(true);
        let plant = signals.selected_plant_code.get_untracked();
        spawn_local(async move {
            match api::fetch_sample_faults(&plant).await {
                Ok(raw_faults) => {
                    let sync_ms = sync_fault_list_to_webgl(true, &raw_faults);
                    signals.sync_latency_ms.set(sync_ms);

                    // Parse vào fault_cache để lọc WASM tức thì
                    let parsed: Vec<solar_shared::ModuleFaultStateItem> = raw_faults
                        .iter()
                        .filter_map(|v| serde_json::from_value(v.clone()).ok())
                        .collect();
                    signals.fault_cache.set(parsed);
                    signals
                        .status_notice
                        .set(Some(format!("Đã nạp {} lỗi mẫu lên WebGL.", raw_faults.len())));
                }
                Err(e) => {
                    signals.status_notice.set(Some(format!("Lỗi nạp mẫu: {}", e)));
                }
            }
            sample_loading.set(false);
        });
    };

    view! {
        // Segmented Control 4 tabs trong Explorer
        <div class="panel-section" style="padding: 8px 12px;">
            <div class="segmented-bar">
                <button
                    class=move || if signals.explorer_tab.get() == ExplorerTab::Overview { "segmented-tab active" } else { "segmented-tab" }
                    on:click=move |_| signals.explorer_tab.set(ExplorerTab::Overview)
                >
                    "Tổng quan"
                </button>
                <button
                    class=move || if signals.explorer_tab.get() == ExplorerTab::Filters { "segmented-tab active" } else { "segmented-tab" }
                    on:click=move |_| signals.explorer_tab.set(ExplorerTab::Filters)
                >
                    "Bộ lọc"
                </button>
                <button
                    class=move || if signals.explorer_tab.get() == ExplorerTab::Tree { "segmented-tab active" } else { "segmented-tab" }
                    on:click=move |_| signals.explorer_tab.set(ExplorerTab::Tree)
                >
                    "Cây Block"
                </button>
                <button
                    class=move || if signals.explorer_tab.get() == ExplorerTab::Layers { "segmented-tab active" } else { "segmented-tab" }
                    on:click=move |_| signals.explorer_tab.set(ExplorerTab::Layers)
                >
                    "Lớp BĐ"
                </button>
            </div>
        </div>

        {move || match signals.explorer_tab.get() {
            ExplorerTab::Overview => {
                let plant_code_now = signals.selected_plant_code.get();
                let preset = find_plant_preset(&plant_code_now);
                let live_capacity_mwp = signals
                    .plant_capacity_map
                    .get()
                    .into_iter()
                    .find(|(code, _)| code == &plant_code_now)
                    .map(|(_, cap)| cap)
                    .unwrap_or(preset.capacity_mwp);
                let faults = signals.fault_cache.get();
                let coa3 = faults.iter().filter(|f| f.iec_coa_class == 3).count();
                let coa2 = faults.iter().filter(|f| f.iec_coa_class == 2).count();
                let pending = faults.iter().filter(|f| matches!(f.qc_status, QcStatus::PendingQc)).count();

                view! {
                    <div class="panel-section">
                        <SectionHeader title="Chỉ số nhà máy (V3)" meta=preset.code />
                        <div class="kpi-grid-2">
                            <KpiCell label="Tổng số tấm pin" value=format_vn_int(preset.module_count) />
                            <KpiCell label="Phục hồi méo hình" value=format!("+{}", format_vn_int(preset.distorted_recovered)) accent="var(--accent-info)" />
                            <KpiCell label="CoA 3 (Nghiêm trọng)" value=coa3.to_string() accent="var(--coa-3)" />
                            <KpiCell label="CoA 2 / Chờ QC" value=format!("{} / {}", coa2, pending) accent="var(--coa-2)" />
                        </div>
                    </div>

                    <div class="panel-section">
                        <SectionHeader title="Hồ sơ trạm & Chuẩn hình học" />
                        <DataRow label="Tên nhà máy" value=preset.name />
                        <DataRow label="Công suất lắp đặt" value=format!("{:.1} MWp", live_capacity_mwp) />
                        <DataRow label="Khóa đồng bộ WebGL" value="mvt_id (int64)" />
                        <DataRow label="Độ trễ sync WebGL" value=format!("{:.2} ms", signals.sync_latency_ms.get()) />
                    </div>

                    <div class="panel-section">
                        <SectionHeader title="Nạp nhanh mẫu kiểm thử" />
                        <p style="margin: 0 0 8px; font-size: 12px; color: var(--text-secondary);">
                            "Nạp tối đa 120 tấm pin mẫu từ PostGIS vào Feature-State WebGL để kiểm tra lọc tức thì."
                        </p>
                        <button
                            class="btn-secondary"
                            style="width: 100%;"
                            disabled=move || sample_loading.get()
                            on:click=load_sample_faults
                        >
                            {move || if sample_loading.get() { "Đang nạp..." } else { "Nạp lỗi mẫu từ PostGIS" }}
                        </button>
                    </div>
                }.into_view()
            }
            ExplorerTab::Filters => {
                let faults = signals.fault_cache.get();
                let total = faults.len();
                let coa3 = faults.iter().filter(|f| f.iec_coa_class == 3).count();
                let coa2 = faults.iter().filter(|f| f.iec_coa_class == 2).count();
                let pending = faults.iter().filter(|f| matches!(f.qc_status, QcStatus::PendingQc)).count();
                let bypass = faults.iter().filter(|f| matches!(f.fault_class, solar_shared::ThermalFaultClass::Bypass)).count();
                let open_c = faults.iter().filter(|f| matches!(f.fault_class, solar_shared::ThermalFaultClass::ModuleOpenCircuit)).count();
                let multi = faults.iter().filter(|f| matches!(f.fault_class, solar_shared::ThermalFaultClass::MultiHotSpot)).count();
                let single = faults.iter().filter(|f| matches!(f.fault_class, solar_shared::ThermalFaultClass::SingleHotSpot)).count();

                view! {
                    <div class="panel-section">
                        <SectionHeader title="Phân hạng IEC TS 62446-3" meta="WASM Linear" />
                        <button
                            class=move || if signals.active_filter.get() == "ALL" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("ALL")
                        >
                            <span>"Tất cả module (CoA 1-3)"</span>
                            <span class="text-mono-sm text-secondary">{format!("{} lỗi", total)}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "FAULTS_ONLY" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("FAULTS_ONLY")
                        >
                            <span>"Chỉ hiển thị tấm lỗi (CoA 2+3)"</span>
                            <span class="text-mono-sm" style="color: var(--coa-2);">{coa2 + coa3}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "COA_3" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("COA_3")
                        >
                            <span style="display: inline-flex; align-items: center; gap: 6px;">
                                <span class="swatch" style="background: var(--coa-3);"></span>
                                "CoA 3 · Nguy hiểm"
                            </span>
                            <span class="text-mono-sm" style="color: var(--coa-3);">{coa3}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "COA_2" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("COA_2")
                        >
                            <span style="display: inline-flex; align-items: center; gap: 6px;">
                                <span class="swatch" style="background: var(--coa-2);"></span>
                                "CoA 2 · Bất thường"
                            </span>
                            <span class="text-mono-sm" style="color: var(--coa-2);">{coa2}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "COA_1" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("COA_1")
                        >
                            <span style="display: inline-flex; align-items: center; gap: 6px;">
                                <span class="swatch" style="background: var(--coa-1);"></span>
                                "CoA 1 · Bình thường"
                            </span>
                            <span class="text-mono-sm" style="color: var(--coa-1);">"Normal"</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "PENDING_QC" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("PENDING_QC")
                        >
                            <span style="display: inline-flex; align-items: center; gap: 6px;">
                                <span class="swatch" style="background: var(--qc-pending);"></span>
                                "Chờ hậu kiểm QC"
                            </span>
                            <span class="text-mono-sm" style="color: var(--qc-pending);">{pending}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "DISTORTED_PCA" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("DISTORTED_PCA")
                        >
                            <span style="display: inline-flex; align-items: center; gap: 6px;">
                                <span class="swatch" style="background: #38bdf8;"></span>
                                "Vùng méo PCA (Khôi phục)"
                            </span>
                            <span class="text-mono-sm" style="color: #38bdf8;">"MVT"</span>
                        </button>
                    </div>

                    <div class="panel-section">
                        <SectionHeader title="4 Lớp lỗi hình thái nhiệt" />
                        <button
                            class=move || if signals.active_filter.get() == "ModuleOpenCircuit" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("ModuleOpenCircuit")
                        >
                            <span>"Hở mạch Module (OpenCircuit)"</span>
                            <span class="text-mono-sm">{open_c}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "Bypass" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("Bypass")
                        >
                            <span>"Lỗi Diode Bypass"</span>
                            <span class="text-mono-sm">{bypass}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "MultiHotSpot" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("MultiHotSpot")
                        >
                            <span>"Đa điểm quá nhiệt (Multi)"</span>
                            <span class="text-mono-sm">{multi}</span>
                        </button>
                        <button
                            class=move || if signals.active_filter.get() == "SingleHotSpot" { "filter-row active" } else { "filter-row" }
                            on:click=move |_| apply_filter("SingleHotSpot")
                        >
                            <span>"Điểm quá nhiệt đơn (Single)"</span>
                            <span class="text-mono-sm">{single}</span>
                        </button>
                    </div>
                }.into_view()
            }
            ExplorerTab::Tree => {
                if signals.blocks_loading.get() {
                    view! {
                        <div class="panel-section">
                            <SkeletonPanel rows=4 />
                        </div>
                    }.into_view()
                } else {
                    let blocks = signals.blocks_summary.get();
                    if blocks.is_empty() {
                        view! {
                            <div class="panel-section">
                                <EmptyState
                                    title="Chưa có dữ liệu Block"
                                    description="Không tìm thấy phân vùng solar_blocks từ PostGIS cho nhà máy này."
                                />
                            </div>
                        }.into_view()
                    } else {
                        view! {
                            <div class="panel-section">
                                <SectionHeader title="Phân vùng Block Inverter" meta=format!("{} Block", blocks.len()) />
                                {blocks.into_iter().map(|b| {
                                    let lon = b.center_lon;
                                    let lat = b.center_lat;
                                    view! {
                                        <button
                                            class="filter-row"
                                            on:click=move |_| {
                                                if lon.abs() > 0.1 && lat.abs() > 0.1 {
                                                    fly_to_lng_lat(lon, lat, 18.0);
                                                }
                                            }
                                        >
                                            <div style="text-align: left;">
                                                <div class="text-mono-sm" style="color: var(--text-primary);">{b.block_code}</div>
                                                <div style="font-size: 11px; color: var(--text-muted);">
                                                    {format!("{} string · {} tấm", b.string_count, format_vn_int(b.module_count as usize))}
                                                </div>
                                            </div>
                                            <div class="text-mono-sm" style="text-align: right;">
                                                <span style="color: var(--coa-3);">{format!("C3:{}", b.coa3_count)}</span>
                                                <span style="color: var(--text-muted);">" / "</span>
                                                <span style="color: var(--coa-2);">{format!("C2:{}", b.coa2_count)}</span>
                                            </div>
                                        </button>
                                    }
                                }).collect_view()}
                            </div>
                        }.into_view()
                    }
                }
            }
            ExplorerTab::Layers => {
                view! {
                    <div class="panel-section">
                        <SectionHeader title="Ortho Recovery (Raster PMTiles)" />
                        <div class="kv-row" style="margin-bottom: 6px;">
                            <span class="kv-key">"Độ mờ ảnh trực giao"</span>
                            <span class="kv-val">{move || format!("{:.0}%", signals.ortho_opacity.get() * 100.0)}</span>
                        </div>
                        <input
                            type="range"
                            min="0"
                            max="100"
                            step="2"
                            style="width: 100%; accent-color: var(--accent-brand);"
                            prop:value=move || (signals.ortho_opacity.get() * 100.0).round().to_string()
                            on:input=move |ev| {
                                if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                    let op = (v / 100.0).clamp(0.0, 1.0);
                                    signals.ortho_opacity.set(op);
                                    set_ortho_layer_opacity(op);
                                }
                            }
                        />
                        <p style="margin: 8px 0 0; font-size: 11px; color: var(--text-muted);">
                            "Tấm pin CoA 1 giữ độ mờ 36% để kỹ sư quan sát trực tiếp vết nứt, cỏ dại hoặc bóng râm trên nền Ortho bên dưới."
                        </p>
                    </div>

                    <div class="panel-section">
                        <SectionHeader title="Lớp Vector WebGL" />
                        <label class="kv-row" style="cursor: pointer; padding: 6px 0;">
                            <span class="kv-key">"Lớp ranh giới tấm pin (MVT)"</span>
                            <input
                                type="checkbox"
                                prop:checked=move || signals.show_module_polygons.get()
                                on:change=move |ev| {
                                    let checked = event_target_checked(&ev);
                                    signals.show_module_polygons.set(checked);
                                    set_module_layers_visibility(checked, signals.show_coa3_heatmap.get_untracked());
                                }
                            />
                        </label>
                        <label class="kv-row" style="cursor: pointer; padding: 6px 0;">
                            <span class="kv-key">"Bản đồ mật độ lỗi (Heatmap CoA 2+3)"</span>
                            <input
                                type="checkbox"
                                prop:checked=move || signals.show_coa3_heatmap.get()
                                on:change=move |ev| {
                                    let checked = event_target_checked(&ev);
                                    signals.show_coa3_heatmap.set(checked);
                                    set_module_layers_visibility(signals.show_module_polygons.get_untracked(), checked);
                                }
                            />
                        </label>
                    </div>
                }.into_view()
            }
        }}
    }
}
