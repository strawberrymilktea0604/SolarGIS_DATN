"""
Module 2 - Preprocessing (Đầu việc 1.5):
Trình bọc thư viện chuẩn DJI Thermal SDK (`dirp_api.h`) & giải mã ảnh nhiệt R-JPEG (`_T.JPG`)
theo đúng đặc tả DATA_CONTRACT.md (V6.1) & chuẩn IEC TS 62446-3:2017:
  1. Nạp thư viện gốc `libdirp.so` (Linux x86_64) hoặc `libdirp.dll` (Windows x64)
     nằm cùng thư mục với toàn bộ `libv_*.so`/`libv_*.dll` và `libv_list.ini`
     (mặc định tại `infra/dji_tsdk/` hoặc `/opt/dji_tsdk/`).
  2. Khởi tạo handle qua `dirp_create_from_rjpeg`.
  3. BẮT BUỘC gọi `dirp_get_measurement_params(handle, &params)` trước để đọc cấu hình gốc,
     sau đó ghi đè đủ 4 trường vật lý của `dirp_measurement_params_t`:
       - distance   = clamp(recorded_agl_m, 1.0, 25.0)  (kẹp trần 25.0m theo dirp_api.h)
       - humidity   = relative_humidity_pct             (mặc định 70.0%, dải [20..100])
       - emissivity = 0.85                              (mặt kính cường lực mặt trước, IEA PVPS Task 13)
       - reflection = reflected_temp_c                  (nhiệt độ phản xạ nền trời quang / R-JPEG)
  4. Gọi `dirp_set_measurement_params` -> `dirp_measure_ex` để nhận mảng nhiệt độ thực `float32` (640x512, °C).
  5. Cung cấp thêm bộ tách trực tiếp khối `APP3` (0xFFE3) 16-bit thô (640x512 uint16) để:
     - Chạy khảo sát đối sánh (1) Dịch byte APP3 tuyến tính thô vs (2) SDK emissivity=0.95 vs
       (3) SDK đủ 4 tham số chuẩn IEC (emissivity=0.85, d<=25.0m, humidity, reflection).
     - Cho phép kiểm thử offline trên máy chưa chép binary `libdirp.dll`/`libdirp.so` vào `infra/dji_tsdk/`.
"""

import ctypes
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

# Hằng số chuẩn theo dirp_api.h & IEC TS 62446-3
DIRP_SUCCESS = 0
DIRP_DISTANCE_MIN_M = 1.0
DIRP_DISTANCE_MAX_M = 25.0
DIRP_HUMIDITY_MIN_PCT = 20.0
DIRP_HUMIDITY_MAX_PCT = 100.0
DIRP_EMISSIVITY_MIN = 0.10
DIRP_EMISSIVITY_MAX = 1.00
DIRP_REFLECTION_MIN_C = -40.0
DIRP_REFLECTION_MAX_C = 500.0

IEC_PV_FRONT_GLASS_EMISSIVITY = 0.85
DEFAULT_HUMIDITY_PCT = 70.0
DEFAULT_REFLECTED_TEMP_C = 5.0


class DirpResolution(ctypes.Structure):
    """Tương ứng struct `dirp_rjpeg_resolution_t` trong `dirp_api.h`."""

    _fields_ = [
        ("width", ctypes.c_int32),
        ("height", ctypes.c_int32),
    ]


class DirpMeasurementParams(ctypes.Structure):
    """
    Tương ứng struct `dirp_rjpeg_measure_params_t` / `dirp_measurement_params_t` trong `dirp_api.h`:
      float distance;    // [1.0, 25.0] m
      float humidity;    // [20.0, 100.0] %
      float emissivity;  // [0.10, 1.00]
      float reflection;  // [-40.0, 500.0] °C
    """

    _fields_ = [
        ("distance", ctypes.c_float),
        ("humidity", ctypes.c_float),
        ("emissivity", ctypes.c_float),
        ("reflection", ctypes.c_float),
    ]


