"""Experiment tracking helpers for AI Agent + RAG research.

Provides utilities to generate stable experiment identifiers and version tags
that can be attached to outlines, test cases, and evaluation runs.
"""
import re
import uuid
from typing import Optional

from app.core.time import utc_now


EXPERIMENT_ID_PREFIX = "exp"


def generate_experiment_id(prefix: Optional[str] = None) -> str:
    """Generate a short, stable experiment identifier.

    Format: {prefix}-{date}-{short-uuid}
    Example: exp-20240709-a3f7
    """
    p = prefix or EXPERIMENT_ID_PREFIX
    today = utc_now().strftime("%Y%m%d")
    short_uuid = uuid.uuid4().hex[:4]
    return f"{p}-{today}-{short_uuid}"


def generate_generation_version(
    strategy: Optional[str] = None,
    model: Optional[str] = None,
    agent_mode: Optional[str] = None,
    tag: Optional[str] = None,
) -> str:
    """Generate a human-readable generation version tag.

    Args:
        strategy: Retrieval strategy, e.g. 'dense', 'hybrid'.
        model: LLM model name, e.g. 'deepseek-v4-pro'.
        agent_mode: Agent configuration, e.g. 'single', 'multi-agent'.
        tag: Optional free-form tag, e.g. 'v1.0'.

    Returns:
        A version string like "v1.0-dense-deepseek-single".
    """
    parts = []
    if tag:
        parts.append(tag)
    if strategy:
        parts.append(strategy)
    if model:
        # Keep only the model family to avoid overly long version strings
        parts.append(_sanitize(model.split("/")[-1].split(":")[0]))
    if agent_mode:
        parts.append(agent_mode)
    if not parts:
        parts.append("baseline")
    return "-".join(parts)


def _sanitize(value: str) -> str:
    """Sanitize a string for use in version tags."""
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9_\-]+", "-", value)
    value = re.sub(r"-+", "-", value)
    return value.strip("-")


def version_from_settings(settings) -> str:
    """Build a generation version from the current application settings."""
    return generate_generation_version(
        strategy=getattr(settings, "RETRIEVAL_STRATEGY", None),
        model=getattr(settings, "LLM_MODEL", None),
    )
