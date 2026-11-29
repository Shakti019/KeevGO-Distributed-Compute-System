"""
SHAC Distributed Swarm - Model Inference Runner
High-performance GGUF execution via llama-cpp-python, API connectors,
and streaming token generation.
"""

import os
import json
import subprocess
import threading
import time
from typing import Dict, Any, Optional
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

# In-memory model cache
_LOADED_LLM_CACHE: Dict[str, Any] = {}


def get_or_load_llama_model(model_path: str, n_ctx: Optional[int] = None):
    """
    Loads and caches local GGUF model with hardware auto-tuning:
    1. Unloads inactive models & collects garbage.
    2. Physical CPU thread allocation.
    3. Auto-detects NVIDIA GPU offload (e.g. GTX 1650 4GB).
    4. Auto-scales context window to prevent memory thrashing.
    """
    global _LOADED_LLM_CACHE
    if model_path in _LOADED_LLM_CACHE:
        return _LOADED_LLM_CACHE[model_path]

    for old_path, old_llm in list(_LOADED_LLM_CACHE.items()):
        try:
            del old_llm
        except Exception:
            pass
    _LOADED_LLM_CACHE.clear()
    import gc
    gc.collect()

    try:
        import llama_cpp
        from llama_cpp import Llama
        import psutil

        norm_path = model_path.lower()
        is_7b_or_larger = ("7b" in norm_path or "8b" in norm_path)

        phys_cores = psutil.cpu_count(logical=False) or 4
        threads = max(2, min(5, phys_cores - 1))

        if n_ctx is None:
            n_ctx = 2048 if is_7b_or_larger else 4096

        n_gpu_layers = 0
        try:
            if hasattr(llama_cpp, "llama_supports_gpu_offload") and llama_cpp.llama_supports_gpu_offload():
                if is_7b_or_larger:
                    n_gpu_layers = 18
                else:
                    n_gpu_layers = -1
        except Exception:
            pass

        chat_format = None
        if "qwen" in norm_path:
            chat_format = "chatml"
        elif "llama-3" in norm_path:
            chat_format = "llama-3"
        elif "phi-3" in norm_path:
            chat_format = "chatml"

        kwargs = {
            "model_path": model_path,
            "n_ctx": n_ctx,
            "n_batch": 256 if is_7b_or_larger else 512,
            "n_threads": threads,
            "n_threads_batch": threads,
            "n_gpu_layers": n_gpu_layers,
            "use_mmap": True,
            "use_mlock": False,
            "verbose": False
        }
        if chat_format:
            kwargs["chat_format"] = chat_format

        llm = Llama(**kwargs)
        _LOADED_LLM_CACHE[model_path] = llm
        return llm
    except Exception as e:
        bridge = _create_subprocess_llama_bridge(model_path, n_ctx or 2048)
        if bridge is not None:
            _LOADED_LLM_CACHE[model_path] = bridge
            return bridge
        print(f"[ModelRunner] Failed to load llama_cpp model: {e}")
        return None


