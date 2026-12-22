//! SolarGIS Digital Twin - Leptos WASM SCADA Frontend Entrypoint (V1.1 Flat Tactical Slate)

mod api;
mod components;
mod map_bridge;
mod state;

use leptos::{
    component, create_effect, mount_to_body, on_cleanup, provide_context, request_animation_frame,
    store_value, view, IntoView, Show, SignalGet, SignalGetUntracked, SignalSet, SignalUpdate,
    StoredValue,
};
use solar_shared::{CampaignProgressEvent, ModuleFaultStateItem};
use wasm_bindgen::{closure::Closure, JsCast};
use wasm_bindgen_futures::spawn_local;

use crate::components::icons::IconX;
use crate::components::layout::{
    campaign_modal::CreateCampaignModal, inspector_drawer::RightInspectorDrawer,
    left_sidebar::LeftSidebar, map_hud_overlays::MapHudOverlays, report_modal::IecReportModal,
    top_command_bar::TopCommandBar,
};
use crate::map_bridge::{
    clear_selected_module_highlight, filter_modules_on_webgl, focus_element_by_id,
    init_solargis_map, register_cursor_move_callback, sync_campaign_to_webgl,
    upsert_single_module_state, SelectedModuleInfo,
};
use crate::state::{find_plant_preset, AppSignals, SseTimelineEntry};

type StoredClosure<T> = StoredValue<Option<Closure<T>>>;
type KeyboardCb = StoredClosure<dyn FnMut(web_sys::KeyboardEvent)>;
type MessageCb = StoredClosure<dyn FnMut(web_sys::MessageEvent)>;
type EventCb = StoredClosure<dyn FnMut(web_sys::Event)>;
type MapClickCb = StoredClosure<dyn FnMut(wasm_bindgen::JsValue)>;
type CursorMoveCb = StoredClosure<dyn FnMut(f64, f64, f64)>;

fn apply_faults_to_webgl_and_cache(
    signals: AppSignals,
    is_latest: bool,
    faults: Vec<ModuleFaultStateItem>,
) {
    signals.is_latest_campaign.set(is_latest);
    let ms = sync_campaign_to_webgl(is_latest, &faults);
    signals.sync_latency_ms.set(ms);
    let (cnt, dt) =
        filter_modules_on_webgl(&faults, is_latest, &signals.active_filter.get_untracked());
    signals.filtered_count.set(cnt);
    signals.filter_latency_ms.set(dt);
    signals.fault_cache.set(faults);
}

fn handle_global_keydown(ev: web_sys::KeyboardEvent, signals: AppSignals) {
    let key = ev.key();
    if (ev.ctrl_key() || ev.meta_key()) && key.eq_ignore_ascii_case("k") {
        ev.prevent_default();
        focus_element_by_id("global-module-search");
    } else if ev.alt_key() && key.eq_ignore_ascii_case("p") {
        ev.prevent_default();
        signals.clean_map_mode.update(|v| *v = !*v);
    } else if key == "Escape" {
        if signals.show_create_campaign_modal.get_untracked() {
            signals.show_create_campaign_modal.set(false);
        } else if signals.show_iec_report_modal.get_untracked() {
            signals.show_iec_report_modal.set(false);
        } else if signals.selected_module.get_untracked().is_some() {
            signals.selected_module.set(None);
            clear_selected_module_highlight();
        }
    } else if key == "[" {
        // Tránh cướp phím khi đang gõ trong input/select
        if let Some(doc) = web_sys::window().and_then(|w| w.document()) {
            let tag = doc
                .active_element()
                .map(|el| el.tag_name().to_uppercase())
                .unwrap_or_default();
            if tag != "INPUT" && tag != "TEXTAREA" && tag != "SELECT" {
                signals.sidebar_collapsed.update(|v| *v = !*v);
            }
        }
    }
}

fn setup_global_keydown(signals: AppSignals, keydown_cb: KeyboardCb) {
    if !keydown_cb.with_value(|v| v.is_none()) {
        return;
    }
    let cb = Closure::wrap(Box::new(move |ev: web_sys::KeyboardEvent| {
        handle_global_keydown(ev, signals);
    }) as Box<dyn FnMut(web_sys::KeyboardEvent)>);
    if let Some(w) = web_sys::window() {
        let _ = w.add_event_listener_with_callback("keydown", cb.as_ref().unchecked_ref());
    }
    keydown_cb.set_value(Some(cb));
}

