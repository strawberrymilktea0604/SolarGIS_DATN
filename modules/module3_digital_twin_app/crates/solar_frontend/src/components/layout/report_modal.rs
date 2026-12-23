//! Modal Xuất Báo cáo Kỹ thuật chuẩn IEC TS 62446-3:2017 (Typst PDF + CSV Blob Download)

use leptos::{
    component, create_rw_signal, expect_context, view, IntoView, Show, SignalGet,
    SignalGetUntracked, SignalSet,
};
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::icons::{IconFileText, IconX};
use crate::components::primitives::{format_vn_int, DataRow, KpiCell};
use crate::map_bridge::download_binary_file;
use crate::state::{find_plant_preset, latest_valid_campaign_id, AppSignals};

#[component]
pub fn IecReportModal() -> impl IntoView {
    let signals = expect_context::<AppSignals>();
    let exporting = create_rw_signal(false);
    let export_msg = create_rw_signal::<Option<(bool, String)>>(None);

    let resolve_target_campaign = move || {
        signals
            .selected_campaign_id
            .get_untracked()
            .or_else(|| latest_valid_campaign_id(&signals.campaigns.get_untracked()))
    };

    let on_export_pdf = move |_| {
        let Some(cid) = resolve_target_campaign() else {
            export_msg.set(Some((
                true,
                "Chưa có đợt bay nào được chọn hoặc lưu trong PostGIS để xuất PDF.".to_string(),
            )));
            return;
        };

        exporting.set(true);
        export_msg.set(None);
        spawn_local(async move {
            match api::export_campaign_report_pdf(cid).await {
                Ok(res) => {
                    let kb = (res.bytes.len() as f64) / 1024.0;
                    download_binary_file(&res.bytes, "application/pdf", &res.filename);
                    let compile_info = res
                        .compile_ms
                        .map(|ms| format!(" · Typst biên dịch {:.1} ms", ms))
                        .unwrap_or_default();
                    let msg = format!(
                        "Đã tải xuống {} ({:.1} KB{}).",
                        res.filename, kb, compile_info
                    );
                    export_msg.set(Some((false, msg.clone())));
                    signals.status_notice.set(Some(msg));
                }
                Err(e) => {
                    export_msg.set(Some((true, e)));
                }
            }
            exporting.set(false);
        });
    };

    let on_export_csv = move |_| {
        let Some(cid) = resolve_target_campaign() else {
            export_msg.set(Some((
                true,
                "Chưa có đợt bay nào được chọn hoặc lưu trong PostGIS để xuất CSV.".to_string(),
            )));
            return;
        };

        exporting.set(true);
        export_msg.set(None);
        spawn_local(async move {
            match api::export_campaign_report_csv(cid).await {
                Ok(res) => {
                    let kb = (res.bytes.len() as f64) / 1024.0;
                    download_binary_file(&res.bytes, "text/csv;charset=utf-8", &res.filename);
                    let msg = format!("Đã tải xuống bảng O&M {} ({:.1} KB).", res.filename, kb);
                    export_msg.set(Some((false, msg.clone())));
                    signals.status_notice.set(Some(msg));
                }
                Err(e) => {
                    export_msg.set(Some((true, e)));
                }
            }
            exporting.set(false);
        });
    };

    view! {
        <Show when=move || signals.show_iec_report_modal.get()>
            <div class="modal-backdrop">
                <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Xuất báo cáo PDF IEC">
                    <div class="modal-header">
                        <div>
                            <div class="text-heading">"Xuất Báo cáo Kiểm định Nhiệt IEC TS 62446-3"</div>
                            <div style="font-size: 11px; color: var(--text-muted);">
                                "Biên dịch PDF thật bằng Typst (tokio::task::spawn_blocking) & Danh mục O&M CSV"
                            </div>
                        </div>
                        <button
                            class="btn-ghost"
                            on:click=move |_| signals.show_iec_report_modal.set(false)
                        >
                            <IconX size=16 />
                        </button>
                    </div>

                    <div class="modal-body">
                        {move || {
                            let preset = find_plant_preset(&signals.selected_plant_code.get());
                            let faults = signals.fault_cache.get();
                            let coa3 = faults.iter().filter(|f| f.iec_coa_class == 3).count();
                            let coa2 = faults.iter().filter(|f| f.iec_coa_class == 2).count();
                            let camp_name = signals
                                .selected_campaign_id
                                .get()
                                .and_then(|cid| signals.campaigns.get().into_iter().find(|c| c.id == cid))
                                .map(|c| c.campaign_name)
                                .unwrap_or_else(|| "Đợt bay mới nhất của nhà máy".to_string());

                            let qc_clo2_label = signals
                                .qc_summary
                                .get()
                                .map(|s| {
                                    format!(
                                        "{} chờ duyệt · {:.2}% cần QC (Precision {})",
                                        s.pending_qc_count,
                                        s.human_review_ratio_pct,
                                        s.online_precision_pct
                                            .map(|v| format!("{:.1}%", v))
                                            .unwrap_or_else(|| "N/A".to_string())
                                    )
                                })
                                .unwrap_or_else(|| "Chưa có thống kê QC đợt bay".to_string());

                            view! {
                                <div class="kpi-grid-3">
                                    <KpiCell label="Tổng Module" value=format_vn_int(preset.module_count) />
                                    <KpiCell label="Lỗi CoA 3" value=coa3.to_string() accent="var(--coa-3)" />
                                    <KpiCell label="Lỗi CoA 2" value=coa2.to_string() accent="var(--coa-2)" />
                                </div>

                                <div style="border-top: 1px solid var(--border-subtle); padding-top: 10px;">
                                    <DataRow label="Nhà máy" value=format!("{} · {}", preset.code, preset.name) />
                                    <DataRow label="Đợt bay xuất báo cáo" value=camp_name />
                                    <DataRow label="Kiểm duyệt QC (CLO2)" value=qc_clo2_label />
                                    <DataRow label="Chuẩn tham chiếu" value="IEC TS 62446-3:2017 · EPSG:32649" />
                                </div>
                            }
                        }}

                        {move || export_msg.get().map(|(is_err, msg)| {
                            let cls = if is_err { "alert-banner danger" } else { "alert-banner info" };
                            view! { <div class=cls>{msg}</div> }
                        })}
                    </div>

                    <div class="modal-footer">
                        <button
                            class="btn-ghost"
                            on:click=move |_| signals.show_iec_report_modal.set(false)
                        >
                            "Đóng"
                        </button>
                        <button
                            class="btn-secondary"
                            disabled=move || exporting.get()
                            on:click=on_export_csv
                        >
                            <span>"Tải CSV O&M"</span>
                        </button>
                        <button
                            class="btn-primary"
                            disabled=move || exporting.get()
                            on:click=on_export_pdf
                        >
                            <IconFileText size=14 />
                            <span>
                                {move || if exporting.get() { "Đang biên dịch Typst..." } else { "Tải Biên bản PDF (Typst)" }}
                            </span>
                        </button>
                    </div>
                </div>
            </div>
        </Show>
    }
}
