"""
SHAC Distributed Swarm - Models & AI Compute Subsystem
"""

from models.catalog import ModelInfo, ModelCatalog, DEFAULT_MODELS
from models.downloader import ModelDownloadWorker
from models.runner import LocalInferenceWorker, get_or_load_llama_model
from models.fine_tune_hook import FineTuneConfig, FineTuneManager

__all__ = [
    "ModelInfo",
    "ModelCatalog",
    "DEFAULT_MODELS",
    "ModelDownloadWorker",
    "LocalInferenceWorker",
    "get_or_load_llama_model",
    "FineTuneConfig",
    "FineTuneManager"
]

