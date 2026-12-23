//! Modal khởi tạo Đợt bay kiểm tra UAV mới (4 tham số vật lý DJI Thermal SDK & GSD IEC)

use leptos::{
    component, create_effect, create_rw_signal, event_target_value, expect_context, view,
    CollectView, IntoView, Show, Signal, SignalGet, SignalGetUntracked, SignalSet,
};
use wasm_bindgen_futures::spawn_local;

use crate::api;
use crate::components::domain::gsd_iec_badge::GsdIecBadge;
use crate::components::icons::IconX;
use crate::state::{now_hhmmss, AppSignals, CreateCampaignPayload, PLANTS_CATALOG};

#[component]
pub fn CreateCampaignModal() -> impl IntoView {
    let signals = expect_context::<AppSignals>();

    let campaign_name = create_rw_signal(format!("UAV_AUDIT_{}", now_hhmmss()));
    let camera_model = create_rw_signal(String::from("DJI_ZH20T"));
    let altitude_m = create_rw_signal(35.0f64);
    let irradiance_wm2 = create_rw_signal(850.0f64);
    let wind_speed_ms = create_rw_signal(2.5f64);

    // 4 tham số hiệu chỉnh bức xạ cho DJI Thermal SDK (dirp_set_measurement_params)
    let emissivity = create_rw_signal(0.85f64);
    let reflected_temp_c = create_rw_signal(5.0f64);
    let relative_humidity_pct = create_rw_signal(68.0f64);
    let ambient_temp_c = create_rw_signal(32.0f64);

    let submitting = create_rw_signal(false);
    let error_msg = create_rw_signal::<Option<String>>(None);

    // Tự động sinh hậu tố thời gian mỗi lần mở modal để tránh trùng tên khi lưu nhiều đợt
    create_effect(move |_| {
        if signals.show_create_campaign_modal.get() {
            campaign_name.set(format!("UAV_AUDIT_{}", now_hhmmss()));
            error_msg.set(None);
        }
    });

    let on_submit = move |_| {
        let name = campaign_name.get_untracked().trim().to_string();
        if name.is_empty() {
            error_msg.set(Some("Tên đợt bay không được để trống.".to_string()));
            return;
        }
        submitting.set(true);
        error_msg.set(None);

        let plant_code = signals.selected_plant_code.get_untracked();
        let payload = CreateCampaignPayload {
            plant_code: plant_code.clone(),
            campaign_name: name,
            uav_camera_model: camera_model.get_untracked(),
            planned_altitude_m: altitude_m.get_untracked(),
            irradiance_wm2: irradiance_wm2.get_untracked(),
            ambient_temp_c: ambient_temp_c.get_untracked(),
            wind_speed_ms: wind_speed_ms.get_untracked(),
            relative_humidity_pct: relative_humidity_pct.get_untracked(),
            reflected_temp_c: reflected_temp_c.get_untracked(),
            emissivity: emissivity.get_untracked(),
        };

        spawn_local(async move {
            match api::create_campaign(&payload).await {
                Ok(created) => {
                    if let Ok(list) = api::fetch_campaigns(&plant_code).await {
                        signals.campaigns.set(list);
                    }
                    signals.selected_campaign_id.set(Some(created.campaign_id));
                    signals.is_latest_campaign.set(true);
                    signals.show_create_campaign_modal.set(false);
                    signals.status_notice.set(Some(format!(
                        "Đã tạo đợt bay {} (GSD {:.2} cm/px).",
                        created.campaign_name, created.gsd_thermal_cm
                    )));
                }
                Err(e) => {
                    error_msg.set(Some(e));
                }
            }
            submitting.set(false);
        });
    };

    view! {
        <Show when=move || signals.show_create_campaign_modal.get()>
            <div class="modal-backdrop">
                <div class="modal-dialog" role="dialog" aria-modal="true" aria-label="Tạo đợt bay kiểm tra UAV">
                    <div class="modal-header">
                        <div>
                            <div class="text-heading">"Khởi tạo Đợt bay Kiểm tra Nhiệt UAV"</div>
                            <div style="font-size: 11px; color: var(--text-muted);">
                                "Cấu hình 4 tham số DJI Thermal SDK (dirp) & Ngưỡng IEC TS 62446-3"
                            </div>
                        </div>
                        <button
                            class="btn-ghost"
                            on:click=move |_| signals.show_create_campaign_modal.set(false)
                        >
                            <IconX size=16 />
                        </button>
                    </div>

                    <div class="modal-body">
                        <div class="form-grid-2">
                            <div class="form-field">
                                <label class="form-label">"Nhà máy điện mặt trời"</label>
                                <select
                                    class="control-select"
                                    prop:value=move || signals.selected_plant_code.get()
                                    on:change=move |ev| signals.selected_plant_code.set(event_target_value(&ev))
                                >
                                    {PLANTS_CATALOG.iter().map(|p| view! {
                                        <option value=p.code>{format!("{} · {}", p.code, p.name)}</option>
                                    }).collect_view()}
                                </select>
                            </div>
                            <div class="form-field">
                                <label class="form-label">"Tên đợt bay"</label>
                                <input
                                    type="text"
                                    class="control-input tabular-mono"
                                    prop:value=move || campaign_name.get()
                                    on:input=move |ev| campaign_name.set(event_target_value(&ev))
                                />
                            </div>
                        </div>

                        <div class="form-grid-2">
                            <div class="form-field">
                                <label class="form-label">"Thiết bị Camera UAV"</label>
                                <select
                                    class="control-select"
                                    prop:value=move || camera_model.get()
                                    on:change=move |ev| camera_model.set(event_target_value(&ev))
                                >
                                    <option value="DJI_ZH20T">"DJI Zenmuse H20T (640x512 IR)"</option>
                                    <option value="DJI_M2EA">"DJI Mavic 2 Enterprise Adv."</option>
                                    <option value="DJI_P1">"DJI Zenmuse P1 (RGB Survey)"</option>
                                </select>
                            </div>
                            <div class="form-field">
                                <label class="form-label">"Độ cao bay thiết kế AGL (m)"</label>
                                <input
                                    type="number"
                                    class="control-input tabular-mono"
                                    min="15"
                                    max="150"
                                    step="1"
                                    prop:value=move || altitude_m.get().to_string()
                                    on:input=move |ev| {
                                        if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                            altitude_m.set(v);
                                        }
                                    }
                                />
                            </div>
                        </div>

                        <GsdIecBadge
                            camera_model=Signal::derive(move || camera_model.get())
                            altitude_m=Signal::derive(move || altitude_m.get())
                            irradiance_wm2=Signal::derive(move || irradiance_wm2.get())
                            wind_speed_ms=Signal::derive(move || wind_speed_ms.get())
                        />

                        <div style="border-top: 1px solid var(--border-subtle); padding-top: 10px;">
                            <div class="text-overline" style="margin-bottom: 8px;">
                                "4 Tham số Vật lý DJI Thermal SDK & Điều kiện Khí tượng"
                            </div>
                            <div class="form-grid-2">
                                <div class="form-field">
                                    <label class="form-label">"Độ phát xạ bề mặt kính (Emissivity 0.1-1.0)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="0.01"
                                        min="0.1"
                                        max="1.0"
                                        prop:value=move || format!("{:.2}", emissivity.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                emissivity.set(v);
                                            }
                                        }
                                    />
                                </div>
                                <div class="form-field">
                                    <label class="form-label">"Nhiệt độ phản xạ bầu trời (Reflected Temp °C)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="0.5"
                                        prop:value=move || format!("{:.1}", reflected_temp_c.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                reflected_temp_c.set(v);
                                            }
                                        }
                                    />
                                </div>
                                <div class="form-field">
                                    <label class="form-label">"Độ ẩm tương đối (Humidity 20-100%)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="1"
                                        min="20"
                                        max="100"
                                        prop:value=move || format!("{:.0}", relative_humidity_pct.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                relative_humidity_pct.set(v);
                                            }
                                        }
                                    />
                                </div>
                                <div class="form-field">
                                    <label class="form-label">"Nhiệt độ môi trường (Ambient Temp °C)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="0.5"
                                        prop:value=move || format!("{:.1}", ambient_temp_c.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                ambient_temp_c.set(v);
                                            }
                                        }
                                    />
                                </div>
                                <div class="form-field">
                                    <label class="form-label">"Bức xạ mặt trời G (W/m2)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="10"
                                        prop:value=move || format!("{:.0}", irradiance_wm2.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                irradiance_wm2.set(v);
                                            }
                                        }
                                    />
                                </div>
                                <div class="form-field">
                                    <label class="form-label">"Tốc độ gió bề mặt (m/s)"</label>
                                    <input
                                        type="number"
                                        class="control-input tabular-mono"
                                        step="0.5"
                                        prop:value=move || format!("{:.1}", wind_speed_ms.get())
                                        on:input=move |ev| {
                                            if let Ok(v) = event_target_value(&ev).parse::<f64>() {
                                                wind_speed_ms.set(v);
                                            }
                                        }
                                    />
                                </div>
                            </div>
                        </div>

                        {move || error_msg.get().map(|err| view! {
                            <div class="alert-banner danger">{err}</div>
                        })}
                    </div>

                    <div class="modal-footer">
                        <button
                            class="btn-secondary"
                            on:click=move |_| signals.show_create_campaign_modal.set(false)
                        >
                            "Hủy bỏ"
                        </button>
                        <button
                            class="btn-primary"
                            disabled=move || submitting.get()
                            on:click=on_submit
                        >
                            {move || if submitting.get() { "Đang lưu PostGIS..." } else { "Lưu đợt bay vào PostGIS" }}
                        </button>
                    </div>
                </div>
            </div>
        </Show>
    }
}
