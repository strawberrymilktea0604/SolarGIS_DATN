//! Tab 2 — Chiến dịch bay, upload chia lô ảnh UAV và tiến độ xử lý AI theo thời gian thực.

use leptos::{
    component, create_node_ref, create_rw_signal, event_target_checked, event_target_value,
    expect_context, view, CollectView, IntoView, SignalGet, SignalGetUntracked, SignalSet,
};
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::icons::{IconPlay, IconX};
use crate::components::primitives::{EmptyState, SectionHeader};
use crate::state::{now_hhmmss, AppSignals};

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
pub(super) fn PipelinePanelBody() -> impl IntoView {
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
