#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
benchmark_week2_mvt_id_vs_promoteid.py
Đo thực nghiệm trực tiếp trên trình duyệt Chromium/Edge thật (qua Chrome DevTools Protocol - CDP):
So sánh chế độ khóa nguyên `mvt_id` (không `promoteId`) vs `promoteId: "module_id"` kiểu chuỗi
trên dữ liệu Vector Tiles thật của nhà máy Thuận Nam 19 (`TN19`, 36.739 tấm pin).

Yêu cầu:
- `solargis_backend` đang chạy tại `http://127.0.0.1:8080`
- `solargis_frontend` đang chạy tại `http://127.0.0.1` (cung cấp vendored `maplibre-gl.js` & `maplibre-gl.css`)
- Microsoft Edge hoặc Google Chrome đã cài đặt trên máy
- Gói Python `websockets`, `httpx`, `numpy`
"""

import argparse
import asyncio
import csv
import http.server
import json
import os
import posixpath
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import httpx
import numpy as np
import websockets

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8080").rstrip("/")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://127.0.0.1").rstrip("/")
OUT_JSON = Path("docs/report/module-3/metrics/week2_mvt_id_vs_promoteid_benchmark.json")
OUT_CSV = Path("docs/report/module-3/metrics/week2_mvt_id_vs_promoteid_benchmark.csv")

# Tọa độ trung tâm Thuận Nam 19 (EPSG:4326) — hiển thị mật độ cao tấm pin ở Z17.5–Z18.5
TN19_CENTER_LON = 108.8435
TN19_CENTER_LAT = 11.4255
BENCH_ZOOM = 16.5


def find_browser_exe() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise FileNotFoundError("Không tìm thấy Microsoft Edge hoặc Chrome/Chromium để chạy benchmark trình duyệt.")


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def fetch_tn19_setup() -> tuple[float, float, list[dict]]:
    with httpx.Client(timeout=10.0) as client:
        r_plants = client.get(f"{BACKEND_URL}/api/plants")
        r_plants.raise_for_status()
        plants_raw = r_plants.json()
        plants = plants_raw.get("plants", []) if isinstance(plants_raw, dict) else plants_raw
        lon, lat = TN19_CENTER_LON, TN19_CENTER_LAT
        for p in plants:
            if isinstance(p, dict) and str(p.get("plant_code", "")).upper() == "TN19":
                if p.get("center_lon") is not None and p.get("center_lat") is not None:
                    lon = float(p["center_lon"])
                    lat = float(p["center_lat"])
                break

        r_faults = client.get(f"{BACKEND_URL}/api/plants/TN19/sample_fault_mvt_ids")
        r_faults.raise_for_status()
        faults = r_faults.json().get("faults", [])
        if not faults:
            raise RuntimeError("API /api/plants/TN19/sample_fault_mvt_ids trả về danh sách rỗng.")
        return lon, lat, faults


def build_benchmark_html(center_lon: float, center_lat: float, faults: list[dict]) -> str:
    faults_json = json.dumps(faults)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>SolarGIS MVT ID vs promoteId Benchmark</title>
  <link rel="stylesheet" href="/vendor/maplibre-gl.css" />
  <script src="/vendor/maplibre-gl.js"></script>
  <style>
    html, body, #map {{ margin: 0; padding: 0; width: 1280px; height: 720px; background: #090d16; overflow: hidden; }}
  </style>
</head>
<body>
<div id="map"></div>
<script>
const ORIGIN = window.location.origin;
const CENTER = [{center_lon}, {center_lat}];
const ZOOM = {BENCH_ZOOM};
const FAULTS = {faults_json};

function nextFrames(n = 2) {{
  return new Promise(resolve => {{
    let count = 0;
    function step() {{
      count++;
      if (count >= n) resolve();
      else requestAnimationFrame(step);
    }}
    requestAnimationFrame(step);
  }});
}}

function waitIdle(map, timeoutMs = 15000) {{
  return new Promise(resolve => {{
    let done = false;
    const timer = setTimeout(() => {{
      if (!done) {{ done = true; resolve('timeout'); }}
    }}, timeoutMs);
    map.once('idle', () => {{
      if (!done) {{ done = true; clearTimeout(timer); resolve('idle'); }}
    }});
  }});
}}

function getWebGLRenderer(map) {{
  try {{
    const gl = map.getCanvas().getContext('webgl2') || map.getCanvas().getContext('webgl');
    if (!gl) return 'unknown';
    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    return dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  }} catch (e) {{
    return String(e);
  }}
}}

async function runMode(mode) {{
  const usePromoteId = mode === 'promoteId_string';
  const sourceDef = {{
    type: 'vector',
    tiles: [ORIGIN + '/api/tiles/TN19/{{z}}/{{x}}/{{y}}.mvt'],
    minzoom: 14,
    maxzoom: 22,
  }};
  if (usePromoteId) {{
    sourceDef.promoteId = 'module_id';
  }}

  const mapErrors = [];
  let tilesLoaded = 0;

  const map = new maplibregl.Map({{
    container: 'map',
    style: {{
      version: 8,
      sources: {{ 'solargis-mvt': sourceDef }},
      layers: [
        {{ id: 'bg', type: 'background', paint: {{ 'background-color': '#090d16' }} }},
        {{
          id: 'modules-fill',
          type: 'fill',
          source: 'solargis-mvt',
          'source-layer': 'solar_modules_layer',
          paint: {{
            'fill-color': [
              'match',
              ['coalesce', ['feature-state', 'coa_class'], ['get', 'current_coa_class'], 1],
              3, '#f43f5e',
              2, '#f59e0b',
              '#10b981'
            ],
            'fill-opacity': 0.8
          }}
        }}
      ]
    }},
    center: CENTER,
    zoom: ZOOM,
    minZoom: 12,
    maxZoom: 22,
    antialias: false
  }});

  map.on('error', (e) => {{
    if (e && e.error && e.error.message) mapErrors.push(e.error.message);
  }});
  map.on('sourcedata', (e) => {{
    if (e.sourceId === 'solargis-mvt' && e.isSourceLoaded && e.tile && e.tile.state === 'loaded') {{
      tilesLoaded++;
    }}
  }});

  await new Promise(resolve => map.once('load', resolve));
  const idleState = await waitIdle(map);
  await nextFrames(5);

  const renderer = getWebGLRenderer(map);
  const renderedFeatures = map.queryRenderedFeatures({{ layers: ['modules-fill'] }});
  const renderedCount = renderedFeatures.length;

  // Đo 30 lượt setFeatureState (removeFeatureState + áp 120 fault items)
  const setTimesMs = [];
  for (let iter = 0; iter < 30; iter++) {{
    map.removeFeatureState({{ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' }});
    const t0 = performance.now();
    for (let i = 0; i < FAULTS.length; i++) {{
      const f = FAULTS[i];
      const fid = usePromoteId ? f.module_id : f.mvt_id;
      map.setFeatureState(
        {{ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer', id: fid }},
        {{ coa_class: (i % 2 === 0) ? 3 : 2, fault_class: f.fault_class, om_priority: f.om_priority }}
      );
    }}
    const dt = performance.now() - t0;
    setTimesMs.push(dt);
    await nextFrames(1);
  }}

  // Đo thêm 10 lượt kèm 1 frame repaint (render sync)
  const setPlusFrameMs = [];
  for (let iter = 0; iter < 10; iter++) {{
    map.removeFeatureState({{ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer' }});
    const t0 = performance.now();
    for (let i = 0; i < FAULTS.length; i++) {{
      const f = FAULTS[i];
      const fid = usePromoteId ? f.module_id : f.mvt_id;
      map.setFeatureState(
        {{ source: 'solargis-mvt', sourceLayer: 'solar_modules_layer', id: fid }},
        {{ coa_class: (iter % 2 === 0) ? 3 : 2 }}
      );
    }}
    await nextFrames(1);
    setPlusFrameMs.push(performance.now() - t0);
  }}

  // Đo FPS thực tế trong 5 giây pan/zoom liên tục
  const frameDeltas = [];
  let lastT = performance.now();
  const animStart = lastT;
  const animDurationMs = 5000;
  await new Promise(resolve => {{
    function tick(now) {{
      const elapsed = now - animStart;
      frameDeltas.push(now - lastT);
      lastT = now;
      if (elapsed >= animDurationMs) {{
        resolve();
        return;
      }}
      const phase = elapsed / animDurationMs;
      const dLon = Math.sin(phase * Math.PI * 2) * 0.0018;
      const dLat = Math.cos(phase * Math.PI * 2) * 0.0009;
      const z = ZOOM + Math.sin(phase * Math.PI * 2) * 0.6;
      map.jumpTo({{ center: [CENTER[0] + dLon, CENTER[1] + dLat], zoom: z }});
      requestAnimationFrame(tick);
    }}
    requestAnimationFrame(tick);
  }});

  map.remove();
  // Bỏ frame đầu tiên (thường lệch do khởi động)
  const validDeltas = frameDeltas.slice(1).filter(d => d > 0);
  return {{
    mode,
    use_promote_id: usePromoteId,
    idle_state: idleState,
    webgl_renderer: renderer,
    maplibre_version: (typeof maplibregl.getVersion === 'function') ? maplibregl.getVersion() : (maplibregl.version || 'unknown'),
    rendered_features_at_load: renderedCount,
    tiles_loaded_events: tilesLoaded,
    map_errors_count: mapErrors.length,
    map_errors_sample: mapErrors.slice(0, 3),
    fault_count: FAULTS.length,
    set_feature_state_iterations: setTimesMs.length,
    set_feature_state_ms: setTimesMs,
    set_plus_frame_ms: setPlusFrameMs,
    frame_deltas_ms: validDeltas
  }};
}}

window.__runBench = async function() {{
  const resA = await runMode('mvt_id_integer');
  await new Promise(r => setTimeout(r, 300));
  const resB = await runMode('promoteId_string');
  return {{ mvt_id_integer: resA, promoteId_string: resB }};
}};
</script>
</body>
</html>
"""


