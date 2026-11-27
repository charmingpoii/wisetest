"""Draft a functional outline from requirement material and scoped knowledge."""

from os.path import splitext

from sqlalchemy import update

from app.core.config import settings
from app.core.files import resolve_managed_file
from app.db.models import TestCaseOutline
from app.schemas.testcase import OutlineDraftScene
from app.services.model_connection_service import resolve
from app.services.model_runtime import model_scope
from app.services.rag_service import rag_service
from app.services.testcase_service import _extract_scenes_from_text, _fetch_knowledge_context, _parse_xmind_hierarchy


def _chunks(source, limit=6500):
    while len(source) > limit:
        end = source.rfind("\n", limit // 2, limit)
        end = limit if end < 0 else end + 1
        yield source[:end]
        source = source[end:]
    if source.strip():
        yield source


def generate_outline_draft(db, outline, actor, revision, selected_model):
    if outline.outline_revision != revision or outline.status != "outline_generating":
        return
    sections = []
    if outline.file_path:
        path = str(resolve_managed_file(outline.file_path, [settings.UPLOAD_DIR]))
        extension = splitext(outline.file_name or path)[1].lower()
        if extension == ".xmind":
            sections.extend(" / ".join(str(entry[key]) for key in ("module", "requirement", "scene") if entry.get(key))
                            for entry in _parse_xmind_hierarchy(path))
        else:
            sections.extend(doc.page_content for doc in rag_service.load_document(path, extension))
    if outline.supplement:
        sections.append(outline.supplement)
    source = "\n\n".join(section for section in sections if section.strip())
    if not source or len(source) > 65000:
        raise ValueError("需求为空或超出单次大纲生成容量，请检查文件内容或按模块拆分")

    scenes = []
    seen = set()
    with model_scope(resolve(db, selected_model, actor)):
        for portion in _chunks(source):
            knowledge = _fetch_knowledge_context(db, outline.category_ids or [], portion[:1200], top_k=6)
            batch = _extract_scenes_from_text(
                portion, outline_id=outline.id, group_rule_variants=True,
                functional_outline=True, knowledge_context=knowledge,
            )
            if not batch:
                raise ValueError("一段需求未能生成有效大纲，请重试或按模块拆分需求")
            for item in batch:
                scene = OutlineDraftScene.model_validate(item)
                key = (scene.module, scene.scene)
                if key not in seen:
                    seen.add(key)
                    scenes.append(scene.model_dump())
    if not scenes or len(scenes) > 200:
        raise ValueError("大纲测试点为空或超过 200 个，请按模块生成")
    db.execute(update(TestCaseOutline).where(
        TestCaseOutline.id == outline.id,
        TestCaseOutline.outline_revision == revision,
        TestCaseOutline.status == "outline_generating",
    ).values(status="outline_draft", total_scenes=len(scenes), scenes=scenes, content=source, error_message=None))
    db.commit()
