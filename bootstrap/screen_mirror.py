from abc import ABC, abstractmethod
import base64
from dataclasses import dataclass
import io
import os
import shlex
import subprocess
import threading
import uuid
from typing import Callable, Dict, List, Optional, Tuple


DEFAULT_MAX_B64_BYTES = 45_000  # Safely below protocol MAX_FRAME_SIZE (64 KB)


@dataclass
class FrameCaptureResult:
    ok: bool
    b64_jpeg: str = ""
    width: int = 0
    height: int = 0
    method: str = ""
    error: str = ""


class ScreenCaptureInterface(ABC):
    """Interface for one-time permission and adaptive screen frame capture."""

    @abstractmethod
    def request_permission(self, prompt_fn: Optional[Callable[[], bool]] = None) -> bool:
        pass

    @abstractmethod
    def stop_session(self) -> None:
        pass

    @abstractmethod
    def capture_frame(self) -> FrameCaptureResult:
        pass


class ScreenMirrorManager(ScreenCaptureInterface):
    """
    Thread-safe screen mirror manager with:
    1. One-time per-session permission (never loops on repeated frame requests).
    2. Multi-tier capture fallback:
       - Tier 1: Pillow ImageGrab (fast, smooth live FPS)
       - Tier 2: Windows PowerShell System.Drawing with adaptive resize + JPEG quality
       - Tier 3: Android screencap / Linux ImageMagick/scrot
    3. Adaptive downscaling & JPEG quality compression to guarantee Base64 <= 45 KB.
    """

    RESIZE_STEPS: Tuple[Tuple[int, int], ...] = (
        (960, 540),
        (720, 405),
        (512, 288),
        (384, 216),
    )
    QUALITY_STEPS: Tuple[int, ...] = (60, 45, 30, 20)

    def __init__(self, max_b64_bytes: int = DEFAULT_MAX_B64_BYTES):
        self.max_b64_bytes = max_b64_bytes
        self._lock = threading.Lock()
        self._permission: Optional[bool] = None  # None=unasked, True=approved, False=denied

    @property
    def is_approved(self) -> Optional[bool]:
        with self._lock:
            return self._permission

    def set_permission(self, approved: bool) -> None:
        with self._lock:
            self._permission = bool(approved)

    def request_permission(self, prompt_fn: Optional[Callable[[], bool]] = None) -> bool:
        with self._lock:
            if self._permission is not None:
                return self._permission
        approved = bool(prompt_fn()) if prompt_fn is not None else True
        with self._lock:
            if self._permission is None:
                self._permission = approved
            return self._permission

    def stop_session(self) -> None:
        with self._lock:
            self._permission = None

    def compress_pil_image(self, img) -> FrameCaptureResult:
        """Iteratively resize and compress a PIL Image so Base64 fits within max_b64_bytes."""
        rgb = img.convert("RGB")
        for max_w, max_h in self.RESIZE_STEPS:
            resized = rgb.copy()
            resized.thumbnail((max_w, max_h))
            for quality in self.QUALITY_STEPS:
                buf = io.BytesIO()
                resized.save(buf, format="JPEG", quality=quality, optimize=True)
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                if len(b64) <= self.max_b64_bytes:
                    return FrameCaptureResult(
                        ok=True,
                        b64_jpeg=b64,
                        width=resized.width,
                        height=resized.height,
                        method=f"pil_jpeg_q{quality}",
                    )
        return FrameCaptureResult(
            ok=False,
            method="pil_jpeg",
            error=f"Compressed frame still exceeds {self.max_b64_bytes} base64 bytes.",
        )

    def _capture_tier1_pillow(self) -> Optional[FrameCaptureResult]:
        try:
            from PIL import ImageGrab  # type: ignore

            img = ImageGrab.grab()
            return self.compress_pil_image(img)
        except Exception:
            return None

    def _capture_tier2_windows_ps(self) -> FrameCaptureResult:
        for max_w, quality in ((960, 45), (640, 30), (480, 22)):
            ps_code = (
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                "$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                "$src = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height); "
                "$g = [System.Drawing.Graphics]::FromImage($src); "
                "$g.CopyFromScreen(0,0,0,0,$src.Size); "
                f"$scale = [Math]::Min(1.0, {max_w} / [double]$bounds.Width); "
                "$tw = [Math]::Max(1, [int]($bounds.Width * $scale)); "
                "$th = [Math]::Max(1, [int]($bounds.Height * $scale)); "
                "$dst = New-Object System.Drawing.Bitmap($tw, $th); "
                "$g2 = [System.Drawing.Graphics]::FromImage($dst); "
                "$g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic; "
                "$g2.DrawImage($src, 0, 0, $tw, $th); "
                "$enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }; "
                "$ep = New-Object System.Drawing.Imaging.EncoderParameters(1); "
                f"$ep.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]{quality}); "
                "$ms = New-Object System.IO.MemoryStream; "
                "$dst.Save($ms, $enc, $ep); "
                "[Convert]::ToBase64String($ms.ToArray())"
            )
            try:
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_code],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                b64 = res.stdout.strip()
                if res.returncode == 0 and b64 and len(b64) <= self.max_b64_bytes:
                    return FrameCaptureResult(
                        ok=True,
                        b64_jpeg=b64,
                        width=max_w,
                        height=0,
                        method=f"powershell_q{quality}",
                    )
            except Exception as exc:
                return FrameCaptureResult(ok=False, method="powershell", error=str(exc))
        return FrameCaptureResult(
            ok=False,
            method="powershell",
            error=f"Windows screen frame exceeded {self.max_b64_bytes} base64 bytes.",
        )

    def _capture_tier3_unix(self) -> FrameCaptureResult:
        try:
            if os.path.exists("/system/bin/screencap"):
                res = subprocess.run(["/system/bin/screencap", "-p"], capture_output=True, timeout=10)
                raw = res.stdout
                method = "android_screencap"
            else:
                res = subprocess.run(
                    shlex.split("import -window root jpg:-"),
                    capture_output=True,
                    timeout=10,
                )
                raw = res.stdout
                method = "linux_import"

            if not raw:
                return FrameCaptureResult(ok=False, method=method, error="Empty capture output.")

            try:
                from PIL import Image  # type: ignore

                img = Image.open(io.BytesIO(raw))
                return self.compress_pil_image(img)
            except Exception:
                b64 = base64.b64encode(raw).decode("ascii")
                if len(b64) <= self.max_b64_bytes:
                    return FrameCaptureResult(ok=True, b64_jpeg=b64, method=method)
                return FrameCaptureResult(
                    ok=False,
                    method=method,
                    error=f"Frame size {len(b64)} exceeds limit {self.max_b64_bytes}.",
                )
        except Exception as exc:
            return FrameCaptureResult(ok=False, method="unix_capture", error=str(exc))

    def capture_frame(self) -> FrameCaptureResult:
        # Tier 1: Fast Pillow capture (works on Windows/macOS/X11)
        pil_res = self._capture_tier1_pillow()
        if pil_res is not None and pil_res.ok:
            return pil_res

        # Tier 2: Windows PowerShell adaptive JPEG fallback
        if os.name == "nt":
            return self._capture_tier2_windows_ps()

        # Tier 3: Android / Linux fallback
        return self._capture_tier3_unix()

    def capture_hd_frame(self, max_width: int = 1920, quality: int = 85) -> FrameCaptureResult:
        """Capture an HD JPEG frame using fast mss (Tier 0) -> PIL ImageGrab -> PowerShell."""
        try:
            from PIL import Image  # type: ignore
            img = None
            try:
                import mss  # type: ignore
                mss_cls = getattr(mss, "MSS", None) or mss.mss
                with mss_cls() as sct:
                    mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                    raw = sct.grab(mon)
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            except Exception:
                img = None

            if img is None:
                from PIL import ImageGrab  # type: ignore
                img = ImageGrab.grab().convert("RGB")

            if img.width > max_width:
                ratio = max_width / float(img.width)
                resample = getattr(getattr(Image, "Resampling", Image), "BILINEAR")
                img = img.resize((max_width, max(1, int(img.height * ratio))), resample)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return FrameCaptureResult(
                ok=True,
                b64_jpeg=b64,
                width=img.width,
                height=img.height,
                method=f"mss_hd_q{quality}",
            )
        except Exception:
            pass

        if os.name == "nt":
            ps_code = (
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                "$s = New-Object System.Drawing.Bitmap($b.Width, $b.Height); "
                "$g = [System.Drawing.Graphics]::FromImage($s); $g.CopyFromScreen(0,0,0,0,$s.Size); "
                f"$sc = [Math]::Min(1.0, {max_width} / [double]$b.Width); "
                "$tw = [Math]::Max(1, [int]($b.Width * $sc)); $th = [Math]::Max(1, [int]($b.Height * $sc)); "
                "$d = New-Object System.Drawing.Bitmap($tw, $th); "
                "$g2 = [System.Drawing.Graphics]::FromImage($d); $g2.DrawImage($s, 0, 0, $tw, $th); "
                "$enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }; "
                "$ep = New-Object System.Drawing.Imaging.EncoderParameters(1); "
                f"$ep.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]{quality}); "
                "$ms = New-Object System.IO.MemoryStream; $d.Save($ms, $enc, $ep); "
                "[Convert]::ToBase64String($ms.ToArray())"
            )
            try:
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_code],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                b64 = res.stdout.strip()
                if res.returncode == 0 and b64:
                    return FrameCaptureResult(
                        ok=True,
                        b64_jpeg=b64,
                        width=max_width,
                        height=0,
                        method=f"powershell_hd_q{quality}",
                    )
            except Exception:
                pass

        return self.capture_frame()

    @staticmethod
    def split_frame_chunks(
        frame: FrameCaptureResult,
        chunk_size: int = 36_000,
    ) -> List[Dict[str, object]]:
        """Split a large Base64 frame into <=36 KB chunks safe for 64 KB JSON frames."""
        b64 = frame.b64_jpeg
        if not b64:
            return []
        frame_id = uuid.uuid4().hex[:12]
        parts = [b64[i : i + chunk_size] for i in range(0, len(b64), chunk_size)]
        total = len(parts)
        return [
            {
                "frame_id": frame_id,
                "idx": idx,
                "total": total,
                "width": frame.width,
                "height": frame.height,
                "method": frame.method,
                "data": part,
            }
            for idx, part in enumerate(parts)
        ]