fn handle_sse_campaign_event(ev: web_sys::MessageEvent, signals: AppSignals) {
    let Some(raw_str) = ev.data().as_string() else {
        return;
    };
    let Ok(evt) = serde_json::from_str::<CampaignProgressEvent>(&raw_str) else {
        return;
    };

    let cur_plant_code = signals.selected_plant_code.get_untracked();
    let cur_plant_id = signals
        .plant_db_id_map
        .get_untracked()
        .into_iter()
        .find(|(c, _)| c == &cur_plant_code)
        .map(|(_, id)| id)
        .unwrap_or(1);

    signals
        .pipeline_processed_pairs
        .set(evt.progress.processed_pairs);
    signals.pipeline_total_pairs.set(evt.progress.total_pairs);
    signals.active_pipeline_campaign_id.set(Some(evt.campaign_id));

    let updated_len = evt.updated_modules.len();
    let strip_label = evt
        .strip_id
        .clone()
        .unwrap_or_else(|| "STRIP".to_string());
    let ts_label = evt
        .timestamp
        .map(|dt| dt.format("%H:%M:%S").to_string())
        .unwrap_or_else(|| "LIVE".to_string());

    signals.sse_logs.update(|logs| {
        logs.insert(
            0,
            SseTimelineEntry {
                strip_id: strip_label,
                processed: evt.progress.processed_pairs,
                total: evt.progress.total_pairs,
                updated_count: updated_len,
                timestamp_label: ts_label,
            },
        );
        if logs.len() > 25 {
            logs.truncate(25);
        }
    });

    // Chỉ tô màu SSE lên WebGL nếu người dùng đang xem đúng đợt bay này
    // (tránh làm rò rỉ Ghost State khi kỹ sư đang mở xem lại đợt bay lịch sử)
    let viewing_this_campaign = match signals.selected_campaign_id.get_untracked() {
        Some(sel_cid) => sel_cid == evt.campaign_id,
        None => evt.is_latest_campaign,
    };

    if evt.plant_id != cur_plant_id || !viewing_this_campaign {
        return;
    }

    if evt.unmatched_observations_count > 0 {
        signals
            .unmatched_observations_count
            .update(|c| *c = c.saturating_add(evt.unmatched_observations_count));
    }
    if evt.aisle_intrusion_warning {
        signals.aisle_intrusion_warning.set(true);
    }
    if let Some(warn) = evt.strip_qc_warning.clone() {
        signals.strip_qc_warning.set(Some(warn));
    }

    for item in &evt.updated_modules {
        let fault_s = format!("{:?}", item.fault_class);
        let prio_s = format!("{:?}", item.om_priority);
        let qc_s = item.qc_status.as_str();
        upsert_single_module_state(
            item.mvt_id as f64,
            item.iec_coa_class,
            &fault_s,
            &prio_s,
            qc_s,
        );
    }

    signals.fault_cache.update(|cache| {
        for item in &evt.updated_modules {
            if let Some(existing) = cache.iter_mut().find(|f| f.mvt_id == item.mvt_id) {
                existing.fault_class = item.fault_class;
                existing.iec_coa_class = item.iec_coa_class;
                existing.om_priority = item.om_priority;
                existing.qc_status = item.qc_status;
            } else {
                cache.push(ModuleFaultStateItem {
                    mvt_id: item.mvt_id,
                    fault_class: item.fault_class,
                    iec_coa_class: item.iec_coa_class,
                    om_priority: item.om_priority,
                    qc_status: item.qc_status,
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

#[derive(Clone, Copy)]
struct SseHandles {
    source: StoredValue<Option<web_sys::EventSource>>,
    message_cb: MessageCb,
    open_cb: EventCb,
    error_cb: EventCb,
}

impl SseHandles {
    fn new() -> Self {
        Self {
            source: store_value(None),
            message_cb: store_value(None),
            open_cb: store_value(None),
            error_cb: store_value(None),
        }
    }

    fn close_and_clear(&self) {
        if let Some(es) = self.source.get_value() {
            es.set_onopen(None);
            es.set_onerror(None);
            es.close();
        }
        self.message_cb.set_value(None);
        self.open_cb.set_value(None);
        self.error_cb.set_value(None);
        self.source.set_value(None);
    }
}

fn setup_sse_stream(signals: AppSignals, handles: &SseHandles) {
    if handles.source.get_value().is_some() {
        return;
    }
    let Ok(es) = web_sys::EventSource::new("/api/events/stream") else {
        signals.sse_connected.set(false);
        return;
    };
    let had_disconnect = std::rc::Rc::new(std::cell::Cell::new(false));
    let had_disconnect_open = std::rc::Rc::clone(&had_disconnect);
    let open_cb = Closure::wrap(Box::new(move |_ev: web_sys::Event| {
        signals.sse_connected.set(true);
        if had_disconnect_open.replace(false) {
            sync_selected_campaign_faults(signals, signals.selected_campaign_id.get_untracked());
        }
    }) as Box<dyn FnMut(web_sys::Event)>);

    let had_disconnect_err = std::rc::Rc::clone(&had_disconnect);
    let error_cb = Closure::wrap(Box::new(move |_ev: web_sys::Event| {
        signals.sse_connected.set(false);
        had_disconnect_err.set(true);
    }) as Box<dyn FnMut(web_sys::Event)>);

    let msg_cb = Closure::wrap(Box::new(move |ev: web_sys::MessageEvent| {
        handle_sse_campaign_event(ev, signals);
    }) as Box<dyn FnMut(web_sys::MessageEvent)>);

    es.set_onopen(Some(open_cb.as_ref().unchecked_ref()));
    es.set_onerror(Some(error_cb.as_ref().unchecked_ref()));
    let _ = es.add_event_listener_with_callback("campaign_event", msg_cb.as_ref().unchecked_ref());
    handles.open_cb.set_value(Some(open_cb));
    handles.error_cb.set_value(Some(error_cb));
    handles.message_cb.set_value(Some(msg_cb));
    handles.source.set_value(Some(es));
}

fn apply_campaign_fault_states_response(
    signals: AppSignals,
    is_latest: bool,
    resp: solar_shared::CampaignFaultStatesResponse,
) {
    apply_faults_to_webgl_and_cache(signals, is_latest, resp.faults);
    signals
        .unmatched_observations_count
        .set(resp.unmatched_observations_count);
    signals
        .aisle_intrusion_warning
        .set(resp.aisle_intrusion_warning);
    signals.strip_qc_warning.set(resp.strip_qc_warning);
}

fn fetch_initial_health_and_plants(signals: AppSignals) {
    spawn_local(async move {
        match api::fetch_health().await {
            Ok(h) => {
                signals.health.set(Some(h));
                signals.backend_error.set(None);
            }
            Err(e) => {
                signals.backend_error.set(Some(e));
            }
        }
        if let Ok(plants) = api::fetch_plants().await {
            let mut id_map = Vec::with_capacity(plants.len());
            let mut cap_map = Vec::with_capacity(plants.len());
            let mut pmtiles_map = Vec::with_capacity(plants.len());
            for p in plants {
                if let Some(cap) = p.capacity_mwp.filter(|&v| v > 0.0) {
                    cap_map.push((p.plant_code.clone(), cap));
                }
                let resolved_pmtiles = p
                    .pmtiles_url
                    .as_deref()
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(str::to_string)
                    .unwrap_or_else(|| find_plant_preset(&p.plant_code).pmtiles_url.to_string());
                pmtiles_map.push((p.plant_code.clone(), resolved_pmtiles));
                id_map.push((p.plant_code, p.id));
            }
            if !id_map.is_empty() {
                signals.plant_db_id_map.set(id_map);
            }
            if !cap_map.is_empty() {
                signals.plant_capacity_map.set(cap_map);
            }
            if !pmtiles_map.is_empty() && signals.plant_pmtiles_map.get_untracked() != pmtiles_map {
                signals.plant_pmtiles_map.set(pmtiles_map);
            }
        }
    });
}

fn refresh_qc_queue_for_campaign(signals: AppSignals, cid: uuid::Uuid, expected_epoch: u64) {
    spawn_local(async move {
        if let Ok(q) = api::fetch_qc_queue(cid).await {
            if signals.campaign_request_epoch.get_untracked() != expected_epoch {
                return;
            }
            signals.qc_summary.set(Some(q.summary));
            signals.qc_queue.set(q.items);
        }
    });
}

fn fetch_plant_campaigns_and_blocks(signals: AppSignals, p_code_async: String) {
    let plant_epoch = signals.plant_request_epoch.get_untracked().wrapping_add(1);
    signals.plant_request_epoch.set(plant_epoch);

    spawn_local(async move {
        match api::fetch_campaigns(&p_code_async).await {
            Ok(list) => {
                if signals.plant_request_epoch.get_untracked() != plant_epoch
                    || signals.selected_plant_code.get_untracked() != p_code_async
                {
                    return;
                }
                let latest_id_opt = state::latest_valid_campaign_id(&list);
                signals.campaigns.set(list);
                if signals.selected_campaign_id.get_untracked().is_none() {
                    if let Some(latest_id) = latest_id_opt {
                        let camp_epoch =
                            signals.campaign_request_epoch.get_untracked().wrapping_add(1);
                        signals.campaign_request_epoch.set(camp_epoch);
                        refresh_qc_queue_for_campaign(signals, latest_id, camp_epoch);
                        if let Ok(resp) = api::fetch_campaign_fault_states(latest_id).await {
                            if signals.plant_request_epoch.get_untracked() != plant_epoch
                                || signals.campaign_request_epoch.get_untracked() != camp_epoch
                                || signals.selected_plant_code.get_untracked() != p_code_async
                                || signals.selected_campaign_id.get_untracked().is_some()
                            {
                                return;
                            }
                            apply_campaign_fault_states_response(signals, true, resp);
                        }
                    } else {
                        signals.qc_queue.set(Vec::new());
                        signals.qc_summary.set(None);
                    }
                }
            }
            Err(_) => {
                if signals.plant_request_epoch.get_untracked() == plant_epoch
                    && signals.selected_plant_code.get_untracked() == p_code_async
                {
                    signals.campaigns.set(Vec::new());
                }
            }
        }
        if signals.plant_request_epoch.get_untracked() == plant_epoch
            && signals.selected_plant_code.get_untracked() == p_code_async
        {
            signals.campaigns_loading.set(false);
        }

        let blocks = api::fetch_blocks_summary(&p_code_async)
            .await
            .unwrap_or_default();
        if signals.plant_request_epoch.get_untracked() == plant_epoch
            && signals.selected_plant_code.get_untracked() == p_code_async
        {
            signals.blocks_summary.set(blocks);
            signals.blocks_loading.set(false);
        }
    });
}

fn sync_selected_campaign_faults(signals: AppSignals, camp_opt: Option<uuid::Uuid>) {
    let camp_epoch = signals.campaign_request_epoch.get_untracked().wrapping_add(1);
    signals.campaign_request_epoch.set(camp_epoch);

    let Some(cid) = camp_opt else {
        let campaigns_now = signals.campaigns.get_untracked();
        let latest_id_opt = state::latest_valid_campaign_id(&campaigns_now);
        if let Some(latest_id) = latest_id_opt {
            refresh_qc_queue_for_campaign(signals, latest_id, camp_epoch);
            spawn_local(async move {
                if let Ok(resp) = api::fetch_campaign_fault_states(latest_id).await {
                    if signals.campaign_request_epoch.get_untracked() != camp_epoch {
                        return;
                    }
                    apply_campaign_fault_states_response(signals, true, resp);
                }
            });
        } else {
            signals.qc_queue.set(Vec::new());
            signals.qc_summary.set(None);
            apply_faults_to_webgl_and_cache(signals, true, Vec::new());
        }
        return;
    };

    refresh_qc_queue_for_campaign(signals, cid, camp_epoch);
    spawn_local(async move {
        match api::fetch_campaign_fault_states(cid).await {
            Ok(resp) => {
                if signals.campaign_request_epoch.get_untracked() != camp_epoch {
                    return;
                }
                apply_campaign_fault_states_response(signals, resp.is_latest, resp);
            }
            Err(e) => {
                if signals.campaign_request_epoch.get_untracked() != camp_epoch {
                    return;
                }
                signals
                    .status_notice
                    .set(Some(format!("Không tải được fault_states đợt bay: {}", e)));
            }
        }
    });
}

#[component]
fn SolarDigitalTwinApp() -> impl IntoView {
    let signals = AppSignals::new();
    provide_context(signals);

    // Giữ sống các JS Closures (Map click, Cursor move, SSE EventSource, Keyboard) và thu hồi khi unmount
    let map_click_cb: MapClickCb = store_value(None);
    let cursor_cb: CursorMoveCb = store_value(None);
    let sse_handles = SseHandles::new();
    let keydown_cb: KeyboardCb = store_value(None);

    on_cleanup(move || {
        sse_handles.close_and_clear();
        keydown_cb.update_value(|opt| {
            if let Some(cb) = opt.take() {
                if let Some(w) = web_sys::window() {
                    let _ =
                        w.remove_event_listener_with_callback("keydown", cb.as_ref().unchecked_ref());
                }
            }
        });
        map_click_cb.set_value(None);
        cursor_cb.set_value(None);
    });

    // 1. Nạp /api/health, /api/plants, đăng ký bàn phím & khởi tạo SSE 1 lần khi mount
    create_effect(move |_| {
        fetch_initial_health_and_plants(signals);
        setup_global_keydown(signals, keydown_cb);
        setup_sse_stream(signals, &sse_handles);
    });

    // 2. Khi đổi nhà máy: khởi tạo lại MapLibre WebGL, nạp danh sách campaigns & blocks_summary
    create_effect(move |_| {
        let plant_code = signals.selected_plant_code.get();
        let preset = find_plant_preset(&plant_code);
        let pmtiles_url = signals
            .plant_pmtiles_map
            .get()
            .into_iter()
            .find(|(c, _)| c == &plant_code)
            .map(|(_, u)| u)
            .unwrap_or_else(|| preset.pmtiles_url.to_string());

        let next_epoch = signals.campaign_request_epoch.get_untracked().wrapping_add(1);
        signals.campaign_request_epoch.set(next_epoch);
        signals.campaigns.set(Vec::new());
        signals.selected_module.set(None);
        signals.selected_campaign_id.set(None);
        signals.is_latest_campaign.set(true);
        signals.fault_cache.set(Vec::new());
        signals.qc_queue.set(Vec::new());
        signals.qc_summary.set(None);
        signals.unmatched_observations_count.set(0);
        signals.aisle_intrusion_warning.set(false);
        signals.strip_qc_warning.set(None);
        signals.active_filter.set("ALL".to_string());
        signals.cursor_lon.set(preset.center_lon);
        signals.cursor_lat.set(preset.center_lat);
        signals.map_zoom.set(preset.default_zoom);

        signals.campaigns_loading.set(true);
        signals.blocks_loading.set(true);
        let p_code = plant_code.clone();

        request_animation_frame(move || {
            if signals.selected_plant_code.get_untracked() != p_code {
                return;
            }
            let click_closure =
                Closure::wrap(Box::new(move |val: wasm_bindgen::JsValue| {
                    if let Ok(info) = serde_wasm_bindgen::from_value::<SelectedModuleInfo>(val) {
                        signals.selected_module.set(Some(info));
                    }
                }) as Box<dyn FnMut(wasm_bindgen::JsValue)>);

            let mvt_template = format!("/api/tiles/{}/{{z}}/{{x}}/{{y}}.mvt", preset.code);
            init_solargis_map(
                "solargis-map",
                &pmtiles_url,
                &mvt_template,
                preset.center_lon,
                preset.center_lat,
                preset.default_zoom,
                &click_closure,
            );
            map_click_cb.set_value(Some(click_closure));

            let move_closure =
                Closure::wrap(Box::new(move |lon: f64, lat: f64, z: f64| {
                    signals.cursor_lon.set(lon);
                    signals.cursor_lat.set(lat);
                    signals.map_zoom.set(z);
                }) as Box<dyn FnMut(f64, f64, f64)>);
            register_cursor_move_callback(&move_closure);
            cursor_cb.set_value(Some(move_closure));

            fetch_plant_campaigns_and_blocks(signals, p_code);
        });
    });

    // 3. Khi đổi đợt bay: tải `/api/campaigns/:id/fault_states` và đồng bộ lên WebGL (chống Ghost State)
    create_effect(move |_| {
        let camp_opt = signals.selected_campaign_id.get();
        sync_selected_campaign_faults(signals, camp_opt);
    });

    view! {
        <div class="app-shell">
            <Show when=move || !signals.clean_map_mode.get()>
                <TopCommandBar />
            </Show>

            <div class="workspace-body">
                <LeftSidebar />

                <main class="map-stage">
                    <div id="solargis-map"></div>
                    <MapHudOverlays />
                </main>

                <RightInspectorDrawer />
            </div>

            <CreateCampaignModal />
            <IecReportModal />

            {move || signals.status_notice.get().map(|msg| view! {
                <div class="status-toast" role="status">
                    <span class="status-toast-msg">{msg}</span>
                    <button
                        class="btn-ghost"
                        style="height: 22px; padding: 0 4px; flex-shrink: 0;"
                        title="Đóng thông báo"
                        on:click=move |_| signals.status_notice.set(None)
                    >
                        <IconX size=13 />
                    </button>
                </div>
            })}
        </div>
    }
}

fn main() {
    console_error_panic_hook_setup();
    mount_to_body(SolarDigitalTwinApp);
}

fn console_error_panic_hook_setup() {
    std::panic::set_hook(Box::new(|info| {
        let msg = format!("SolarGIS WASM Panic: {}", info);
        web_sys::console::error_1(&wasm_bindgen::JsValue::from_str(&msg));
    }));
}
