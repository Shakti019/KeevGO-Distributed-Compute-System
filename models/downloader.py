"""
SHAC Distributed Swarm - Model Downloader Worker
PyQt6 background worker for downloading open-source GGUF model weights.
"""

import os
import time
from typing import Optional
import requests
try:
    from PyQt6.QtCore import QThread, pyqtSignal
except ImportError:
    try:
        from PyQt5.QtCore import QThread, pyqtSignal
    except ImportError:
        import threading

        class QThread(threading.Thread):
            def __init__(self, parent=None):
                super().__init__(daemon=True)

        def pyqtSignal(*_args, **_kwargs):  # type: ignore
            return None
from models.catalog import ModelInfo


class ModelDownloadWorker(QThread):
    """
    Background worker thread to download model weights without blocking UI.
    Emits signals:
      - progress(model_id, percent, downloaded_mb, total_mb, speed_str)
      - finished(model_id, success, error_message, file_path)
    """
    progress = pyqtSignal(str, float, float, float, str)
    finished = pyqtSignal(str, bool, str, str)

    def __init__(self, model: ModelInfo, target_folder: str):
        super().__init__()
        self.model = model
        self.target_folder = target_folder
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        os.makedirs(self.target_folder, exist_ok=True)
        target_path = os.path.join(self.target_folder, self.model.filename)
        temp_path = target_path + ".download"

        try:
            # Check existing file
            if os.path.exists(target_path) and os.path.getsize(target_path) > 10 * 1024 * 1024:
                size_mb = os.path.getsize(target_path) / (1024 * 1024)
                self.progress.emit(self.model.id, 100.0, size_mb, size_mb, "Completed")
                self.finished.emit(self.model.id, True, "Already downloaded", target_path)
                return

            if not self.model.download_url:
                self.finished.emit(self.model.id, False, "No download URL configured for this custom model.", "")
                return

            headers = {
                "User-Agent": "SHAC-SwarmControl/1.0 (Windows NT 10.0; Win64; x64)"
            }

            response = requests.get(
                self.model.download_url,
                stream=True,
                headers=headers,
                timeout=(10, 30),
                allow_redirects=True
            )
            response.raise_for_status()

            total_bytes = int(response.headers.get("content-length", self.model.size_bytes))
            downloaded_bytes = 0
            chunk_size = 1024 * 512  # 512 KB chunks

            start_time = time.time()
            last_speed_update = start_time
            bytes_since_update = 0
            speed_str = "Connecting..."

            with open(temp_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=chunk_size):
                    if self._is_cancelled:
                        response.close()
                        if os.path.exists(temp_path):
                            try:
                                os.remove(temp_path)
                            except OSError:
                                pass
                        self.finished.emit(self.model.id, False, "Download cancelled", "")
                        return

                    if chunk:
                        f.write(chunk)
                        downloaded_bytes += len(chunk)
                        bytes_since_update += len(chunk)

                        now = time.time()
                        if now - last_speed_update >= 0.5:
                            duration = now - last_speed_update
                            speed_bps = bytes_since_update / duration
                            speed_mbps = speed_bps / (1024 * 1024)
                            speed_str = f"{speed_mbps:.1f} MB/s"
                            last_speed_update = now
                            bytes_since_update = 0

                            percent = (downloaded_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0
                            dl_mb = downloaded_bytes / (1024 * 1024)
                            tot_mb = total_bytes / (1024 * 1024)

                            self.progress.emit(self.model.id, percent, dl_mb, tot_mb, speed_str)

            if os.path.exists(temp_path):
                if os.path.exists(target_path):
                    os.remove(target_path)
                os.rename(temp_path, target_path)

            final_mb = downloaded_bytes / (1024 * 1024)
            self.progress.emit(self.model.id, 100.0, final_mb, final_mb, "100%")
            self.finished.emit(self.model.id, True, "", target_path)

        except Exception as e:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            self.finished.emit(self.model.id, False, str(e), "")
