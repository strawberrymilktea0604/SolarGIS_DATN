//! Right Inspector Drawer (384px, Mặc định ẩn, mở khi chọn 1 tấm pin trên WebGL)

use leptos::{
    component, create_effect, create_rw_signal, event_target_value, expect_context, view,
    CollectView, IntoView, RwSignal, Show, Signal, SignalGet, SignalGetUntracked, SignalSet,
    SignalUpdate,
};
use solar_shared::{ModuleFaultStateItem, OmPriority, QcReviewRequest, QcStatus};
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::domain::coa_badge::{CoaBadge, QcStatusBadge};
use crate::components::domain::dual_crop_viewer::DualCropViewer;
use crate::components::icons::{IconCheck, IconCopy, IconCrosshair, IconX};
use crate::components::primitives::{
    fault_class_vi, DataRow, EmptyState, KpiCell, SectionHeader, SkeletonPanel,
};
use crate::map_bridge::{
    clear_selected_module_highlight, copy_text_to_clipboard, filter_modules_on_webgl,
    fly_to_lng_lat, highlight_module_mvt, upsert_single_module_state, SelectedModuleInfo,
};
use crate::state::{
    fault_class_from_str, AffectedModuleState, AppSignals, InspectionHistoryItem,
    ModuleDetailResponse,
};

fn parse_om_priority(raw: &str) -> OmPriority {
    match raw {
        "HIGH" => OmPriority::HIGH,
        "MEDIUM" => OmPriority::MEDIUM,
        _ => OmPriority::LOW,
    }
}

fn parse_qc_status(raw: &str) -> QcStatus {
    match raw {
        "PENDING_QC" => QcStatus::PendingQc,
        "HUMAN_CONFIRMED" => QcStatus::HumanConfirmed,
        "HUMAN_CORRECTED" => QcStatus::HumanCorrected,
        "QC_REJECTED" => QcStatus::QcRejected,
        _ => QcStatus::AutoVerified,
    }
}

fn apply_qc_affected_modules(signals: AppSignals, affected: &[AffectedModuleState]) {
    for aff in affected {
        upsert_single_module_state(
            aff.mvt_id as f64,
            aff.iec_coa_class,
            &aff.fault_class,
            &aff.om_priority,
        );
    }

    signals.fault_cache.update(|cache| {
        for aff in affected {
            if aff.iec_coa_class <= 1 {
                cache.retain(|x| x.mvt_id != aff.mvt_id);
                continue;
            }
            let om_prio = parse_om_priority(&aff.om_priority);
            let qc_st = parse_qc_status(&aff.qc_status);
            if let Some(entry) = cache.iter_mut().find(|x| x.mvt_id == aff.mvt_id) {
                entry.iec_coa_class = aff.iec_coa_class;
                entry.fault_class = fault_class_from_str(&aff.fault_class);
                entry.om_priority = om_prio;
                entry.qc_status = qc_st;
            } else {
                cache.push(ModuleFaultStateItem {
                    mvt_id: aff.mvt_id,
                    fault_class: fault_class_from_str(&aff.fault_class),
                    iec_coa_class: aff.iec_coa_class,
                    om_priority: om_prio,
                    qc_status: qc_st,
                });
            }
        }
    });

    let active_f = signals.active_filter.get_untracked();
    if active_f != "ALL" {
        let faults_now = signals.fault_cache.get_untracked();
        let is_lat = signals.is_latest_campaign.get_untracked();
        let (cnt, dt) = filter_modules_on_webgl(&faults_now, is_lat, &active_f);
        signals.filtered_count.set(cnt);
        signals.filter_latency_ms.set(dt);
    }
}

struct ResolvedModuleView {
    mod_id: String,
    mvt_id: i64,
    block_code: String,
    string_code: String,
    row_id: i16,
    pin_idx: i32,
    coa_val: i16,
    fault_val: String,
    recovered: bool,
}

