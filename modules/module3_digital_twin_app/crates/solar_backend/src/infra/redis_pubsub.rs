//! Tác vụ nền lắng nghe Redis Pub/Sub và đẩy sự kiện tức thì sang kênh SSE.

use futures_util::StreamExt;
use std::{
    collections::HashMap,
    sync::{Arc, RwLock},
    time::Duration,
};
use tokio::sync::broadcast;
use uuid::Uuid;

use crate::cache::{
    extract_plant_id_from_pubsub_payload, invalidate_plant_tile_cache,
    persist_strip_qc_diagnostics_to_redis, record_strip_qc_diagnostics_from_payload,
};
use crate::config::{PUBSUB_CAMPAIGN_EVENTS, PUBSUB_ORTHO_EVENTS};
use crate::state::{CachedMvtTile, CampaignStripQcDiagnostics};

/// Tác vụ nền (Background Task) lắng nghe Redis Pub/Sub `pubsub:solargis:campaign_events`.
/// Mỗi khi Python Worker ghi kết quả vào PostGIS và bắn sự kiện xong dải bay:
/// 1. Tự động xóa cache Vector Tiles cũ (để F5 tải lại trang luôn thấy trạng thái mới từ Trigger).
/// 2. Phát sự kiện JSON tức thì qua kênh `broadcast::Sender` tới mọi trình duyệt đang mở SSE (< 100 ms).
pub(crate) async fn spawn_redis_pubsub_bridge(
    redis_client: redis::Client,
    event_tx: broadcast::Sender<String>,
    tile_cache: Arc<RwLock<HashMap<String, CachedMvtTile>>>,
    campaign_qc_diagnostics: Arc<RwLock<HashMap<Uuid, CampaignStripQcDiagnostics>>>,
) {
    loop {
        match redis_client.get_async_pubsub().await {
            Ok(mut pubsub) => {
                if let Err(e) = pubsub
                    .subscribe(&[PUBSUB_CAMPAIGN_EVENTS, PUBSUB_ORTHO_EVENTS])
                    .await
                {
                    tracing::error!(
                        "Không thể SUBSCRIBE kênh Redis ({}, {}): {}",
                        PUBSUB_CAMPAIGN_EVENTS,
                        PUBSUB_ORTHO_EVENTS,
                        e
                    );
                    tokio::time::sleep(Duration::from_secs(3)).await;
                    continue;
                }
                tracing::info!(
                    "Redis Pub/Sub bridge đang lắng nghe kênh '{}' & '{}'",
                    PUBSUB_CAMPAIGN_EVENTS,
                    PUBSUB_ORTHO_EVENTS
                );

                let mut msg_stream = pubsub.on_message();
                while let Some(msg) = msg_stream.next().await {
                    if let Ok(payload) = msg.get_payload::<String>() {
                        // Xóa có chọn lọc cache Vector Tiles theo plant_id (tránh xóa sạch cache của các nhà máy khác)
                        let plant_id_opt = extract_plant_id_from_pubsub_payload(&payload);
                        invalidate_plant_tile_cache(&tile_cache, plant_id_opt);
                        if let Some((cid, diag)) =
                            record_strip_qc_diagnostics_from_payload(&campaign_qc_diagnostics, &payload)
                        {
                            persist_strip_qc_diagnostics_to_redis(&redis_client, cid, &diag).await;
                        }
                        let _ = event_tx.send(payload);
                    }
                }
                tracing::warn!("Luồng Redis Pub/Sub bị ngắt, kết nối lại sau 2s...");
            }
            Err(e) => {
                tracing::warn!("Chưa kết nối được Redis Pub/Sub ({}). Thử lại sau 3s...", e);
            }
        }
        tokio::time::sleep(Duration::from_secs(3)).await;
    }
}