def summarize_mode(raw: dict) -> dict:
    s = np.asarray(raw["set_feature_state_ms"], dtype=np.float64)
    sf = np.asarray(raw["set_plus_frame_ms"], dtype=np.float64)
    fd = np.asarray(raw["frame_deltas_ms"], dtype=np.float64)
    fps = 1000.0 / fd
    return {
        "mode": raw["mode"],
        "use_promote_id": raw["use_promote_id"],
        "idle_state": raw["idle_state"],
        "webgl_renderer": raw["webgl_renderer"],
        "maplibre_version": raw["maplibre_version"],
        "rendered_features_at_load": raw["rendered_features_at_load"],
        "tiles_loaded_events": raw.get("tiles_loaded_events", 0),
        "map_errors_count": raw.get("map_errors_count", 0),
        "fault_count": raw["fault_count"],
        "set_feature_state_iterations": len(s),
        "set_feature_state_avg_ms": round(float(np.mean(s)), 3),
        "set_feature_state_p50_ms": round(float(np.percentile(s, 50)), 3),
        "set_feature_state_p95_ms": round(float(np.percentile(s, 95)), 3),
        "set_feature_state_min_ms": round(float(np.min(s)), 3),
        "set_feature_state_max_ms": round(float(np.max(s)), 3),
        "set_plus_frame_avg_ms": round(float(np.mean(sf)), 3),
        "set_plus_frame_p95_ms": round(float(np.percentile(sf, 95)), 3),
        "pan_zoom_frames": len(fd),
        "avg_fps": round(float(np.mean(fps)), 2),
        "median_fps": round(float(np.median(fps)), 2),
        "p5_low_fps": round(float(np.percentile(fps, 5)), 2),
        "frame_time_p50_ms": round(float(np.percentile(fd, 50)), 2),
        "frame_time_p95_ms": round(float(np.percentile(fd, 95)), 2),
    }