fn resolve_module_view(
    detail_opt: Option<&ModuleDetailResponse>,
    sel_opt: Option<&SelectedModuleInfo>,
    is_latest: bool,
) -> Option<ResolvedModuleView> {
    if let Some(d) = detail_opt {
        let (coa_val, fault_val) = match d.inspection.as_ref() {
            Some(i) if i.qc_status == "QC_REJECTED" => (1, "NORMAL".to_string()),
            Some(i) => (i.iec_coa_class, i.fault_class.clone()),
            None if is_latest => (
                d.module.current_coa_class,
                d.module.current_health_status.clone(),
            ),
            None => (1, "NORMAL".to_string()),
        };
        return Some(ResolvedModuleView {
            mod_id: d.module.module_id.clone(),
            mvt_id: d.module.mvt_id,
            block_code: d.module.block_code.clone(),
            string_code: d.module.string_code.clone(),
            row_id: d.module.row_id,
            pin_idx: d.module.pin_index,
            coa_val,
            fault_val,
            recovered: d.module.is_distorted_recovered,
        });
    }
    sel_opt.map(|s| ResolvedModuleView {
        mod_id: s.module_id.clone(),
        mvt_id: s.mvt_id,
        block_code: s.block_code.clone(),
        string_code: s.string_code.clone(),
        row_id: s.row_id,
        pin_idx: s.pin_index,
        coa_val: s.coa_class,
        fault_val: s.fault_class.clone(),
        recovered: false,
    })
}

fn spawn_module_detail_fetch(
    signals: AppSignals,
    reviewer_note: RwSignal<String>,
    lookup_key: String,
    camp_opt: Option<uuid::Uuid>,
) {
    let req_epoch = signals.module_detail_epoch.get_untracked().wrapping_add(1);
    signals.module_detail_epoch.set(req_epoch);
    signals.module_detail_loading.set(true);
    signals.module_detail_error.set(None);

    spawn_local(async move {
        let res = api::fetch_module_detail(&lookup_key, camp_opt).await;
        if signals.module_detail_epoch.get_untracked() != req_epoch {
            return;
        }
        match res {
            Ok(detail) => {
                let note = detail
                    .inspection
                    .as_ref()
                    .and_then(|insp| insp.reviewer_note.clone())
                    .unwrap_or_default();
                reviewer_note.set(note);
                signals.module_detail.set(Some(detail));
            }
            Err(e) => {
                signals.module_detail_error.set(Some(e));
                signals.module_detail.set(None);
            }
        }
        signals.module_detail_loading.set(false);
    });
}

fn render_history_section(
    signals: AppSignals,
    history: Vec<InspectionHistoryItem>,
) -> Option<impl IntoView> {
    if history.is_empty() {
        return None;
    }
    let trend_row = (history.len() >= 2).then(|| {
        let diff = history[0].temp_delta_norm_1000wm2_c - history[1].temp_delta_norm_1000wm2_c;
        let (label, color) = if diff >= 2.0 {
            (format!("+{:.1} C (Leo thang)", diff), "var(--coa-3)")
        } else if diff <= -2.0 {
            (format!("{:.1} C (Giảm nhiệt)", diff), "var(--coa-1)")
        } else {
            (format!("{:+.1} C (Ổn định)", diff), "var(--text-secondary)")
        };
        view! {
            <DataRow label="Diễn tiến ΔT_norm (2 đợt)" value=label tone_color=color />
        }
    });

    Some(view! {
        <div class="panel-section">
            <SectionHeader title="Lịch sử kiểm tra nhiệt" meta=format!("{} đợt", history.len()) />
            {trend_row}
            {history.into_iter().map(|h| {
                let cid = h.campaign_id;
                view! {
                    <button
                        class="filter-row"
                        style="margin-top: 4px; text-align: left;"
                        title="Chuyển sang xem bản đồ đợt bay này (không Ghost State)"
                        on:click=move |_| {
                            let is_top = signals
                                .campaigns
                                .get_untracked()
                                .first()
                                .map(|c| c.id == cid)
                                .unwrap_or(false);
                            signals.selected_campaign_id.set(Some(cid));
                            signals.is_latest_campaign.set(is_top);
                        }
                    >
                        <div>
                            <div style="font-size: 12px; color: var(--text-primary);">{h.campaign_name}</div>
                            <div style="font-size: 10px; color: var(--text-muted);">
                                {format!("{} · {}", fault_class_vi(&h.fault_class), h.qc_status)}
                            </div>
                        </div>
                        <span class="text-mono-sm" style=if h.iec_coa_class == 3 { "color: var(--coa-3);" } else { "color: var(--coa-2);" }>
                            {format!("CoA {} (+{:.1}C)", h.iec_coa_class, h.temp_delta_norm_1000wm2_c)}
                        </span>
                    </button>
                }
            }).collect_view()}
        </div>
    })
}

