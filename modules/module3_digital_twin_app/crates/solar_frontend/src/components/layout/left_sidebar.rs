//! Left Icon Rail (48px) + Left Context Panel (320px)

use leptos::{
    component, create_memo, create_node_ref, create_rw_signal, event_target_checked,
    event_target_value, expect_context, view, CollectView, IntoView, Show, SignalGet,
    SignalGetUntracked, SignalSet, SignalUpdate,
};
use solar_shared::QcStatus;
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::icons::{
    IconActivity, IconCheckSquare, IconChevronLeft, IconChevronRight, IconLayers, IconMaximize,
    IconPlay, IconRefresh, IconSliders, IconX,
};
use crate::components::primitives::{
    fault_class_vi, format_vn_int, DataRow, EmptyState, KpiCell, SectionHeader, SkeletonPanel,
};
use crate::map_bridge::{
    filter_modules_on_webgl, fly_to_lng_lat, highlight_module_mvt, set_module_layers_visibility,
    set_ortho_layer_opacity, sync_fault_list_to_webgl, SelectedModuleInfo,
};
use crate::state::{find_plant_preset, now_hhmmss, AppSignals, ExplorerTab, SidebarMode, UiAsyncMode};

#[component]
pub fn LeftSidebar() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    let pending_qc_count = create_memo(move |_| {
        signals
            .fault_cache
            .get()
            .iter()
            .filter(|f| matches!(f.qc_status, QcStatus::PendingQc))
            .count()
    });

    let switch_mode = move |mode: SidebarMode| {
        if signals.sidebar_mode.get_untracked() == mode && !signals.sidebar_collapsed.get_untracked()
        {
            signals.sidebar_collapsed.set(true);
        } else {
            signals.sidebar_mode.set(mode);
            signals.sidebar_collapsed.set(false);
        }
    };

    view! {
        <Show when=move || !signals.clean_map_mode.get()>
            // 1. Left Icon Rail (48px)
            <nav class="left-icon-rail" aria-label="Điều hướng công cụ SCADA">
                <div class="rail-group">
                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::Explorer
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Tổng quan & Lớp bản đồ"
                        on:click=move |_| switch_mode(SidebarMode::Explorer)
                    >
                        <IconLayers size=18 />
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::Pipeline
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Luồng xử lý AI & SSE Realtime"
                        on:click=move |_| switch_mode(SidebarMode::Pipeline)
                    >
                        <IconActivity size=18 />
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::QcQueue
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Hàng đợi hậu kiểm QC"
                        on:click=move |_| switch_mode(SidebarMode::QcQueue)
                    >
                        <IconCheckSquare size=18 />
                        <Show when=move || { pending_qc_count.get() > 0 }>
                            <span class="rail-badge">{move || pending_qc_count.get()}</span>
                        </Show>
                    </button>

                    <button
                        class=move || {
                            if !signals.sidebar_collapsed.get()
                                && signals.sidebar_mode.get() == SidebarMode::SlaSandbox
                            {
                                "rail-btn active"
                            } else {
                                "rail-btn"
                            }
                        }
                        title="Kiểm thử SLA & Trạng thái UI"
                        on:click=move |_| switch_mode(SidebarMode::SlaSandbox)
                    >
                        <IconSliders size=18 />
                    </button>
                </div>

                <div class="rail-group">
                    <button
                        class="rail-btn"
                        title="Thu gọn / Mở rộng Sidebar ([)"
                        on:click=move |_| signals.sidebar_collapsed.update(|v| *v = !*v)
                    >
                        {move || if signals.sidebar_collapsed.get() {
                            view! { <IconChevronRight size=16 /> }.into_view()
                        } else {
                            view! { <IconChevronLeft size=16 /> }.into_view()
                        }}
                    </button>

                    <button
                        class="rail-btn"
                        title="Chế độ Clean Map (Alt+P)"
                        on:click=move |_| signals.clean_map_mode.set(true)
                    >
                        <IconMaximize size=17 />
                    </button>
                </div>
            </nav>

            // 2. Left Context Panel (320px)
            <Show when=move || !signals.sidebar_collapsed.get()>
                <aside class="left-context-panel">
                    <div class="panel-header">
                        <span class="text-overline">
                            {move || match signals.sidebar_mode.get() {
                                SidebarMode::Explorer => "Khai phá & Lớp dữ liệu",
                                SidebarMode::Pipeline => "Luồng AI Worker & SSE",
                                SidebarMode::QcQueue => "Hàng đợi Hậu kiểm QC",
                                SidebarMode::SlaSandbox => "SLA & Kiểm thử Trạng thái",
                            }}
                        </span>
                        <span class="text-mono-sm text-muted">
                            {move || signals.selected_plant_code.get()}
                        </span>
                    </div>

                    <div class="panel-scroll">
                        {move || match signals.ui_async_mode.get() {
                            UiAsyncMode::Loading => view! {
                                <div class="panel-section">
                                    <SectionHeader title="Đang nạp dữ liệu..." />
                                    <SkeletonPanel rows=5 />
                                </div>
                            }.into_view(),
                            UiAsyncMode::Error => view! {
                                <div class="panel-section">
                                    <div class="alert-banner danger" style="margin-bottom: 10px;">
                                        "Mất đồng bộ PostGIS / Tile MVT (Chế độ Degraded). Bấm thử lại để khôi phục."
                                    </div>
                                    <button
                                        class="btn-secondary"
                                        style="width: 100%;"
                                        on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Normal)
                                    >
                                        <IconRefresh size=14 />
                                        <span>"Khôi phục trạng thái Normal"</span>
                                    </button>
                                </div>
                            }.into_view(),
                            UiAsyncMode::Empty => view! {
                                <div class="panel-section">
                                    <EmptyState
                                        title="Chưa có dữ liệu đợt bay"
                                        description="Nhà máy hiện tại chưa ghi nhận nhật ký kiểm tra nhiệt UAV hoặc đang bật giả lập trạng thái Empty."
                                    />
                                    <button
                                        class="btn-secondary"
                                        style="width: 100%; margin-top: 10px;"
                                        on:click=move |_| signals.ui_async_mode.set(UiAsyncMode::Normal)
                                    >
                                        "Quay lại chế độ Normal"
                                    </button>
                                </div>
                            }.into_view(),
                            UiAsyncMode::Normal => match signals.sidebar_mode.get() {
                                SidebarMode::Explorer => view! { <ExplorerPanelBody /> }.into_view(),
                                SidebarMode::Pipeline => view! { <PipelinePanelBody /> }.into_view(),
                                SidebarMode::QcQueue => view! { <QcQueuePanelBody /> }.into_view(),
                                SidebarMode::SlaSandbox => view! { <SlaSandboxPanelBody /> }.into_view(),
                            },
                        }}
                    </div>
                </aside>
            </Show>
        </Show>
    }
}

