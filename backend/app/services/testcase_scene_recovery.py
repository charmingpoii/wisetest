"""Recover missing outline scenes without changing test-case assignments."""

from dataclasses import dataclass
import os
from typing import Callable, Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import TestCase, TestCaseOutline
from app.services.testcase_service import parse_outline


SceneParser = Callable[..., tuple[list[dict], str]]


@dataclass(frozen=True)
class SceneRecoveryResult:
    outline_id: int
    title: str
    status: str
    source_type: str
    parsed_count: int = 0
    max_scene_index: int = -1
    message: str = ""


def recover_missing_outline_scenes(
    db: Session,
    *,
    apply: bool = False,
    outline_ids: Optional[Iterable[int]] = None,
    parser: SceneParser = parse_outline,
) -> list[SceneRecoveryResult]:
    """Find recoverable outlines and optionally restore their parsed scenes."""
    requested_ids = set(outline_ids or [])
    stats_query = (
        db.query(
            TestCase.outline_id,
            func.count(TestCase.id),
            func.max(TestCase.scene_index),
        )
        .group_by(TestCase.outline_id)
    )
    if requested_ids:
        stats_query = stats_query.filter(TestCase.outline_id.in_(requested_ids))

    case_stats = {
        outline_id: (case_count, max_scene_index if max_scene_index is not None else -1)
        for outline_id, case_count, max_scene_index in stats_query.all()
    }
    if not case_stats:
        return []

    outlines = (
        db.query(TestCaseOutline)
        .filter(TestCaseOutline.id.in_(case_stats.keys()))
        .order_by(TestCaseOutline.id.asc())
        .all()
    )
    results: list[SceneRecoveryResult] = []
    for outline in outlines:
        if outline.scenes:
            continue

        _, max_scene_index = case_stats[outline.id]
        file_type = _get_file_type(outline)
        source_type = "file" if outline.file_path else "text"
        supplement = outline.supplement or outline.content or None
        try:
            parsed_scenes, _ = parser(
                outline.file_path,
                file_type,
                supplement_text=supplement,
            )
            normalized = _normalize_recovered_scenes(parsed_scenes)
            if len(normalized) <= max_scene_index:
                raise ValueError(
                    f"解析到 {len(normalized)} 个测试点，无法覆盖最大 scene_index={max_scene_index}"
                )

            if apply:
                outline.scenes = normalized
                outline.total_scenes = len(normalized)
                db.commit()

            results.append(
                SceneRecoveryResult(
                    outline_id=outline.id,
                    title=outline.title,
                    status="recovered" if apply else "would_recover",
                    source_type=source_type,
                    parsed_count=len(normalized),
                    max_scene_index=max_scene_index,
                )
            )
        except Exception as exc:
            if apply:
                db.rollback()
            results.append(
                SceneRecoveryResult(
                    outline_id=outline.id,
                    title=outline.title,
                    status="error",
                    source_type=source_type,
                    max_scene_index=max_scene_index,
                    message=str(exc),
                )
            )

    return results


def _get_file_type(outline: TestCaseOutline) -> Optional[str]:
    source = outline.file_name or outline.file_path
    return os.path.splitext(source)[1].lower() if source else None


def _normalize_recovered_scenes(scenes: list[dict]) -> list[dict]:
    normalized = []
    for item in scenes or []:
        scene = dict(item) if isinstance(item, dict) else {"scene": str(item)}
        scene_text = str(scene.get("scene") or "").strip()
        if not scene_text:
            raise ValueError("解析结果包含空测试点")
        scene["scene"] = scene_text
        normalized.append(scene)
    if not normalized:
        raise ValueError("未解析到测试点")
    return normalized