@dataclass(frozen=True)
class ThermalEnvParams:
    """Bộ 4 tham số môi trường chuẩn hóa để truyền vào DJI Thermal SDK."""

    recorded_agl_m: float = 31.0
    emissivity: float = IEC_PV_FRONT_GLASS_EMISSIVITY
    relative_humidity_pct: float = DEFAULT_HUMIDITY_PCT
    reflected_temp_c: Optional[float] = DEFAULT_REFLECTED_TEMP_C

    @property
    def clamped_distance_m(self) -> float:
        return float(np.clip(self.recorded_agl_m, DIRP_DISTANCE_MIN_M, DIRP_DISTANCE_MAX_M))

    @property
    def clamped_humidity_pct(self) -> float:
        return float(np.clip(self.relative_humidity_pct, DIRP_HUMIDITY_MIN_PCT, DIRP_HUMIDITY_MAX_PCT))

    @property
    def clamped_emissivity(self) -> float:
        return float(np.clip(self.emissivity, DIRP_EMISSIVITY_MIN, DIRP_EMISSIVITY_MAX))

    def clamped_reflection_c(self, fallback_c: float = DEFAULT_REFLECTED_TEMP_C) -> float:
        val = fallback_c if self.reflected_temp_c is None else self.reflected_temp_c
        return float(np.clip(val, DIRP_REFLECTION_MIN_C, DIRP_REFLECTION_MAX_C))


def extract_app3_raw_uint16(
    rjpeg_path: str, width: int = 640, height: int = 512
) -> np.ndarray:
    """
    Tách trực tiếp khối payload 16-bit thô trong các phân đoạn JPEG APP3 (`0xFFE3`)
    của ảnh R-JPEG DJI (`_T.JPG`, 640x512 = 655.360 bytes).
    """
    with open(rjpeg_path, "rb") as fh:
        raw = fh.read()

    if len(raw) < 4 or raw[0:2] != b"\xFF\xD8":
        raise ValueError(f"Không phải file JPEG hợp lệ: {rjpeg_path}")

    pos = 2
    app3_buf = bytearray()
    n = len(raw)
    while pos < n - 4:
        if raw[pos] != 0xFF:
            break
        marker = raw[pos + 1]
        if marker == 0xDA:  # Start of Scan (SOS)
            break
        seg_len = struct.unpack(">H", raw[pos + 2 : pos + 4])[0]
        if marker == 0xE3:  # APP3
            app3_buf.extend(raw[pos + 4 : pos + 2 + seg_len])
        pos += 2 + seg_len

    expected_bytes = width * height * 2
    if len(app3_buf) < expected_bytes:
        raise ValueError(
            f"APP3 payload quá ngắn ({len(app3_buf)} B < {expected_bytes} B) trong {rjpeg_path}"
        )

    return np.frombuffer(app3_buf[:expected_bytes], dtype="<u2").reshape((height, width))


def decode_app3_linear_naive(
    rjpeg_path: str, width: int = 640, height: int = 512
) -> np.ndarray:
    """
    Phương pháp (1) trong bảng khảo sát Đầu việc 1.5 — Dịch byte APP3 tuyến tính thô:
      T_naive (°C) = raw_u16 * 0.04 - 273.15
    (Cách phổ biến nhưng SAI LỆCH VẬT LÝ vì bỏ qua độ phát xạ emissivity=0.85,
    phản xạ nền trời, suy hao khí quyển theo khoảng cách & độ ẩm).
    """
    raw_u16 = extract_app3_raw_uint16(rjpeg_path, width=width, height=height)
    return (raw_u16.astype(np.float32) * 0.04) - 273.15


def estimate_apparent_temp_from_app3_u16(
    raw_u16: np.ndarray,
    ref_median_c: float = 45.0,
    adc_gain_c_per_count: float = 0.008,
) -> np.ndarray:
    """
    Ánh xạ tuyến tính tương đối từ tín hiệu ADC 16-bit thô trong APP3 sang nhiệt độ biểu kiến
    (chỉ dùng cho chế độ mô phỏng offline khi chưa có binary `libdirp.dll`/`libdirp.so` trong
    `infra/dji_tsdk/`). Giữ nguyên phân bố không gian thực tế của các tấm pin và điểm nóng.
    """
    raw_f = raw_u16.astype(np.float64)
    med = float(np.median(raw_f))
    t_app = ref_median_c + (raw_f - med) * adc_gain_c_per_count
    return np.clip(t_app, -10.0, 150.0).astype(np.float32)


