//! Modal Xuất Báo cáo Kỹ thuật chuẩn IEC TS 62446-3:2017

use leptos::{
    component, create_rw_signal, expect_context, view, IntoView, Show, SignalGet,
    SignalGetUntracked, SignalSet,
};
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::icons::{IconFileText, IconX};
use crate::components::primitives::{format_vn_int, DataRow, KpiCell};
use crate::state::{find_plant_preset, AppSignals};

#[component]
pub fn IecReportModal() -> impl IntoView {
    let signals = expect_context::<AppSignals>();
    let exporting = create_rw_signal(false);
    let export_msg = create_rw_signal::<Option<String>>(None);

    let on_export = move |_| {
        let camp_id = signals
            .selected_campaign_id
            .get_untracked()
            .or_else(|| signals.campaigns.get_untracked().first().map(|c| c.id));
        let Some(cid) = camp_id else {
            export_msg.set(Some(
                "Chưa có đợt bay nào được chọn hoặc lưu trong PostGIS để xuất PDF.".to_string(),
            ));
            return;
        };

        exporting.set(true);
        export_msg.set(None);
        spawn_local(async move {
            match api::export_campaign_report_pdf(cid).await {
                Ok(bytes_len) => {
                    if bytes_len == 0 {
                        export_msg.set(Some(
                            "Endpoint POST /report.pdf đã phản hồi HTTP 200 OK (bản Typst đang ở chế độ khung rỗng 0 bytes — sẵn sàng gắn template ở bước báo cáo PDF)."
                                .to_string(),
                        ));
                    } else {
                        export_msg.set(Some(format!(
                            "Đã tạo xong báo cáo IEC PDF ({} bytes).",
                            bytes_len
                        )));
                    }
                }
                Err(e) => export_msg.set(Some(e)),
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
                                "Tổng hợp thống kê CoA 1-2-3, thông số DJI SDK & danh mục tấm pin cần bảo trì O&M"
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
                                .unwrap_or_else(|| "Hiện trạng tổng hợp mới nhất".to_string());

                            view! {
                                <div class="kpi-grid-3">
                                    <KpiCell label="Tổng Module" value=format_vn_int(preset.module_count) />
                                    <KpiCell label="Lỗi CoA 3" value=coa3.to_string() accent="var(--coa-3)" />
                                    <KpiCell label="Lỗi CoA 2" value=coa2.to_string() accent="var(--coa-2)" />
                                </div>

                                <div style="border-top: 1px solid var(--border-subtle); padding-top: 10px;">
                                    <DataRow label="Nhà máy" value=format!("{} · {}", preset.code, preset.name) />
                                    <DataRow label="Đợt bay xuất báo cáo" value=camp_name />
                                    <DataRow label="Chuẩn tham chiếu" value="IEC TS 62446-3:2017" />
                                    <DataRow label="Hệ quy chiếu GIS" value="VN-2000 / UTM Zone 49N (EPSG:32649)" />
                                </div>
                            }
                        }}

                        {move || export_msg.get().map(|msg| view! {
                            <div class="alert-banner info">{msg}</div>
                        })}
                    </div>

                    <div class="modal-footer">
                        <button
                            class="btn-secondary"
                            on:click=move |_| signals.show_iec_report_modal.set(false)
                        >
                            "Đóng"
                        </button>
                        <button
                            class="btn-primary"
                            disabled=move || exporting.get()
                            on:click=on_export
                        >
                            <IconFileText size=14 />
                            <span>
                                {move || if exporting.get() { "Đang biên dịch Typst..." } else { "Tạo & Kiểm tra PDF IEC" }}
                            </span>
                        </button>
                    </div>
                </div>
            </div>
        </Show>
    }
}
