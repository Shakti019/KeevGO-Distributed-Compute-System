"""
SHAC Distributed Swarm - Model Catalog & Weights Registry
Embedded open-source LLM definitions, multi-node compute specifications,
and custom fine-tuning model hooks.
"""

from dataclasses import dataclass, asdict
from typing import List, Dict, Optional
import os
import json
from pathlib import Path


@dataclass
class ModelInfo:
    id: str
    name: str
    tagline: str
    parameters: str
    size_formatted: str
    size_bytes: int
    category: str
    hf_repo: str
    filename: str
    download_url: str
    quantization: str
    context_length: int
    is_custom: bool = False
    fine_tune_base: Optional[str] = None
    description: str = ""


# Default curated open-source models suitable for edge devices & distributed clusters
DEFAULT_MODELS: List[ModelInfo] = [
    ModelInfo(
        id="qwen-2.5-coder-1.5b",
        name="Qwen 2.5 Coder 1.5B",
        tagline="Specialized Code & Logic Execution",
        parameters="1.5 Billion",
        size_formatted="0.98 GB",
        size_bytes=1054000000,
        category="Coding & Automation",
        hf_repo="Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF",
        filename="qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        download_url="https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        quantization="Q4_K_M",
        context_length=32768,
        description="Lightweight code specialist. Ideal for edge nodes, code synthesis, and automated task execution."
    ),
    ModelInfo(
        id="deepseek-r1-distill-1.5b",
        name="DeepSeek R1 Distill 1.5B",
        tagline="Mathematical & Algorithmic Reasoning",
        parameters="1.5 Billion",
        size_formatted="1.11 GB",
        size_bytes=1190000000,
        category="Reasoning & Big-O",
        hf_repo="unsloth/DeepSeek-R1-Distill-Qwen-1.5B-GGUF",
        filename="DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf",
        download_url="https://huggingface.co/unsloth/DeepSeek-R1-Distill-Qwen-1.5B-GGUF/resolve/main/DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf",
        quantization="Q4_K_M",
        context_length=16384,
        description="Reasoning-tuned architecture distilled from DeepSeek-R1. Excellent at multi-step problem solving."
    ),
    ModelInfo(
        id="llama-3.2-1b",
        name="Llama 3.2 1B",
        tagline="High-Speed Theory & Fast Conceptualization",
        parameters="1.2 Billion",
        size_formatted="0.78 GB",
        size_bytes=840000000,
        category="Fast Conceptualization",
        hf_repo="bartowski/Llama-3.2-1B-Instruct-GGUF",
        filename="Llama-3.2-1B-Instruct-Q4_K_M.gguf",
        download_url="https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf",
        quantization="Q4_K_M",
        context_length=8192,
        description="Ultra-compact model from Meta. Perfect for rapid prototyping and low-memory devices."
    ),
    ModelInfo(
        id="phi-3.5-mini",
        name="Phi-3.5 Mini 3.8B",
        tagline="Instruction Following & Strict Schema Compiler",
        parameters="3.8 Billion",
        size_formatted="2.19 GB",
        size_bytes=2350000000,
        category="Schema & Instructions",
        hf_repo="bartowski/Phi-3.5-mini-instruct-GGUF",
        filename="Phi-3.5-mini-instruct-Q4_K_M.gguf",
        download_url="https://huggingface.co/bartowski/Phi-3.5-mini-instruct-GGUF/resolve/main/Phi-3.5-mini-instruct-Q4_K_M.gguf",
        quantization="Q4_K_M",
        context_length=128000,
        description="Microsoft SLM with outstanding logic and strict schema following capability."
    ),
    ModelInfo(
        id="qwen-2.5-coder-7b",
        name="Qwen 2.5 Coder 7B",
        tagline="Enterprise Logic & Multi-Language Synthesis",
        parameters="7.6 Billion",
        size_formatted="4.48 GB",
        size_bytes=4810000000,
        category="Enterprise Logic",
        hf_repo="Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
        filename="qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        download_url="https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        quantization="Q4_K_M",
        context_length=32768,
        description="High-tier programming and reasoning engine. Recommended for GPU-enabled master nodes."
    ),
]


class ModelCatalog:
    """Manages model registry, download resolution, and custom fine-tuned weights."""

    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
        self.base_dir = base_dir
        self.weights_dir = os.path.join(self.base_dir, "weights")
        os.makedirs(self.weights_dir, exist_ok=True)

        # Alternative search folders (e.g. parent data/models directory)
        self.alt_weights_dirs = [
            os.path.abspath(os.path.join(self.base_dir, "weights")),
            os.path.abspath(os.path.join(self.base_dir, "..", "..", "..", "data", "models")),
            os.path.abspath(os.path.join(self.base_dir, "..", "..", "data", "models")),
        ]

        self.custom_registry_file = os.path.join(self.base_dir, "custom_models.json")
        self.models: List[ModelInfo] = list(DEFAULT_MODELS)
        self.load_custom_models()

    def load_custom_models(self):
        """Loads registered fine-tuned and custom user weights."""
        if os.path.exists(self.custom_registry_file):
            try:
                with open(self.custom_registry_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        # Avoid duplicates
                        if not any(m.id == item["id"] for m in self.models):
                            self.models.append(ModelInfo(**item))
            except Exception as e:
                print(f"[ModelCatalog] Error loading custom models: {e}")

    def save_custom_models(self):
        """Persists custom/fine-tuned model metadata."""
        custom_list = [asdict(m) for m in self.models if m.is_custom]
        try:
            with open(self.custom_registry_file, "w", encoding="utf-8") as f:
                json.dump(custom_list, f, indent=2)
        except Exception as e:
            print(f"[ModelCatalog] Error saving custom models: {e}")

    def register_custom_model(
        self,
        model_id: str,
        name: str,
        file_path: str,
        fine_tune_base: Optional[str] = None,
        description: str = "Fine-tuned custom model"
    ) -> ModelInfo:
        """Registers a newly fine-tuned or imported custom GGUF model."""
        size_bytes = os.path.getsize(file_path) if os.path.exists(file_path) else 0
        size_mb = size_bytes / (1024 * 1024)
        size_str = f"{size_mb / 1024:.2f} GB" if size_mb > 1024 else f"{size_mb:.1f} MB"

        info = ModelInfo(
            id=model_id,
            name=name,
            tagline="Custom Fine-Tuned Weights",
            parameters="Custom",
            size_formatted=size_str,
            size_bytes=size_bytes,
            category="Custom / Fine-Tuned",
            hf_repo="local",
            filename=os.path.basename(file_path),
            download_url="",
            quantization="User Specified",
            context_length=8192,
            is_custom=True,
            fine_tune_base=fine_tune_base,
            description=description
        )

        # Update if exists, or append
        self.models = [m for m in self.models if m.id != model_id]
        self.models.append(info)
        self.save_custom_models()
        return info

    def get_model(self, model_id: str) -> Optional[ModelInfo]:
        return next((m for m in self.models if m.id == model_id), None)

    def resolve_model_path(self, model: ModelInfo) -> Optional[str]:
        """
        Locates the physical file path for a model on disk.
        Searches primary weights directory and alternative shared project directories.
        """
        candidate_paths = [
            os.path.join(self.weights_dir, model.filename)
        ]
        for d in self.alt_weights_dirs:
            candidate_paths.append(os.path.join(d, model.filename))

        for p in candidate_paths:
            if os.path.exists(p) and os.path.getsize(p) > 10 * 1024 * 1024:
                return p
        return None

    def is_downloaded(self, model: ModelInfo) -> bool:
        return self.resolve_model_path(model) is not None