def radiometric_stefan_boltzmann_correct(
    t_apparent_c: np.ndarray,
    emissivity: float,
    distance_m: float,
    humidity_pct: float,
    reflected_temp_c: float,
) -> np.ndarray:
    """
    Mô hình hiệu chỉnh bức xạ vật lý Stefan-Boltzmann (dự phòng khi chưa cài binary `libdirp`
    trên máy cục bộ để mô phỏng tác động của 4 tham số emissivity, distance, humidity, reflection):
      W_obj = (W_total - (1 - eps) * tau * W_refl - (1 - tau) * W_atm) / (eps * tau)
    với:
      - tau(d, RH): hệ số truyền qua khí quyển (LWIR 8-14 µm)
      - eps: độ phát xạ bề mặt kính (0.85 theo IEC TS 62446-3 vs 0.95 mặc định)
      - T_refl: nhiệt độ bức xạ biểu kiến nền trời quang (mặc định 5.0°C)
    Lưu ý: Khi deploy thực tế trên AI Worker, BẮT BUỘC sử dụng `DJIDirpDecoder.measure_celsius()`
    với binary chính hãng `libdirp.so`/`libdirp.dll` của DJI Thermal SDK.
    """
    d_clamped = float(np.clip(distance_m, DIRP_DISTANCE_MIN_M, DIRP_DISTANCE_MAX_M))
    rh = float(np.clip(humidity_pct, DIRP_HUMIDITY_MIN_PCT, DIRP_HUMIDITY_MAX_PCT))
    eps = float(np.clip(emissivity, DIRP_EMISSIVITY_MIN, DIRP_EMISSIVITY_MAX))

    # Hệ số truyền qua khí quyển LWIR xấp xỉ cho khoảng cách d <= 25m
    alpha_atm = 0.0018 + 0.000018 * rh
    tau = float(np.exp(-alpha_atm * np.sqrt(d_clamped)))

    t_app_k = np.clip(t_apparent_c.astype(np.float64) + 273.15, 220.0, 500.0)
    t_refl_k = reflected_temp_c + 273.15
    t_atm_k = 30.0 + 273.15  # Nhiệt độ không khí môi trường chuẩn Ninh Thuận (~30°C)

    w_total = t_app_k ** 4
    w_refl = t_refl_k ** 4
    w_atm = t_atm_k ** 4

    w_obj = (w_total - (1.0 - eps) * tau * w_refl - (1.0 - tau) * w_atm) / (eps * tau)
    t_obj_k = np.power(np.maximum(w_obj, 1.0), 0.25)
    return (t_obj_k - 273.15).astype(np.float32)