#[component]
fn ExplorerPanelBody() -> impl IntoView {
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

fn file_pair_stem_upper(filename: &str) -> String {
    let base = filename.rsplit(['/', '\\']).next().unwrap_or(filename);
    let stem = base
        .rsplit_once('.')
        .map(|(s, _)| s)
        .unwrap_or(base)
        .to_uppercase();
    for suffix in ["_W", "_V", "_T", "_IR"] {
        if let Some(prefix) = stem.strip_suffix(suffix) {
            return prefix.to_string();
        }
    }
    stem
}

fn group_files_into_upload_chunks(
    files: &web_sys::FileList,
    max_pairs: usize,
    max_batch_bytes: f64,
) -> Vec<Vec<web_sys::File>> {
    let mut pairs_by_stem: std::collections::BTreeMap<String, Vec<web_sys::File>> =
        std::collections::BTreeMap::new();
    for i in 0..files.length() {
        if let Some(f) = files.get(i) {
            let key = file_pair_stem_upper(&f.name());
            pairs_by_stem.entry(key).or_default().push(f);
        }
    }

    let mut chunks: Vec<Vec<web_sys::File>> = Vec::new();
    let mut cur_files: Vec<web_sys::File> = Vec::new();
    let mut cur_pairs: usize = 0;
    let mut cur_bytes: f64 = 0.0;

    for (_stem, group) in pairs_by_stem {
        let group_bytes: f64 = group.iter().map(|f| f.size()).sum();
        let would_exceed = !cur_files.is_empty()
            && (cur_pairs >= max_pairs || cur_bytes + group_bytes > max_batch_bytes);
        if would_exceed {
            chunks.push(std::mem::take(&mut cur_files));
            cur_pairs = 0;
            cur_bytes = 0.0;
        }
        cur_files.extend(group);
        cur_pairs += 1;
        cur_bytes += group_bytes;
    }

    if !cur_files.is_empty() {
        chunks.push(cur_files);
    }
    chunks
}

#[component]
fn PipelinePanelBody() -> impl IntoView {
    let signals = expect_context::<AppSignals>();
    let pair_count = create_rw_signal(10usize);
    let irradiance = create_rw_signal(850.0f64);
    let dispatching = create_rw_signal(false);
    let cleaning = create_rw_signal(false);

    // Upload đa luồng cặp ảnh _W.JPG & _T.JPG vào đợt bay đã chọn (tự động chia lô 6 cặp / < 48 MB)
    let file_input_ref = create_node_ref::<leptos::html::Input>();
    let strip_id_input = create_rw_signal(String::new());
    let dispatch_after_upload = create_rw_signal(true);
    let is_final_strip = create_rw_signal(true);
    let selected_file_count = create_rw_signal(0u32);
    let uploading_files = create_rw_signal(false);
    let upload_summary = create_rw_signal::<Option<String>>(None);

    let on_upload_submit = move |_| {
        let Some(cid) = signals.selected_campaign_id.get_untracked() else {
            upload_summary.set(Some(
                "Hãy chọn hoặc tạo 1 đợt bay ở thanh trên cùng trước khi upload ảnh.".to_string(),
            ));
            return;
        };
        let Some(el) = file_input_ref.get_untracked() else {
            return;
        };
        let Some(files) = el.files() else {
            upload_summary.set(Some("Chưa chọn tệp ảnh _W.JPG / _T.JPG nào.".to_string()));
            return;
        };
        if files.length() == 0 {
            upload_summary.set(Some("Chưa chọn tệp ảnh _W.JPG / _T.JPG nào.".to_string()));
            return;
        }

        let chunks = group_files_into_upload_chunks(&files, 6, 48.0 * 1024.0 * 1024.0);
        if chunks.is_empty() {
            upload_summary.set(Some("Chưa chọn tệp ảnh hợp lệ nào.".to_string()));
            return;
        }

        uploading_files.set(true);
        upload_summary.set(None);
        let strip_s = strip_id_input.get_untracked();
        let do_dispatch = dispatch_after_upload.get_untracked();
        let final_strip = is_final_strip.get_untracked();
        let plant = signals.selected_plant_code.get_untracked();
        let total_chunks = chunks.len();

        spawn_local(async move {
            let mut total_uploaded = 0usize;
            let mut total_paired = 0usize;
            let mut total_elapsed_ms = 0.0f64;
            let mut total_dewarp = 0usize;
            let mut total_rtk = 0usize;
            let mut failed_err: Option<String> = None;

            // Giữ nguyên 01 strip_id duy nhất cho toàn bộ dải bay (không gắn hậu tố _01/_02)
            // để bảo toàn Bidirectional Strip Anchoring & Multi-View Deduplication ở Module 2.
            let unified_strip_id = if strip_s.trim().is_empty() {
                let short_id = cid.to_string();
                format!("{}_{}_STRIP_01", plant, short_id[..8].to_uppercase())
            } else {
                strip_s.trim().to_string()
            };

            for (idx, chunk) in chunks.into_iter().enumerate() {
                upload_summary.set(Some(format!(
                    "Đang tải lô {}/{} ({} tệp)...",
                    idx + 1,
                    total_chunks,
                    chunk.len()
                )));
                let is_last_chunk = idx + 1 == total_chunks;
                let chunk_do_dispatch = do_dispatch && is_last_chunk;
                let chunk_is_final = final_strip && is_last_chunk;

                match api::upload_campaign_images_batch(
                    cid,
                    &unified_strip_id,
                    chunk_do_dispatch,
                    chunk_is_final,
                    &chunk,
                )
                .await
                {
                    Ok(res) => {
                        total_uploaded += res.uploaded_files;
                        total_paired += res.paired_count;
                        total_elapsed_ms += res.elapsed_ms;
                        total_dewarp += res.dewarp_applied_count;
                        total_rtk += res.rtk_fixed_count;
                    }
                    Err(e) => {
                        failed_err = Some(format!("Lỗi tại lô {}/{}: {}", idx + 1, total_chunks, e));
                        break;
                    }
                }
            }

            if let Some(err_msg) = failed_err {
                upload_summary.set(Some(err_msg.clone()));
                signals.status_notice.set(Some(err_msg));
            } else {
                if let Ok(list) = api::fetch_campaigns(&plant).await {
                    signals.campaigns.set(list);
                }
                signals.pipeline_processed_pairs.set(0);
                signals.pipeline_total_pairs.set(total_paired as i32);
                let secs = (total_elapsed_ms / 1000.0).max(0.001);
                let throughput = total_paired as f64 / secs;
                let msg = format!(
                    "Upload {} tệp ({} cặp, {} lô) trong {:.1}ms ({:.1} cặp/s) · Dewarp={} · RTK Fix={}",
                    total_uploaded,
                    total_paired,
                    total_chunks,
                    total_elapsed_ms,
                    throughput,
                    total_dewarp,
                    total_rtk
                );
                upload_summary.set(Some(msg.clone()));
                signals.status_notice.set(Some(msg));
            }
            uploading_files.set(false);
        });
    };

    let trigger_run = move |_| {
        dispatching.set(true);
        let plant = signals.selected_plant_code.get_untracked();
        let pairs = pair_count.get_untracked();
        let irr = irradiance.get_untracked();
        let name = format!("LIVE_SSE_{}_{}P_{}", plant, pairs, now_hhmmss());
        spawn_local(async move {
            match api::trigger_mock_run(&plant, &name, irr, pairs).await {
                Ok(res) => {
                    signals.active_pipeline_campaign_id.set(Some(res.campaign_id));
                    signals.pipeline_processed_pairs.set(0);
                    signals.pipeline_total_pairs.set(res.pair_count as i32);
                    if let Ok(list) = api::fetch_campaigns(&plant).await {
                        signals.campaigns.set(list);
                    }
                    signals.selected_campaign_id.set(Some(res.campaign_id));
                    signals.is_latest_campaign.set(true);
                    let q_len = res.queue_length.unwrap_or(1);
                    signals.status_notice.set(Some(format!(
                        "Đã lưu đợt bay {} & đẩy {} cặp vào Redis (Queue={}). Cần chạy Python AI Worker để xử lý và phát SSE.",
                        &res.campaign_id.to_string()[..8],
                        res.pair_count,
                        q_len
                    )));
                }
                Err(e) => {
                    signals.status_notice.set(Some(format!("Lỗi phát pipeline: {}", e)));
                }
            }
            dispatching.set(false);
        });
    };

    let cleanup_empty = move |_| {
        cleaning.set(true);
        let plant = signals.selected_plant_code.get_untracked();
        spawn_local(async move {
            match api::delete_empty_campaigns(&plant).await {
                Ok(deleted) => {
                    if let Ok(list) = api::fetch_campaigns(&plant).await {
                        signals.campaigns.set(list);
                    }
                    signals.selected_campaign_id.set(None);
                    signals.is_latest_campaign.set(true);
                    signals.status_notice.set(Some(format!(
                        "Đã xóa {} đợt bay test trống (PENDING/PROCESSING, 0 lỗi) tại {}.",
                        deleted, plant
                    )));
                }
                Err(e) => {
                    signals.status_notice.set(Some(e));
                }
            }
            cleaning.set(false);
        });
    };

    view! {
        <div class="panel-section">
            <SectionHeader title="Kích hoạt luồng xử lý giả lập" meta="Redis Queue" />
            <div class="form-grid-2" style="margin-bottom: 10px;">
                <div class="form-field">
                    <label class="form-label">"Số cặp ảnh (pairs)"</label>
                    <input
                        type="number"
                        class="control-input tabular-mono"
                        min="1"
                        max="50"
                        prop:value=move || pair_count.get().to_string()
                        on:input=move |ev| {
                            if let Ok(v) = event_target_value(&ev).parse::<usize>() {
                                pair_count.set(v.clamp(1, 50));
                            }
                        }
                    />
                </div>
                <div class="form-field">
                    <label class="form-label">"Bức xạ G (W/m2)"</label>
                    <input
                        type="number"
                        class="control-input tabular-mono"
                        min="200"
                        max="1300"
                        prop:value=move || irradiance.get().to_string()
                        on:input=move |ev| {
                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                irradiance.set(v);
                            }
                        }
                    />
                </div>
            </div>

            <button
                class="btn-secondary"
                style="width: 100%;"
                disabled=move || dispatching.get()
                on:click=trigger_run
            >
                <IconPlay size=14 />
                <span>
                    {move || if dispatching.get() { "Đang đẩy Redis Queue..." } else { "Chạy luồng AI & Phát SSE" }}
                </span>
            </button>

            <button
                class="btn-ghost"
                style="width: 100%; margin-top: 6px; color: var(--text-muted); border-color: var(--border-subtle);"
                disabled=move || cleaning.get()
                on:click=cleanup_empty
            >
                <IconX size=13 />
                <span>
                    {move || if cleaning.get() { "Đang dọn PostGIS..." } else { "Dọn đợt bay test trống (0 lỗi)" }}
                </span>
            </button>
        </div>

        <div class="panel-section">
            <SectionHeader title="Upload Đa luồng (_W.JPG & _T.JPG)" meta="Tokio XMP" />
            <div class="form-field" style="margin-bottom: 8px;">
                <label class="form-label">"Mã dải bay (strip_id — để trống tự sinh)"</label>
                <input
                    type="text"
                    class="control-input tabular-mono"
                    placeholder="VD: TN19_31M_STRIP_01"
                    prop:value=move || strip_id_input.get()
                    on:input=move |ev| strip_id_input.set(event_target_value(&ev))
                />
            </div>

            <div class="form-field" style="margin-bottom: 8px;">
                <label class="form-label">
                    {move || format!("Chọn cặp ảnh UAV ({} tệp đã chọn)", selected_file_count.get())}
                </label>
                <input
                    node_ref=file_input_ref
                    type="file"
                    multiple=true
                    accept=".jpg,.jpeg,.JPG,.JPEG"
                    style="font-size: 11px; color: var(--text-secondary);"
                    on:change=move |_| {
                        let cnt = file_input_ref
                            .get_untracked()
                            .and_then(|el| el.files())
                            .map(|fl| fl.length())
                            .unwrap_or(0);
                        selected_file_count.set(cnt);
                    }
                />
            </div>

            <label class="kv-row" style="cursor: pointer; margin-bottom: 6px;">
                <span class="kv-key">"Đẩy ngay vào Redis Queue Worker"</span>
                <input
                    type="checkbox"
                    prop:checked=move || dispatch_after_upload.get()
                    on:change=move |ev| dispatch_after_upload.set(event_target_checked(&ev))
                />
            </label>

            <label class="kv-row" style="cursor: pointer; margin-bottom: 8px;">
                <span class="kv-key">"Dải bay cuối đợt (Dọn bóng ma CSDL)"</span>
                <input
                    type="checkbox"
                    prop:checked=move || is_final_strip.get()
                    on:change=move |ev| is_final_strip.set(event_target_checked(&ev))
                />
            </label>

            <button
                class="btn-secondary"
                style="width: 100%;"
                disabled=move || uploading_files.get()
                on:click=on_upload_submit
            >
                {move || if uploading_files.get() { "Đang upload & bóc tách XMP..." } else { "Tải lên & Ghép cặp dải bay" }}
            </button>

            {move || upload_summary.get().map(|msg| view! {
                <div class="alert-banner info" style="margin-top: 8px; font-size: 11px;">{msg}</div>
            })}
        </div>

        <div class="panel-section">
            <SectionHeader title="Tiến độ nhận SSE (/api/events/stream)" />
            {move || {
                let proc_cnt = signals.pipeline_processed_pairs.get();
                let tot_cnt = signals.pipeline_total_pairs.get();
                let pct = if tot_cnt > 0 {
                    ((proc_cnt as f64 / tot_cnt as f64) * 100.0).clamp(0.0, 100.0)
                } else {
                    0.0
                };
                view! {
                    <div class="kv-row">
                        <span class="kv-key">"Kênh EventSource"</span>
                        <span class="kv-val" style=move || {
                            if signals.sse_connected.get() { "color: var(--coa-1);" } else { "color: var(--coa-2);" }
                        }>
                            {move || if signals.sse_connected.get() { "CONNECTED" } else { "CONNECTING" }}
                        </span>
                    </div>
                    <div class="kv-row" style="margin-bottom: 6px;">
                        <span class="kv-key">"Dải bay đã hoàn tất"</span>
                        <span class="kv-val">{format!("{}/{} ({:.0}%)", proc_cnt, tot_cnt, pct)}</span>
                    </div>
                    <div class="progress-track">
                        <div class="progress-fill" style=format!("width: {:.1}%;", pct)></div>
                    </div>
                }
            }}
        </div>

        <div class="panel-section">
            <SectionHeader title="Nhật ký cập nhật thời gian thực" />
            {move || {
                let logs = signals.sse_logs.get();
                if logs.is_empty() {
                    view! {
                        <EmptyState
                            title="Chưa có sự kiện SSE"
                            description="Nhấn nút chạy luồng AI phía trên hoặc chạy Python Worker để nhận sự kiện từng dải bay."
                        />
                    }.into_view()
                } else {
                    logs.into_iter().map(|entry| {
                        view! {
                            <div class="kv-row" style="border-bottom: 1px solid var(--border-subtle); padding: 5px 0;">
                                <div>
                                    <div class="text-mono-sm" style="color: var(--text-primary);">{entry.strip_id}</div>
                                    <div style="font-size: 11px; color: var(--text-muted);">{entry.timestamp_label}</div>
                                </div>
                                <div class="text-mono-sm" style="text-align: right; color: var(--accent-info);">
                                    {format!("+{0} mod ({1}/{2})", entry.updated_count, entry.processed, entry.total)}
                                </div>
                            </div>
                        }
                    }).collect_view()
                }
            }}
        </div>
    }
}

