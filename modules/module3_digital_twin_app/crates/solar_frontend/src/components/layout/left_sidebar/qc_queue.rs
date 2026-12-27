//! Tab 3 — Hàng đợi hậu kiểm QC (Human-in-the-Loop, minh chứng CLO2).

use leptos::{
    component, event_target_checked, expect_context, view, CollectView, IntoView, SignalGet,
    SignalGetUntracked, SignalSet,
};
use solar_shared::QcStatus;

use crate::components::primitives::{fault_class_vi, EmptyState, KpiCell, SectionHeader};
use crate::map_bridge::{fly_to_lng_lat, highlight_module_mvt, SelectedModuleInfo};
use crate::state::{find_plant_preset, AppSignals};

#[component]
pub(super) fn QcQueuePanelBody() -> impl IntoView {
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
