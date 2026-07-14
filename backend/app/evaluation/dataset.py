"""Dataset loading, validation, and persistence helpers."""
import json
import os
from pathlib import Path
from typing import Optional

from app.evaluation.schemas import EvalDataset


def load_dataset(path: str) -> EvalDataset:
    """Load an evaluation dataset from a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return EvalDataset.model_validate(data)


def save_dataset(dataset: EvalDataset, path: str) -> str:
    """Save an evaluation dataset to a JSON file."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dataset.model_dump(), f, ensure_ascii=False, indent=2)
    return path


def dataset_to_json(dataset: EvalDataset) -> str:
    """Serialize dataset to a JSON string."""
    return json.dumps(dataset.model_dump(), ensure_ascii=False, indent=2)


def ensure_dataset_dir(base_dir: Optional[str] = None) -> Path:
    from app.core.config import settings

    directory = Path(base_dir or settings.EVALUATION_DATASET_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    return directory
