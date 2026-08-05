from pathlib import Path
from typing import Iterable


def resolve_managed_file(path: str, roots: Iterable[str]) -> Path:
    """Resolve a stored path and ensure it remains under an application-owned root."""
    candidate = Path(path).resolve()
    allowed_roots = [Path(root).resolve() for root in roots]
    if not any(candidate == root or root in candidate.parents for root in allowed_roots):
        raise ValueError("File path is outside managed storage")
    return candidate