_SAFE_PROXY_PATH_RE = re.compile(r"^/[A-Za-z0-9._/\-]+$")


def _build_safe_upstream_url(base_url: str, raw_path: str, prefix: str) -> str | None:
    """Validate and normalize a relative proxy path before building an upstream URL."""
    if not raw_path or "\x00" in raw_path or "\\" in raw_path:
        return None
    parsed = urlsplit(raw_path)
    if parsed.scheme or parsed.netloc or parsed.fragment:
        return None
    decoded_path = unquote(parsed.path)
    if "\\" in decoded_path or "\x00" in decoded_path or any(ord(ch) < 32 for ch in decoded_path):
        return None
    segments = decoded_path.split("/")
    if any(seg == ".." for seg in segments):
        return None
    norm_path = posixpath.normpath(decoded_path)
    if not norm_path.startswith(prefix) or not _SAFE_PROXY_PATH_RE.fullmatch(norm_path):
        return None

    safe_query = urlencode(parse_qsl(parsed.query, keep_blank_values=True), doseq=True)
    base_parsed = urlsplit(base_url)
    upstream = urlunsplit((base_parsed.scheme, base_parsed.netloc, norm_path, safe_query, ""))
    up_parsed = urlsplit(upstream)
    if up_parsed.scheme != base_parsed.scheme or up_parsed.netloc != base_parsed.netloc:
        return None
    return upstream