#[component]
pub fn RightInspectorDrawer() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    let reviewer_note = create_rw_signal(String::new());
    let show_reassign_input = create_rw_signal(false);
    let corrected_module_id = create_rw_signal(String::new());
    let qc_submitting = create_rw_signal(false);
    let qc_feedback = create_rw_signal::<Option<String>>(None);
    let copied_flash = create_rw_signal(false);

    // Tự động nạp chi tiết 7 bảng từ PostGIS mỗi khi đổi tấm pin đang chọn
    create_effect(move |_| {
        let sel_opt = signals.selected_module.get();
        let camp_opt = signals.selected_campaign_id.get();
        qc_feedback.set(None);
        show_reassign_input.set(false);
        corrected_module_id.set(String::new());

        let Some(sel) = sel_opt else {
            signals.module_detail.set(None);
            signals.module_detail_error.set(None);
            return;
        };

        let lookup_key = if sel.module_id.trim().is_empty() {
            sel.mvt_id.to_string()
        } else {
            sel.module_id.clone()
        };

        spawn_module_detail_fetch(signals, reviewer_note, lookup_key, camp_opt);
    });

    let close_drawer = move |_| {
        signals.selected_module.set(None);
        clear_selected_module_highlight();
    };

    let submit_qc = move |target_status: QcStatus| {
        let Some(detail) = signals.module_detail.get_untracked() else {
            return;
        };
        let Some(insp) = detail.inspection else {
            return;
        };
        if matches!(target_status, QcStatus::HumanCorrected)
            && corrected_module_id.get_untracked().trim().is_empty()
        {
            qc_feedback.set(Some("Vui lòng nhập module_id cần gán lại.".to_string()));
            return;
        }

        qc_submitting.set(true);
        qc_feedback.set(None);

        let log_id = insp.log_id;
        let payload = QcReviewRequest {
            qc_status: target_status,
            corrected_module_id: if matches!(target_status, QcStatus::HumanCorrected) {
                Some(corrected_module_id.get_untracked().trim().to_string())
            } else {
                None
            },
            reviewer_note: {
                let note = reviewer_note.get_untracked().trim().to_string();
                if note.is_empty() { None } else { Some(note) }
            },
        };
        let mod_id_now = detail.module.module_id.clone();
        let insp_campaign_id = insp.campaign_id;
        let camp_opt = signals.selected_campaign_id.get_untracked();

        spawn_local(async move {
            match api::patch_qc_review(log_id, &payload).await {
                Ok(resp) => {
                    apply_qc_affected_modules(signals, &resp.affected_modules);

                    // Làm mới hồ sơ module
                    if let Ok(fresh) = api::fetch_module_detail(&mod_id_now, camp_opt).await {
                        signals.module_detail.set(Some(fresh));
                    }

                    // Làm mới hàng đợi QC & tự nhảy sang ca PENDING_QC kế tiếp nếu bật
                    if let Ok(q) = api::fetch_qc_queue(insp_campaign_id).await {
                        signals.qc_summary.set(Some(q.summary));
                        let next_pending = if signals.qc_auto_advance.get_untracked() {
                            q.items
                                .iter()
                                .find(|it| it.qc_status == "PENDING_QC" && it.log_id != log_id)
                                .cloned()
                        } else {
                            None
                        };
                        signals.qc_queue.set(q.items);

                        if let Some(next_item) = next_pending {
                            fly_to_lng_lat(next_item.lon, next_item.lat, 20.0);
                            highlight_module_mvt(next_item.mvt_id as f64);
                            signals.selected_module.set(Some(SelectedModuleInfo {
                                mvt_id: next_item.mvt_id,
                                module_id: next_item.module_id,
                                block_code: next_item.block_code,
                                string_code: next_item.string_code,
                                row_id: next_item.row_id,
                                pin_index: next_item.pin_index,
                                coa_class: next_item.iec_coa_class,
                                fault_class: next_item.fault_class,
                                om_priority: next_item.om_priority,
                                qc_status: next_item.qc_status,
                                lng: next_item.lon,
                                lat: next_item.lat,
                            }));
                        }
                    }

                    show_reassign_input.set(false);
                    qc_feedback.set(Some(format!(
                        "Đã lưu QC & đồng bộ {} tấm pin lên WebGL.",
                        resp.affected_modules.len()
                    )));
                }
                Err(e) => {
                    qc_feedback.set(Some(format!("Lỗi lưu QC: {}", e)));
                }
            }
            qc_submitting.set(false);
        });
    };

    view! {
        <Show when=move || signals.selected_module.get().is_some()>
            <aside class="right-inspector-drawer" aria-label="Hồ sơ chi tiết tấm pin">
                // Header
                <div class="panel-header">
                    <div style="display: flex; align-items: center; gap: 8px; min-width: 0;">
                        <span class="text-overline">"Hồ sơ Module"</span>
                        <span class="text-mono-sm" style="color: var(--accent-info); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                            {move || {
                                if let Some(d) = signals.module_detail.get() {
                                    d.module.module_id
                                } else if let Some(s) = signals.selected_module.get() {
                                    s.module_id
                                } else {
                                    String::new()
                                }
                            }}
                        </span>
                    </div>

                    <div style="display: flex; align-items: center; gap: 2px;">
                        <button
                            class="btn-ghost"
                            title="Sao chép module_id"
                            on:click=move |_| {
                                let id = signals
                                    .module_detail
                                    .get_untracked()
                                    .map(|d| d.module.module_id)
                                    .or_else(|| signals.selected_module.get_untracked().map(|s| s.module_id))
                                    .unwrap_or_default();
                                copy_text_to_clipboard(&id);
                                copied_flash.set(true);
                            }
                        >
                            {move || if copied_flash.get() {
                                view! { <IconCheck size=13 /> }.into_view()
                            } else {
                                view! { <IconCopy size=13 /> }.into_view()
                            }}
                        </button>
                        <button
                            class="btn-ghost"
                            title="Phóng tới tấm pin"
                            on:click=move |_| {
                                if let Some(d) = signals.module_detail.get_untracked() {
                                    fly_to_lng_lat(d.module.lon, d.module.lat, 20.2);
                                } else if let Some(s) = signals.selected_module.get_untracked() {
                                    fly_to_lng_lat(s.lng, s.lat, 20.2);
                                }
                            }
                        >
                            <IconCrosshair size=14 />
                        </button>
                        <button class="btn-ghost" title="Đóng Inspector (Esc)" on:click=close_drawer>
                            <IconX size=15 />
                        </button>
                    </div>
                </div>

                <div class="panel-scroll">
                    {move || {
                        if signals.module_detail_loading.get() {
                            return view! {
                                <div class="panel-section">
                                    <SkeletonPanel rows=6 />
                                </div>
                            }.into_view();
                        }

                        let detail_opt = signals.module_detail.get();
                        let sel_opt = signals.selected_module.get();

                        let is_latest = signals.is_latest_campaign.get();
                        let Some(mv) = resolve_module_view(detail_opt.as_ref(), sel_opt.as_ref(), is_latest) else {
                            return view! { <div></div> }.into_view();
                        };
                        let ResolvedModuleView {
                            mod_id,
                            mvt_id,
                            block_code,
                            string_code,
                            row_id,
                            pin_idx,
                            coa_val,
                            fault_val,
                            recovered,
                        } = mv;

                        let insp_opt = detail_opt.as_ref().and_then(|d| d.inspection.clone());
                        let history = detail_opt.as_ref().map(|d| d.history.clone()).unwrap_or_default();

                        view! {
                            // Phần 1: Định vị & Phân hạng IEC CoA
                            <div class="panel-section">
                                <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px;">
                                    <CoaBadge coa_class=Signal::derive(move || coa_val) />
                                    {match &insp_opt {
                                        Some(insp) => {
                                            let st = insp.qc_status.clone();
                                            view! { <QcStatusBadge qc_status=Signal::derive(move || st.clone()) /> }.into_view()
                                        }
                                        None => view! { <span class="qc-badge verified">"HEALTHY"</span> }.into_view(),
                                    }}
                                </div>

                                <DataRow label="MVT Feature ID" value=format!("#{}", mvt_id) />
                                <DataRow label="Block / String" value=format!("{} · {}", block_code, string_code) />
                                <DataRow label="Vị trí bàn pin" value=format!("Hàng {} · Pin #{}", row_id, pin_idx) />
                                <DataRow
                                    label="Hình thái lỗi"
                                    value=fault_class_vi(&fault_val)
                                    tone_color=if coa_val == 3 { "var(--coa-3)" } else if coa_val == 2 { "var(--coa-2)" } else { "var(--coa-1)" }
                                />
                                {recovered.then(|| view! {
                                    <DataRow label="Phục hồi méo hình" value="Đã nội suy PCA" tone_color="var(--accent-info)" />
                                })}
                            </div>

                            // Phần 2: Dual-Crop Thermal IR vs RGB
                            <div class="panel-section">
                                <SectionHeader
                                    title="Ảnh cắt song song (Dual-Crop)"
                                    meta=insp_opt.as_ref().map(|i| format!("Conf {:.0}%", i.confidence * 100.0)).unwrap_or_default()
                                />
                                {
                                    let t_url = insp_opt.as_ref().and_then(|i| i.crop_thermal_url.clone());
                                    let r_url = insp_opt.as_ref().and_then(|i| i.crop_rgb_url.clone());
                                    let bbox = insp_opt.as_ref().map(|i| i.bbox_thermal_px.clone());
                                    let tmax = insp_opt.as_ref().map(|i| i.temp_max_c);
                                    let m_id = mod_id.clone();
                                    view! {
                                        <DualCropViewer
                                            thermal_url=Signal::derive(move || t_url.clone())
                                            rgb_url=Signal::derive(move || r_url.clone())
                                            bbox_thermal_px=Signal::derive(move || bbox.clone())
                                            temp_max_c=Signal::derive(move || tmax)
                                            module_id=Signal::derive(move || m_id.clone())
                                        />
                                    }
                                }
                            </div>

                            // Phần 3 & 4 & 5: Thông số nhiệt học, Đối sánh hình học & QC (nếu có log kiểm tra)
                            {match insp_opt {
                                Some(insp) => view! {
                                    <div class="panel-section">
                                        <SectionHeader title="Đo lường Radiometric & IEC" meta=insp.campaign_name.clone() />
                                        <div class="kpi-grid-2" style="margin-bottom: 8px;">
                                            <KpiCell label="Tmax điểm nóng" value=format!("{:.1} C", insp.temp_max_c) accent="var(--coa-3)" />
                                            <KpiCell label="Tref trung vị dãy" value=format!("{:.1} C", insp.temp_median_ref_c) />
                                            <KpiCell label="ΔT đo thực tế" value=format!("+{:.1} C", insp.temp_delta_measured_c) accent="var(--coa-2)" />
                                            <KpiCell
                                                label="ΔT chuẩn 1.000 W/m2"
                                                value=format!("+{:.1} C", insp.temp_delta_norm_1000wm2_c)
                                                accent=if insp.iec_coa_class == 3 { "var(--coa-3)" } else { "var(--coa-2)" }
                                            />
                                        </div>
                                        <DataRow
                                            label="Điều kiện bay UAV"
                                            value=format!("G {:.0} W/m2 · Wind {:.1} m/s · E={:.2}", insp.irradiance_wm2, insp.wind_speed_ms, insp.emissivity)
                                        />
                                    </div>

                                    <div class="panel-section">
                                        <SectionHeader title="Độ tin cậy & Neo Dải bay" meta=insp.anchoring_mode.clone() />
                                        <DataRow
                                            label="Spatial IoU"
                                            value=insp.spatial_iou.map(|v| format!("{:.3}", v)).unwrap_or_else(|| "N/A".to_string())
                                        />
                                        <DataRow
                                            label="Sai số tâm (Centroid Err)"
                                            value=insp.centroid_error_cm.map(|v| format!("{:.1} cm", v)).unwrap_or_else(|| "N/A".to_string())
                                        />
                                        <DataRow
                                            label="Hungarian Margin"
                                            value=insp.hungarian_margin.map(|v| format!("{:.3}", v)).unwrap_or_else(|| "N/A".to_string())
                                        />
                                        <DataRow
                                            label="Số ảnh quan sát"
                                            value=format!("{} khung hình · O&M {}", insp.observation_count, insp.om_priority)
                                        />
                                    </div>

                                    <div class="panel-section">
                                        <SectionHeader title="Phê duyệt Hậu kiểm QC" meta="PATCH PostGIS" />
                                        <div class="form-field" style="margin-bottom: 8px;">
                                            <label class="form-label">"Ghi chú kỹ sư O&M"</label>
                                            <input
                                                type="text"
                                                class="control-input"
                                                placeholder="VD: Đã kiểm tra thực địa, xác nhận cháy diode..."
                                                prop:value=move || reviewer_note.get()
                                                on:input=move |ev| reviewer_note.set(event_target_value(&ev))
                                            />
                                        </div>

                                        <Show when=move || show_reassign_input.get()>
                                            <div class="form-field" style="margin-bottom: 8px;">
                                                <label class="form-label">"Module ID đúng cần gán lại"</label>
                                                <input
                                                    type="text"
                                                    class="control-input tabular-mono"
                                                    placeholder="VD: tn19_block1_string4_00459"
                                                    prop:value=move || corrected_module_id.get()
                                                    on:input=move |ev| corrected_module_id.set(event_target_value(&ev))
                                                />
                                            </div>
                                        </Show>

                                        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;">
                                            <button
                                                class="btn-qc-confirm"
                                                disabled=move || qc_submitting.get()
                                                on:click=move |_| submit_qc(QcStatus::HumanConfirmed)
                                            >
                                                "Xác nhận"
                                            </button>

                                            {move || if show_reassign_input.get() {
                                                view! {
                                                    <button
                                                        class="btn-qc-correct"
                                                        disabled=move || qc_submitting.get()
                                                        on:click=move |_| submit_qc(QcStatus::HumanCorrected)
                                                    >
                                                        "Lưu gán lại"
                                                    </button>
                                                }.into_view()
                                            } else {
                                                view! {
                                                    <button
                                                        class="btn-qc-correct"
                                                        disabled=move || qc_submitting.get()
                                                        on:click=move |_| show_reassign_input.set(true)
                                                    >
                                                        "Gán lại ID"
                                                    </button>
                                                }.into_view()
                                            }}

                                            <button
                                                class="btn-qc-reject"
                                                disabled=move || qc_submitting.get()
                                                on:click=move |_| submit_qc(QcStatus::QcRejected)
                                            >
                                                "Bác bỏ"
                                            </button>
                                        </div>

                                        {move || qc_feedback.get().map(|msg| view! {
                                            <div class="alert-banner info" style="margin-top: 8px;">{msg}</div>
                                        })}
                                    </div>
                                }.into_view(),
                                None => view! {
                                    <div class="panel-section">
                                        <EmptyState
                                            title="Tấm pin bình thường (CoA 1)"
                                            description="Không có bản ghi bất thường nhiệt trong module_inspection_logs cho đợt bay đang chọn."
                                        />
                                    </div>
                                }.into_view(),
                            }}

                            // Lịch sử qua các đợt bay & Theo dõi diễn tiến suy thoái (Temporal Tracking)
                            {render_history_section(signals, history)}
                        }.into_view()
                    }}
                </div>
            </aside>
        </Show>
    }
}