class _SubprocessLlamaBridge:
    """Persistent subprocess bridge to a Python runtime with working llama_cpp (e.g. anaconda3)."""

    def __init__(self, python_exe: str, model_path: str, n_ctx: int = 2048):
        self._lock = threading.Lock()
        self.model_path = model_path
        worker_script = (
            "import json, sys\n"
            "from llama_cpp import Llama\n"
            f"llm = Llama(model_path={json.dumps(model_path)}, n_ctx={int(n_ctx)}, verbose=False)\n"
            "sys.stdout.write(json.dumps({'ready': True}) + '\\n')\n"
            "sys.stdout.flush()\n"
            "for line in sys.stdin:\n"
            "    line = line.strip()\n"
            "    if not line:\n"
            "        continue\n"
            "    try:\n"
            "        req = json.loads(line)\n"
            "        resp = llm.create_chat_completion(\n"
            "            messages=req['messages'],\n"
            "            max_tokens=int(req.get('max_tokens', 1024)),\n"
            "            temperature=float(req.get('temperature', 0.2)),\n"
            "        )\n"
            "        txt = resp['choices'][0]['message']['content']\n"
            "        sys.stdout.write(json.dumps({'ok': True, 'content': txt}) + '\\n')\n"
            "    except Exception as exc:\n"
            "        sys.stdout.write(json.dumps({'ok': False, 'error': str(exc)}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        creation = 0x08000000 if os.name == "nt" else 0
        self._proc = subprocess.Popen(
            [python_exe, "-c", worker_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=creation,
        )
        ready_line = self._proc.stdout.readline() if self._proc.stdout else ""
        if not ready_line:
            raise RuntimeError("Subprocess Llama bridge failed to initialize")
        ready = json.loads(ready_line)
        if not ready.get("ready"):
            raise RuntimeError("Subprocess Llama bridge did not become ready")

    def create_chat_completion(self, messages, max_tokens: int = 1024, temperature: float = 0.2, stream: bool = False, **_kw):
        with self._lock:
            if self._proc.poll() is not None or not self._proc.stdin or not self._proc.stdout:
                raise RuntimeError("Subprocess Llama bridge exited")
            self._proc.stdin.write(json.dumps({"messages": messages, "max_tokens": max_tokens, "temperature": temperature}) + "\n")
            self._proc.stdin.flush()
            out_line = self._proc.stdout.readline()
            if not out_line:
                raise RuntimeError("No response from Subprocess Llama bridge")
            res = json.loads(out_line)
            if not res.get("ok"):
                raise RuntimeError(res.get("error", "Llama bridge error"))
            content = res["content"]
        if stream:
            def _gen():
                for part in content.splitlines(keepends=True):
                    yield {"choices": [{"delta": {"content": part}}]}
            return _gen()
        return {"choices": [{"message": {"content": content}}]}


def _create_subprocess_llama_bridge(model_path: str, n_ctx: int = 2048) -> Optional[_SubprocessLlamaBridge]:
    candidates = [
        os.path.join(os.path.expanduser("~"), "anaconda3", "python.exe"),
        os.path.join(os.path.expanduser("~"), "miniconda3", "python.exe"),
    ]
    for py_exe in candidates:
        if os.path.isfile(py_exe):
            try:
                return _SubprocessLlamaBridge(py_exe, model_path, n_ctx=n_ctx)
            except Exception:
                continue
    return None


class LocalInferenceWorker(QThread):
    """
    Background worker thread executing real-time streaming LLM inference.
    Signals:
      - token_generated(token_str)
      - finished(full_text, metrics_dict)
      - error(err_msg)
    """
    token_generated = pyqtSignal(str)
    finished = pyqtSignal(str, dict)
    error = pyqtSignal(str)

    def __init__(
        self,
        model_path: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        api_fallback_url: Optional[str] = None
    ):
        super().__init__()
        self.model_path = model_path
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.api_fallback_url = api_fallback_url
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        start_time = time.time()
        token_count = 0
        collected_tokens = []

        try:
            # 1. Primary: Run local GGUF if available
            if self.model_path and os.path.exists(self.model_path):
                llm = get_or_load_llama_model(self.model_path)
                if llm is None:
                    raise RuntimeError(f"Could not load GGUF model weights from: {self.model_path}")

                messages = [
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": self.user_prompt}
                ]

                stop_tokens = [
                    "<|im_end|>", "<|endoftext|>", "<|im_start|>",
                    "<|eot_id|>", "<|start_header_id|>", "</s>",
                    "<｜end of sentence｜>", "<｜User｜>", "<end_of_turn>",
                    "\n<|im_start|>", "\nUser:", "\nHuman:", "\n### User"
                ]

                stream_generator = llm.create_chat_completion(
                    messages=messages,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature,
                    stop=stop_tokens,
                    stream=True
                )

                for chunk in stream_generator:
                    if self._is_cancelled:
                        break

                    choices = chunk.get("choices", [])
                    if not choices:
                        continue

                    delta = choices[0].get("delta", {})
                    piece = delta.get("content", "")
                    if piece:
                        collected_tokens.append(piece)
                        token_count += 1
                        self.token_generated.emit(piece)

            # 2. Secondary fallback: Ollama or OpenAI-compatible endpoint
            elif self.api_fallback_url:
                import requests
                endpoint = f"{self.api_fallback_url.rstrip('/')}/v1/chat/completions"
                payload = {
                    "model": "default",
                    "messages": [
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": self.user_prompt}
                    ],
                    "stream": True,
                    "temperature": self.temperature,
                    "max_tokens": self.max_tokens
                }
                res = requests.post(endpoint, json=payload, stream=True, timeout=60)
                res.raise_for_status()
                for line in res.iter_lines():
                    if self._is_cancelled:
                        break
                    if line:
                        decoded = line.decode("utf-8").strip()
                        if decoded.startswith("data: "):
                            data_part = decoded[6:]
                            if data_part == "[DONE]":
                                break
                            chunk_json = json.loads(data_part)
                            delta = chunk_json.get("choices", [{}])[0].get("delta", {})
                            content = delta.get("content", "")
                            if content:
                                collected_tokens.append(content)
                                token_count += 1
                                self.token_generated.emit(content)
            else:
                raise FileNotFoundError(
                    f"Model file not found at '{self.model_path}'. Please download weights first."
                )

            elapsed = max(0.01, time.time() - start_time)
            tokens_per_sec = token_count / elapsed

            metrics = {
                "elapsed_seconds": round(elapsed, 2),
                "total_tokens": token_count,
                "tokens_per_sec": round(tokens_per_sec, 1),
                "cancelled": self._is_cancelled
            }

            full_text = "".join(collected_tokens)
            self.finished.emit(full_text, metrics)

        except Exception as e:
            self.error.emit(str(e))