def _proxy_get(handler: http.server.SimpleHTTPRequestHandler, base_url: str, prefix: str) -> None:
    upstream = _build_safe_upstream_url(base_url, handler.path, prefix)
    if upstream is None:
        handler.send_response(400)
        handler.end_headers()
        handler.wfile.write(b"Invalid proxy path")
        return
    try:
        with httpx.Client(timeout=15.0, follow_redirects=False) as client:
            r = client.get(upstream)
        handler.send_response(r.status_code)
        handler.send_header("Content-Type", r.headers.get("content-type", "application/octet-stream"))
        handler.send_header("Content-Length", str(len(r.content)))
        handler.end_headers()
        handler.wfile.write(r.content)
    except Exception as exc:
        try:
            handler.send_response(502)
            handler.end_headers()
            handler.wfile.write(str(exc).encode("utf-8"))
        except OSError:
            pass


def _make_proxy_handler(tmpdir: Path) -> type[http.server.SimpleHTTPRequestHandler]:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(tmpdir), **kwargs)

        def do_GET(self):
            if self.path.startswith("/api/"):
                _proxy_get(self, BACKEND_URL, "/api/")
                return
            if self.path.startswith("/vendor/"):
                _proxy_get(self, FRONTEND_URL, "/vendor/")
                return
            super().do_GET()

        def log_message(self, format, *args):
            # Intentionally suppress per-request HTTP access logs during headless CDP benchmarks.
            pass

    return QuietHandler


def _build_gl_flags(use_gpu: bool) -> list[str]:
    if use_gpu:
        return [
            "--use-gl=angle",
            "--use-angle=d3d11",
            "--enable-gpu-rasterization",
            "--ignore-gpu-blocklist",
        ]
    return [
        "--use-gl=angle",
        "--use-angle=swiftshader-webgl",
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
    ]


def _find_page_ws_url(targets: list[dict]) -> str | None:
    for t in targets:
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
            return t["webSocketDebuggerUrl"]
    return None


async def _discover_cdp_ws_url(cdp_port: int) -> str:
    for _ in range(30):
        try:
            with httpx.Client(timeout=2.0) as client:
                targets = client.get(f"http://127.0.0.1:{cdp_port}/json").json()
            ws_url = _find_page_ws_url(targets)
            if ws_url:
                return ws_url
        except Exception:
            await asyncio.sleep(0.3)
    raise RuntimeError("Không kết nối được CDP WebSocket của trình duyệt.")


async def _cdp_send(ws, state: dict[str, int], method: str, params: dict | None = None) -> dict:
    state["msg_id"] += 1
    cid = state["msg_id"]
    payload = {"id": cid, "method": method, "params": params or {}}
    await ws.send(json.dumps(payload))
    while True:
        data = json.loads(await ws.recv())
        if data.get("id") != cid:
            continue
        if "error" in data:
            raise RuntimeError(f"CDP {method} error: {data['error']}")
        return data.get("result", {})


async def _wait_for_bench_ready(ws, state: dict[str, int]) -> None:
    for _ in range(50):
        r = await _cdp_send(
            ws,
            state,
            "Runtime.evaluate",
            {"expression": "typeof window.__runBench === 'function'", "returnByValue": True},
        )
        if r.get("result", {}).get("value") is True:
            return
        await asyncio.sleep(0.2)


