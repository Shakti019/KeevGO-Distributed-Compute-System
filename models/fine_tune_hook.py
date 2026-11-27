"""
SHAC Distributed Swarm - Fine-Tuning Hooks & Dataset Schema
Architectural foundation for fine-tuning open-source base models (LoRA/QLoRA)
and exporting fine-tuned weights into the swarm model catalog.
"""

import os
import json
import time
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional


@dataclass
class FineTuneConfig:
    """Hyperparameters and configuration for LoRA/QLoRA adaptation."""
    job_name: str
    base_model_id: str
    dataset_path: str
    output_dir: str
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    target_modules: List[str] = None
    learning_rate: float = 2e-4
    epochs: int = 3
    batch_size: int = 4
    gradient_accumulation_steps: int = 4
    quantization_bits: int = 4  # QLoRA 4-bit default
    status: str = "Configured"  # Configured, In-Progress, Completed, Exported
    created_at: float = 0.0

    def __post_init__(self):
        if self.target_modules is None:
            self.target_modules = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
        if self.created_at == 0.0:
            self.created_at = time.time()


class FineTuneManager:
    """
    Coordinates training configurations, dataset preparation,
    and post-training GGUF export for the distributed compute cluster.
    """

    def __init__(self, workspace_dir: Optional[str] = None):
        if workspace_dir is None:
            workspace_dir = os.path.dirname(os.path.abspath(__file__))
        self.workspace_dir = workspace_dir
        self.jobs_dir = os.path.join(self.workspace_dir, "fine_tune_jobs")
        self.datasets_dir = os.path.join(self.workspace_dir, "datasets")
        os.makedirs(self.jobs_dir, exist_ok=True)
        os.makedirs(self.datasets_dir, exist_ok=True)

    def create_job(
        self,
        job_name: str,
        base_model_id: str,
        dataset_path: str,
        lora_r: int = 16,
        epochs: int = 3
    ) -> FineTuneConfig:
        """Saves a reproducible fine-tuning recipe."""
        clean_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in job_name)
        out_dir = os.path.join(self.jobs_dir, clean_name)
        os.makedirs(out_dir, exist_ok=True)

        config = FineTuneConfig(
            job_name=job_name,
            base_model_id=base_model_id,
            dataset_path=dataset_path,
            output_dir=out_dir,
            lora_r=lora_r,
            epochs=epochs
        )

        cfg_path = os.path.join(out_dir, "fine_tune_config.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(asdict(config), f, indent=2)

        return config

    def list_jobs(self) -> List[Dict[str, Any]]:
        """Lists all existing fine-tuning project configurations."""
        jobs = []
        if os.path.exists(self.jobs_dir):
            for d in os.listdir(self.jobs_dir):
                cfg_path = os.path.join(self.jobs_dir, d, "fine_tune_config.json")
                if os.path.exists(cfg_path):
                    try:
                        with open(cfg_path, "r", encoding="utf-8") as f:
                            jobs.append(json.load(f))
                    except Exception:
                        pass
        return jobs

    @staticmethod
    def prepare_alpaca_dataset(raw_records: List[Dict[str, str]], output_path: str) -> bool:
        """
        Exports instruction-tuning records into canonical Alpaca JSON format:
        [ {"instruction": "...", "input": "...", "output": "..."}, ... ]
        """
        try:
            formatted = []
            for r in raw_records:
                formatted.append({
                    "instruction": r.get("instruction", r.get("prompt", "")),
                    "input": r.get("input", ""),
                    "output": r.get("output", r.get("response", ""))
                })
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(formatted, f, indent=2)
            return True
        except Exception as e:
            print(f"[FineTuneManager] Error preparing dataset: {e}")
            return False

    @staticmethod
    def prepare_chatml_dataset(conversations: List[List[Dict[str, str]]], output_path: str) -> bool:
        """
        Exports multi-turn conversations into ChatML JSONL format:
        {"messages": [{"role": "system", ...}, {"role": "user", ...}, {"role": "assistant", ...}]}
        """
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                for conv in conversations:
                    line = json.dumps({"messages": conv}, ensure_ascii=False)
                    f.write(line + "\n")
            return True
        except Exception as e:
            print(f"[FineTuneManager] Error preparing ChatML dataset: {e}")
            return False