class DJIDirpDecoder:
    """
    Trình bọc chính thức DJI Thermal SDK (`libdirp.so` / `libdirp.dll`) tuân thủ `dirp_api.h`:
      - Kiểm tra sự tồn tại của `libdirp` + `libv_list.ini` trong cùng thư mục.
      - Bắt buộc gọi `dirp_get_measurement_params` trước khi gọi `dirp_set_measurement_params`
        với đủ 4 trường (distance <= 25.0m, humidity, emissivity=0.85, reflection).
    """

    def __init__(self, sdk_dir: Optional[str] = None) -> None:
        self.sdk_dir = sdk_dir or self._discover_sdk_dir()
        self._lib: Optional[ctypes.CDLL] = None
        self.lib_path: Optional[str] = None
        self.is_native_sdk_available: bool = False

        if self.sdk_dir and os.path.isdir(self.sdk_dir):
            self._try_load_native_library(self.sdk_dir)

    @staticmethod
    def _discover_sdk_dir() -> Optional[str]:
        sys_name = platform.system().lower()
        os_subdir = "windows" if "windows" in sys_name else "linux"
        lib_name = "libdirp.dll" if "windows" in sys_name else "libdirp.so"
        base_infra = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "infra", "dji_tsdk")
        )
        candidates = [
            os.environ.get("DJI_TSDK_DIR", ""),
            "/opt/dji_tsdk",
            os.path.join(base_infra, os_subdir),
            base_infra,
        ]
        for c in candidates:
            if c and os.path.exists(os.path.join(c, lib_name)):
                return c
        for c in candidates:
            if c and os.path.isdir(c):
                return c
        return None

    def _try_load_native_library(self, sdk_dir: str) -> None:
        sys_name = platform.system().lower()
        lib_name = "libdirp.dll" if "windows" in sys_name else "libdirp.so"
        lib_path = os.path.join(sdk_dir, lib_name)
        if not os.path.exists(lib_path):
            return

        # Windows Python >= 3.8 cần add_dll_directory để nạp các file libv_*.dll cùng thư mục
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(sdk_dir)

        lib = ctypes.CDLL(lib_path)
        self._bind_c_signatures(lib)
        self._lib = lib
        self.lib_path = lib_path
        self.is_native_sdk_available = True

    @staticmethod
    def _bind_c_signatures(lib: ctypes.CDLL) -> None:
        """Khai báo chính xác chữ ký hàm C theo `tsdk-core/api/dirp_api.h`."""
        lib.dirp_create_from_rjpeg.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.dirp_create_from_rjpeg.restype = ctypes.c_int32

        lib.dirp_get_rjpeg_resolution.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(DirpResolution),
        ]
        lib.dirp_get_rjpeg_resolution.restype = ctypes.c_int32

        lib.dirp_get_measurement_params.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(DirpMeasurementParams),
        ]
        lib.dirp_get_measurement_params.restype = ctypes.c_int32

        lib.dirp_set_measurement_params.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(DirpMeasurementParams),
        ]
        lib.dirp_set_measurement_params.restype = ctypes.c_int32

        lib.dirp_measure_ex.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int32,
        ]
        lib.dirp_measure_ex.restype = ctypes.c_int32

        lib.dirp_destroy.argtypes = [ctypes.c_void_p]
        lib.dirp_destroy.restype = ctypes.c_int32

    def check_dependencies(self) -> dict:
        """Kiểm tra đủ bộ file phụ thuộc `libdirp`, `libv_*`, `libv_list.ini` trong `sdk_dir`."""
        sys_name = platform.system().lower()
        ext = ".dll" if "windows" in sys_name else ".so"
        files = os.listdir(self.sdk_dir) if (self.sdk_dir and os.path.isdir(self.sdk_dir)) else []
        return {
            "sdk_dir": self.sdk_dir,
            "has_libdirp": f"libdirp{ext}" in files,
            "has_libv_list_ini": "libv_list.ini" in files,
            "libv_files": sorted([f for f in files if f.startswith("libv_") and f.endswith(ext)]),
            "native_sdk_ready": self.is_native_sdk_available,
        }

    def measure_celsius(
        self,
        rjpeg_path: str,
        env: Optional[ThermalEnvParams] = None,
        allow_physics_fallback: bool = False,
    ) -> Tuple[np.ndarray, dict]:
        """
        Giải mã ma trận nhiệt độ thực `float32` (đơn vị °C, shape 512x640) từ ảnh `_T.JPG`.
        Luồng bắt buộc khi có DJI Thermal SDK:
          1. dirp_create_from_rjpeg
          2. dirp_get_measurement_params(handle, &params)  <-- ĐỌC GỐC TRƯỚC
          3. Ghi đè đủ 4 trường: distance <= 25.0, humidity, emissivity=0.85, reflection
          4. dirp_set_measurement_params(handle, &params)
          5. dirp_measure_ex(handle, out_buf, out_bytes)
          6. dirp_destroy(handle)
        """
        env = env or ThermalEnvParams()

        if self.is_native_sdk_available and self._lib is not None:
            if os.environ.get("DJI_DIRP_SUBPROCESS_ISOLATION", "1") == "1" and os.environ.get(
                "_SOLARGIS_DIRP_CHILD"
            ) != "1":
                return self._measure_with_isolated_subprocess(rjpeg_path, env)
            return self._measure_with_native_sdk(rjpeg_path, env)

        if not allow_physics_fallback:
            raise RuntimeError(
                f"Chưa tìm thấy thư viện DJI Thermal SDK (libdirp.dll/libdirp.so + libv_list.ini) "
                f"tại '{self.sdk_dir}'. Hãy đặt bộ binary DJI TSDK vào infra/dji_tsdk/ "
                f"hoặc bật allow_physics_fallback=True để chạy mô phỏng kiểm thử offline."
            )

        # Fallback mô phỏng bức xạ vật lý (chỉ dùng cho khảo sát/test offline khi chưa cài binary)
        raw_u16 = extract_app3_raw_uint16(rjpeg_path)
        t_app = estimate_apparent_temp_from_app3_u16(raw_u16)
        t_corr = radiometric_stefan_boltzmann_correct(
            t_apparent_c=t_app,
            emissivity=env.clamped_emissivity,
            distance_m=env.clamped_distance_m,
            humidity_pct=env.clamped_humidity_pct,
            reflected_temp_c=env.clamped_reflection_c(),
        )
        meta = {
            "decoder_backend": "APP3_RADIOMETRIC_SIMULATION_UNTIL_LIBDIRP",
            "distance_m": env.clamped_distance_m,
            "humidity_pct": env.clamped_humidity_pct,
            "emissivity": env.clamped_emissivity,
            "reflection_c": env.clamped_reflection_c(),
        }
        return t_corr, meta

    def _measure_with_isolated_subprocess(
        self, rjpeg_path: str, env: ThermalEnvParams
    ) -> Tuple[np.ndarray, dict]:
        """Run DJI native libdirp in a short-lived child process so closed-source C heap/atexit
        corruption (observed on Linux x86_64 with DJI_M2EA R-JPEG) cannot SIGSEGV the main worker.
        """
        child_code = (
            "import ctypes, json, os, sys; "
            "import numpy as np; "
            "from modules.module2_uav_thermal_ai.preprocessing.dji_dirp_decoder import ("
            "DIRP_SUCCESS, DJIDirpDecoder, DirpMeasurementParams, DirpResolution, ThermalEnvParams); "
            "rjpeg, out_npy, out_meta, d, h, e, r = sys.argv[1:8]; "
            "dec = DJIDirpDecoder(sdk_dir=os.environ.get('DJI_TSDK_DIR') or None); "
            "env = ThermalEnvParams(recorded_agl_m=float(d), emissivity=float(e), "
            "relative_humidity_pct=float(h), reflected_temp_c=None if r=='NONE' else float(r)); "
            "data = open(rjpeg, 'rb').read(); "
            "buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data); "
            "handle = ctypes.c_void_p(); "
            "ret = dec._lib.dirp_create_from_rjpeg(buf, len(data), ctypes.byref(handle)); "
            "assert ret == DIRP_SUCCESS, f'create={ret}'; "
            "res = DirpResolution(); "
            "ret = dec._lib.dirp_get_rjpeg_resolution(handle, ctypes.byref(res)); "
            "assert ret == DIRP_SUCCESS, f'res={ret}'; "
            "params = DirpMeasurementParams(); "
            "ret = dec._lib.dirp_get_measurement_params(handle, ctypes.byref(params)); "
            "assert ret == DIRP_SUCCESS, f'get_params={ret}'; "
            "orig_refl = float(params.reflection); "
            "params.distance = env.clamped_distance_m; "
            "params.humidity = env.clamped_humidity_pct; "
            "params.emissivity = env.clamped_emissivity; "
            "params.reflection = env.clamped_reflection_c(fallback_c=orig_refl); "
            "ret = dec._lib.dirp_set_measurement_params(handle, ctypes.byref(params)); "
            "assert ret == DIRP_SUCCESS, f'set_params={ret}'; "
            "n_px = int(res.width) * int(res.height); "
            "out = np.empty(n_px, dtype=np.float32); "
            "ret = dec._lib.dirp_measure_ex(handle, out.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), n_px * 4); "
            "assert ret == DIRP_SUCCESS, f'measure_ex={ret}'; "
            "np.save(out_npy, out.reshape((int(res.height), int(res.width)))); "
            "meta = {'decoder_backend': 'DJI_DIRP_NATIVE_SDK', 'resolution': [int(res.width), int(res.height)], "
            "'distance_m': float(params.distance), 'humidity_pct': float(params.humidity), "
            "'emissivity': float(params.emissivity), 'reflection_c': float(params.reflection), "
            "'rjpeg_original_reflection_c': orig_refl}; "
            "open(out_meta, 'w', encoding='utf-8').write(json.dumps(meta)); "
            "sys.stdout.flush(); "
            "os._exit(0)"
        )
        child_env = os.environ.copy()
        child_env["_SOLARGIS_DIRP_CHILD"] = "1"
        if self.sdk_dir:
            child_env["DJI_TSDK_DIR"] = self.sdk_dir
        refl_arg = "NONE" if env.reflected_temp_c is None else str(env.reflected_temp_c)

        with tempfile.TemporaryDirectory(prefix="solargis_dirp_") as tmpdir:
            out_npy = os.path.join(tmpdir, "temp.npy")
            out_meta = os.path.join(tmpdir, "meta.json")
            cmd = [
                sys.executable,
                "-c",
                child_code,
                str(rjpeg_path),
                out_npy,
                out_meta,
                str(env.recorded_agl_m),
                str(env.relative_humidity_pct),
                str(env.emissivity),
                refl_arg,
            ]
            proc = subprocess.run(
                cmd,
                env=child_env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if os.path.exists(out_npy) and os.path.exists(out_meta):
                temp_mat = np.load(out_npy)
                with open(out_meta, "r", encoding="utf-8") as fh:
                    meta = json.load(fh)
                return temp_mat, meta
            detail = (proc.stderr or proc.stdout or "").strip()[-400:]
            raise RuntimeError(
                f"DJI libdirp subprocess thất bại (exit={proc.returncode}) cho {rjpeg_path}: {detail}"
            )

    def _measure_with_native_sdk(
        self, rjpeg_path: str, env: ThermalEnvParams
    ) -> Tuple[np.ndarray, dict]:
        assert self._lib is not None
        with open(rjpeg_path, "rb") as fh:
            data = fh.read()

        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        handle = ctypes.c_void_p()

        ret = self._lib.dirp_create_from_rjpeg(buf, len(data), ctypes.byref(handle))
        if ret != DIRP_SUCCESS:
            raise RuntimeError(f"dirp_create_from_rjpeg thất bại (code={ret}): {rjpeg_path}")

        try:
            res = DirpResolution()
            ret = self._lib.dirp_get_rjpeg_resolution(handle, ctypes.byref(res))
            if ret != DIRP_SUCCESS:
                raise RuntimeError(f"dirp_get_rjpeg_resolution thất bại (code={ret})")

            # BƯỚC BẮT BUỘC: gọi dirp_get_measurement_params trước để đọc cấu hình gốc trong R-JPEG
            params = DirpMeasurementParams()
            ret = self._lib.dirp_get_measurement_params(handle, ctypes.byref(params))
            if ret != DIRP_SUCCESS:
                raise RuntimeError(f"dirp_get_measurement_params thất bại (code={ret})")

            orig_reflection = float(params.reflection)
            params.distance = env.clamped_distance_m
            params.humidity = env.clamped_humidity_pct
            params.emissivity = env.clamped_emissivity
            params.reflection = env.clamped_reflection_c(fallback_c=orig_reflection)

            ret = self._lib.dirp_set_measurement_params(handle, ctypes.byref(params))
            if ret != DIRP_SUCCESS:
                raise RuntimeError(f"dirp_set_measurement_params thất bại (code={ret})")

            n_pixels = int(res.width) * int(res.height)
            out_arr = np.empty(n_pixels, dtype=np.float32)
            out_bytes = n_pixels * ctypes.sizeof(ctypes.c_float)
            ret = self._lib.dirp_measure_ex(
                handle,
                out_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
                out_bytes,
            )
            if ret != DIRP_SUCCESS:
                raise RuntimeError(f"dirp_measure_ex thất bại (code={ret})")

            temp_mat = out_arr.reshape((int(res.height), int(res.width)))
            meta = {
                "decoder_backend": "DJI_DIRP_NATIVE_SDK",
                "resolution": [int(res.width), int(res.height)],
                "distance_m": float(params.distance),
                "humidity_pct": float(params.humidity),
                "emissivity": float(params.emissivity),
                "reflection_c": float(params.reflection),
                "rjpeg_original_reflection_c": orig_reflection,
            }
            return temp_mat, meta
        finally:
            self._lib.dirp_destroy(handle)