#[component]
fn QcQueuePanelBody() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    view! {
        <div class="panel-section">
            <SectionHeader title="Đánh giá AI & Chỉ tiêu CLO2" meta="Mục tiêu < 1,5%" />
            {move || {
                if let Some(s) = signals.qc_summary.get() {
                    let ratio_color = if s.human_review_ratio_pct <= 1.5 {
                        "var(--coa-1)"
                    } else {
                        "var(--coa-2)"
                    };
                    view! {
                        <div class="kpi-grid-2">
                            <KpiCell label="Chờ duyệt (PENDING)" value=s.pending_qc_count.to_string() accent="var(--qc-pending)" />
                            <KpiCell label="Tỷ lệ cần QC (CLO2)" value=format!("{:.2}%", s.human_review_ratio_pct) accent=ratio_color />
                            <KpiCell
                                label="Precision thực địa"
                                value=s.online_precision_pct.map(|v| format!("{:.1}%", v)).unwrap_or_else(|| "N/A".to_string())
                                accent="var(--accent-info)"
                            />
                            <KpiCell label="Gán lại / Bác bỏ" value=format!("{} / {}", s.human_corrected_count, s.qc_rejected_count) accent="var(--coa-2)" />
                        </div>
                    }.into_view()
                } else {
                    let all = signals.fault_cache.get();
                    let confirmed = all.iter().filter(|f| matches!(f.qc_status, QcStatus::HumanConfirmed)).count();
                    let corrected = all.iter().filter(|f| matches!(f.qc_status, QcStatus::HumanCorrected)).count();
                    let rejected = all.iter().filter(|f| matches!(f.qc_status, QcStatus::QcRejected)).count();
                    let auto_v = all.iter().filter(|f| matches!(f.qc_status, QcStatus::AutoVerified)).count();
                    let tp = confirmed + auto_v;
                    let denom = tp + rejected;
                    let prec = if denom > 0 { (tp as f64 / denom as f64) * 100.0 } else { 100.0 };
                    view! {
                        <div class="kpi-grid-2">
                            <KpiCell label="Đã duyệt / Auto" value=tp.to_string() accent="var(--coa-1)" />
                            <KpiCell label="Precision thực địa" value=format!("{:.1}%", prec) accent="var(--accent-info)" />
                            <KpiCell label="Gán lại vị trí" value=corrected.to_string() accent="var(--coa-2)" />
                            <KpiCell label="Bác bỏ (False Pos)" value=rejected.to_string() accent="var(--coa-3)" />
                        </div>
                    }.into_view()
                }
            }}

            <div style="margin-top: 8px; display: flex; flex-direction: column; gap: 4px;">
                <label class="kv-row" style="cursor: pointer;">
                    <span class="kv-key">"Chỉ hiện ca chờ duyệt (PENDING_QC)"</span>
                    <input
                        type="checkbox"
                        prop:checked=move || signals.qc_only_pending.get()
                        on:change=move |ev| signals.qc_only_pending.set(event_target_checked(&ev))
                    />
                </label>
                <label class="kv-row" style="cursor: pointer;">
                    <span class="kv-key">"Tự nhảy sang ca PENDING_QC kế tiếp"</span>
                    <input
                        type="checkbox"
                        prop:checked=move || signals.qc_auto_advance.get()
                        on:change=move |ev| signals.qc_auto_advance.set(event_target_checked(&ev))
                    />
                </label>
            </div>
        </div>

        <div class="panel-section">
            {move || {
                let only_pending = signals.qc_only_pending.get();
                let queue_items = signals.qc_queue.get();
                if !queue_items.is_empty() {
                    let filtered: Vec<_> = queue_items
                        .into_iter()
                        .filter(|x| !only_pending || x.qc_status == "PENDING_QC")
                        .take(50)
                        .collect();
                    let count_meta = format!("{} mục", filtered.len());
                    if filtered.is_empty() {
                        return view! {
                            <SectionHeader title="Danh sách kiểm duyệt QC" meta=count_meta />
                            <EmptyState
                                title="Không còn ca PENDING_QC"
                                description="Toàn bộ các ca bất định đã được kiểm duyệt xong."
                            />
                        }.into_view();
                    }
                    return view! {
                        <SectionHeader title="Danh sách kiểm duyệt QC" meta=count_meta />
                        {filtered.into_iter().map(|item| {
                            let is_pending = item.qc_status == "PENDING_QC";
                            let f_label = fault_class_vi(&item.fault_class);
                            let mod_id = item.module_id.clone();
                            let block_str = format!("{} · {} · +{:.1}C", item.block_code, item.string_code, item.temp_delta_norm_1000wm2_c);
                            let coa = item.iec_coa_class;
                            let qc_short = match item.qc_status.as_str() {
                                "PENDING_QC" => Some(("qc-badge pending", "QC")),
                                "HUMAN_CONFIRMED" => Some(("qc-badge verified", "OK")),
                                "HUMAN_CORRECTED" => Some(("qc-badge corrected", "FIX")),
                                "QC_REJECTED" => Some(("qc-badge rejected", "REJ")),
                                _ => None,
                            };
                            view! {
                                <button
                                    class="filter-row"
                                    on:click=move |_| {
                                        fly_to_lng_lat(item.lon, item.lat, 20.0);
                                        highlight_module_mvt(item.mvt_id as f64);
                                        signals.selected_module.set(Some(SelectedModuleInfo {
                                            mvt_id: item.mvt_id,
                                            module_id: item.module_id.clone(),
                                            block_code: item.block_code.clone(),
                                            string_code: item.string_code.clone(),
                                            row_id: item.row_id,
                                            pin_index: item.pin_index,
                                            coa_class: item.iec_coa_class,
                                            fault_class: item.fault_class.clone(),
                                            om_priority: item.om_priority.clone(),
                                            qc_status: item.qc_status.clone(),
                                            lng: item.lon,
                                            lat: item.lat,
                                        }));
                                    }
                                >
                                    <div style="text-align: left; min-width: 0;">
                                        <div class="text-mono-sm" style="color: var(--text-primary); overflow: hidden; text-overflow: ellipsis;">
                                            {mod_id}
                                        </div>
                                        <div style="font-size: 11px; color: var(--text-muted);">
                                            {format!("{} · {}", f_label, block_str)}
                                        </div>
                                    </div>
                                    <div style="display: flex; align-items: center; gap: 5px; flex-shrink: 0;">
                                        {qc_short.map(|(cls, lbl)| view! {
                                            <span class=cls>{lbl}</span>
                                        })}
                                        {(!is_pending && coa >= 2).then(|| view! {
                                            <span></span>
                                        })}
                                        <span
                                            class="text-mono-sm"
                                            style=if coa == 3 { "color: var(--coa-3);" } else { "color: var(--coa-2);" }
                                        >
                                            {format!("CoA {}", coa)}
                                        </span>
                                    </div>
                                </button>
                            }
                        }).collect_view()}
                    }.into_view();
                }

                // Fallback sang fault_cache nếu đang xem mẫu nhanh chưa chọn campaign PostGIS
                let mut rows = signals.fault_cache.get();
                if only_pending {
                    rows.retain(|x| matches!(x.qc_status, QcStatus::PendingQc));
                }
                rows.sort_by(|a, b| {
                    let a_p = matches!(a.qc_status, QcStatus::PendingQc) as u8;
                    let b_p = matches!(b.qc_status, QcStatus::PendingQc) as u8;
                    b_p.cmp(&a_p).then_with(|| b.iec_coa_class.cmp(&a.iec_coa_class))
                });
                rows.truncate(40);
                let count_meta = format!("{} mục", rows.len());
                if rows.is_empty() {
                    view! {
                        <SectionHeader title="Danh sách cần kiểm duyệt" meta=count_meta />
                        <EmptyState
                            title="Hàng đợi QC trống"
                            description="Hãy chọn một đợt bay có phát hiện bất thường hoặc nạp mẫu kiểm thử trong tab Tổng quan."
                        />
                    }.into_view()
                } else {
                    view! {
                        <SectionHeader title="Danh sách cần kiểm duyệt" meta=count_meta />
                        {rows.into_iter().map(|item| {
                        let mvt_id = item.mvt_id;
                        let coa = item.iec_coa_class;
                        let fault_str = format!("{:?}", item.fault_class);
                        let prio_str = format!("{:?}", item.om_priority);
                        let qc_str = match item.qc_status {
                            QcStatus::PendingQc => "PENDING_QC",
                            QcStatus::HumanConfirmed => "HUMAN_CONFIRMED",
                            QcStatus::HumanCorrected => "HUMAN_CORRECTED",
                            QcStatus::QcRejected => "QC_REJECTED",
                            QcStatus::AutoVerified => "AUTO_VERIFIED",
                        }.to_string();

                        let preset = find_plant_preset(&signals.selected_plant_code.get_untracked());
                        let f_label = fault_class_vi(&fault_str);
                        let is_pending = matches!(item.qc_status, QcStatus::PendingQc);

                        view! {
                            <button
                                class="filter-row"
                                on:click=move |_| {
                                    highlight_module_mvt(mvt_id as f64);
                                    signals.selected_module.set(Some(SelectedModuleInfo {
                                        mvt_id,
                                        module_id: format!("{}", mvt_id),
                                        block_code: "—".to_string(),
                                        string_code: "—".to_string(),
                                        row_id: 1,
                                        pin_index: 1,
                                        coa_class: coa,
                                        fault_class: fault_str.clone(),
                                        om_priority: prio_str.clone(),
                                        qc_status: qc_str.clone(),
                                        lng: preset.center_lon,
                                        lat: preset.center_lat,
                                    }));
                                }
                            >
                                <div style="text-align: left;">
                                    <div class="text-mono-sm" style="color: var(--text-primary);">
                                        {format!("MVT #{}", mvt_id)}
                                    </div>
                                    <div style="font-size: 11px; color: var(--text-muted);">
                                        {f_label}
                                    </div>
                                </div>
                                <div style="display: flex; align-items: center; gap: 6px;">
                                    {is_pending.then(|| view! {
                                        <span class="qc-badge pending">"QC"</span>
                                    })}
                                    <span
                                        class="text-mono-sm"
                                        style=if coa == 3 { "color: var(--coa-3);" } else { "color: var(--coa-2);" }
                                    >
                                        {format!("CoA {}", coa)}
                                    </span>
                                </div>
                            </button>
                        }
                    }).collect_view()}
                    }.into_view()
                }
            }}
        </div>
    }
}

#[component]
fn SlaSandboxPanelBody() -> impl IntoView {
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