async def run_cdp_benchmark(page_url: str, cdp_port: int) -> dict:
    ws_url = await _discover_cdp_ws_url(cdp_port)
    async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
        state = {"msg_id": 0}
        await _cdp_send(ws, state, "Page.enable")
        await _cdp_send(ws, state, "Runtime.enable")
        await _cdp_send(ws, state, "Page.navigate", {"url": page_url})
        await _wait_for_bench_ready(ws, state)

        result = await _cdp_send(
            ws,
            state,
            "Runtime.evaluate",
            {
                "expression": "window.__runBench()",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        if "exceptionDetails" in result:
            raise RuntimeError(f"Browser JS exception: {result['exceptionDetails']}")
        return result["result"]["value"]


def main():
    parser = argparse.ArgumentParser(description="Benchmark mvt_id vs promoteId trên Chromium/Edge qua CDP")
    parser.add_argument(
        "--gpu",
        action="store_true",
        help="Dùng GPU phần cứng thật (ANGLE D3D11 trên Windows) và lưu ra tệp *_gpu.json/.csv riêng.",
    )
    args = parser.parse_args()

    out_json = OUT_JSON.with_name(OUT_JSON.stem + "_gpu.json") if args.gpu else OUT_JSON
    out_csv = OUT_CSV.with_name(OUT_CSV.stem + "_gpu.csv") if args.gpu else OUT_CSV

    browser_exe = find_browser_exe()
    lon, lat, faults = fetch_tn19_setup()
    print(f"Browser: {browser_exe} | mode={'HARDWARE_GPU_D3D11' if args.gpu else 'SWIFTSHADER'}")
    print(f"TN19 center: ({lon}, {lat}), faults loaded: {len(faults)}")

    tmpdir = Path(tempfile.mkdtemp(prefix="solargis_cdp_"))
    html_file = tmpdir / "bench.html"
    html_file.write_text(build_benchmark_html(lon, lat, faults), encoding="utf-8")

    http_port = find_free_port()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", http_port), _make_proxy_handler(tmpdir))
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    cdp_port = find_free_port()
    user_data_dir = tmpdir / "profile"
    user_data_dir.mkdir(exist_ok=True)
    gl_flags = _build_gl_flags(args.gpu)

    proc = subprocess.Popen(
        [
            browser_exe,
            "--headless=new",
            "--disable-gpu-sandbox",
            "--enable-webgl",
            *gl_flags,
            "--window-size=1280,720",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_data_dir}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        raw = asyncio.run(run_cdp_benchmark(f"http://127.0.0.1:{http_port}/bench.html", cdp_port))
        sum_int = summarize_mode(raw["mvt_id_integer"])
        sum_str = summarize_mode(raw["promoteId_string"])

        speedup_api = round(sum_str["set_feature_state_avg_ms"] / max(sum_int["set_feature_state_avg_ms"], 1e-6), 2)
        speedup_frame = round(sum_str["set_plus_frame_avg_ms"] / max(sum_int["set_plus_frame_avg_ms"], 1e-6), 2)

        payload = {
            "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "browser_executable": Path(browser_exe).name,
            "viewport": "1280x720",
            "plant_code": "TN19",
            "center_lon_lat": [lon, lat],
            "zoom": BENCH_ZOOM,
            "render_backend": "HARDWARE_GPU_D3D11" if args.gpu else "SWIFTSHADER_SOFTWARE",
            "note": (
                "Đo bằng headless Chromium/Edge qua CDP (ANGLE D3D11 — GPU phần cứng thật). "
                "Thời gian setFeatureState (API-only) và set_plus_frame_ms đo trên 120 bản ghi lỗi thật của TN19."
                if args.gpu
                else "Đo bằng headless Chromium/Edge qua CDP (SwiftShader WebGL phần mềm). "
                "Thời gian setFeatureState (API-only) và set_plus_frame_ms đo trên 120 bản ghi lỗi thật của TN19; "
                "FPS dưới SwiftShader thấp hơn GPU phần cứng thật."
            ),
            "speedup_promoteid_over_mvt_id_api": speedup_api,
            "speedup_promoteid_over_mvt_id_with_frame": speedup_frame,
            "results": [sum_int, sum_str],
        }

        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(sum_int.keys()))
            writer.writeheader()
            writer.writerow(sum_int)
            writer.writerow(sum_str)

        print(json.dumps(payload, indent=2, ensure_ascii=False))
        print(f"SAVED: {out_json} and {out_csv}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.shutdown()
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
