import difflib
import json
import os
import re
import time
from typing import Any, List, Optional, TypedDict
from sqlalchemy.orm import Session
from langchain.schema import HumanMessage, SystemMessage
from openpyxl import Workbook

from app.core.config import settings
from app.db.models import TestCaseOutline, TestCase, Category, Document
from app.services.rag_service import rag_service


class SceneInfo(TypedDict):
    scene: str
    requirement: Optional[str]
    module: Optional[str]
    iteration_version: Optional[str]


PLACEHOLDER_TEXTS = {
    "该场景对应的需求描述",
    "所属模块/功能",
    "功能模块",
    "模块",
    "用例标题",
    "执行该用例的前置条件",
    "建议的负责人角色",
    "第一步操作",
    "第二步操作",
    "预期结果描述",
    "需要的测试数据",
}

VAGUE_EXPECTED_RESULTS = {
    "正常",
    "正确",
    "成功",
    "失败",
    "通过",
    "不通过",
    "符合预期",
    "操作成功",
    "操作失败",
    "系统正常",
    "显示正常",
    "结果正确",
}


def _compact_text(value: Any, max_len: Optional[int] = None) -> str:
    """Normalize LLM text fields into concise single-line strings."""
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    if max_len and len(text) > max_len:
        return text[:max_len].rstrip()
    return text


def _is_placeholder_text(value: Any) -> bool:
    text = _compact_text(value)
    return not text or text in PLACEHOLDER_TEXTS


def _coerce_scene_info(item: Any) -> Optional[SceneInfo]:
    """Accept both legacy string scenes and structured scene objects."""
    if isinstance(item, dict):
        scene = _compact_text(
            item.get("scene") or item.get("title") or item.get("name") or item.get("test_point"),
            300,
        )
        if not scene:
            return None
        return {
            "scene": scene,
            "requirement": _compact_text(item.get("requirement"), 500) or None,
            "module": _compact_text(item.get("module"), 255) or None,
            "iteration_version": _compact_text(item.get("iteration_version") or item.get("version"), 255) or None,
        }

    scene = _compact_text(item, 300)
    if not scene:
        return None
    return {
        "scene": scene,
        "requirement": None,
        "module": None,
        "iteration_version": None,
    }


def _parse_xmind_hierarchy(file_path: str) -> List[SceneInfo]:
    """解析 XMind 文件，提取根节点（迭代版本）、二级节点（需求）与叶子场景的关系。

    兼容 XMind Zen/2020（content.json）与 XMind 8（content.xml）两种格式。
    """
    import zipfile
    import xml.etree.ElementTree as ET

    scenes_with_meta: List[SceneInfo] = []

    def extract_json_leafs(node: dict, req_title: str):
        title = node.get('title', '')
        node_children = node.get('children', {}) or {}
        node_attached = node_children.get('attached', []) or []
        if not node_attached:
            scenes_with_meta.append({
                "scene": title,
                "requirement": req_title,
                "module": None,
                "iteration_version": root_title,
            })
        else:
            for child in node_attached:
                extract_json_leafs(child, req_title)

    def _local_tag(elem: ET.Element) -> str:
        tag = elem.tag
        return tag.split('}', 1)[1] if '}' in tag else tag

    def _find_child(parent: ET.Element, local_name: str) -> Optional[ET.Element]:
        for child in parent:
            if _local_tag(child) == local_name:
                return child
        return None

    def _find_children(parent: ET.Element, local_name: str) -> List[ET.Element]:
        return [child for child in parent if _local_tag(child) == local_name]

    def get_xml_title(elem: ET.Element) -> str:
        title_elem = _find_child(elem, 'title')
        return (title_elem.text or '').strip() if title_elem is not None else ''

    def get_xml_attached(parent: ET.Element) -> List[ET.Element]:
        children = _find_child(parent, 'children')
        if children is None:
            return []
        topics = _find_child(children, 'topics')
        if topics is None:
            return []
        return _find_children(topics, 'topic')

    def extract_xml_leafs(node: ET.Element, req_title: str):
        title = get_xml_title(node)
        attached = get_xml_attached(node)
        if not attached:
            scenes_with_meta.append({
                "scene": title,
                "requirement": req_title,
                "module": None,
                "iteration_version": root_title,
            })
        else:
            for child in attached:
                extract_xml_leafs(child, req_title)

    with zipfile.ZipFile(file_path, 'r') as zf:
        namelist = zf.namelist()
        root_title = ''

        if 'content.json' in namelist:
            data = json.loads(zf.read('content.json'))
            sheets = data if isinstance(data, list) else [data]
            for sheet in sheets:
                root = sheet.get('rootTopic', {}) or {}
                root_title = root.get('title', '')
                children = root.get('children', {}) or {}
                attached = children.get('attached', []) or []
                for second_level in attached:
                    req_title = second_level.get('title', '').strip()
                    if len(req_title) > 50:
                        req_title = req_title[:50]
                    extract_json_leafs(second_level, req_title)

        elif 'content.xml' in namelist:
            xml_content = zf.read('content.xml')
            root_elem = ET.fromstring(xml_content)
            sheets = _find_children(root_elem, 'sheet')
            for sheet in sheets:
                root_topic = _find_child(sheet, 'topic')
                if root_topic is None:
                    continue
                root_title = get_xml_title(root_topic)
                attached = get_xml_attached(root_topic)
                for second_level in attached:
                    req_title = get_xml_title(second_level)
                    if len(req_title) > 50:
                        req_title = req_title[:50]
                    extract_xml_leafs(second_level, req_title)

        else:
            raise ValueError("XMind 文件中未找到 content.json 或 content.xml，无法解析")

    return scenes_with_meta


def _extract_scenes_from_text(content: Optional[str]) -> List[SceneInfo]:
    """通过 LLM 从纯文本内容中提取测试场景列表。"""
    if not content or not content.strip():
        return []

    prompt = f"""你是一个测试大纲解析专家。请将以下测试用例大纲内容解析为独立的测试场景列表。
每个场景应该是一个具体、可执行、可生成测试用例的测试点，并尽量保留其上级需求、模块和版本层级。

大纲内容：
{content[:8000]}

请严格按照以下 JSON 格式输出（不要包含 markdown 代码块标记）：
{{
  "scenes": [
    {{
      "scene": "具体测试场景/测试点",
      "requirement": "该场景所属需求；没有则填 null",
      "module": "该场景所属模块/功能；没有则填 null",
      "iteration_version": "该场景所属版本/迭代；没有则填 null"
    }}
  ]
}}

注意：
1. 每个场景应该是独立的、可执行的测试点
2. 不要遗漏任何测试场景
3. 如果大纲是思维导图格式，请按照层级结构提取所有叶子节点作为场景
4. 如果叶子节点只有短标题，请用上级节点补足语义，但不要编造业务规则
5. 输出必须是合法的 JSON，不要有任何其他文字说明"""

    messages = [
        SystemMessage(content="你是一个测试大纲解析专家，擅长从各种格式的大纲中提取测试场景。"),
        HumanMessage(content=prompt)
    ]

    try:
        response = rag_service.llm.invoke(messages)
        result_text = response.content
    except Exception as e:
        print(f"[PARSE] LLM invoke failed: {type(e).__name__}: {e}")
        raise ValueError(f"LLM 调用失败: {e}") from e
    print(f"[PARSE] LLM raw response (first 500 chars): {result_text[:500]}")

    # 去掉 markdown 代码块标记
    cleaned = re.sub(r'```json\s*|\s*```', '', result_text).strip()
    print(f"[PARSE] cleaned response (first 500 chars): {cleaned[:500]}")

    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r'\{{.*\}}', cleaned, re.DOTALL)
        if match:
            result = json.loads(match.group())
        else:
            raise ValueError("无法解析大纲内容为结构化场景")

    scenes = result.get("scenes", []) if isinstance(result, dict) else result
    if not isinstance(scenes, list):
        raise ValueError("大纲解析结果缺少 scenes 数组")
    seen = set()
    scenes_with_meta: List[SceneInfo] = []
    for item in scenes:
        scene_info = _coerce_scene_info(item)
        if not scene_info:
            continue
        dedup_key = (
            scene_info.get("iteration_version") or "",
            scene_info.get("module") or "",
            scene_info.get("requirement") or "",
            scene_info["scene"],
        )
        if dedup_key not in seen:
            seen.add(dedup_key)
            scenes_with_meta.append(scene_info)

    print(f"[PARSE] parsed scenes count={len(scenes_with_meta)}")
    return scenes_with_meta


def parse_outline(file_path: Optional[str], file_type: Optional[str], supplement_text: Optional[str] = None) -> tuple[List[SceneInfo], str]:
    """解析测试大纲，返回 (测试场景列表, 原始内容).
    支持三种模式：
    - 仅文件：file_path 有值，supplement_text 为空
    - 仅文字：file_path 为空，supplement_text 有值
    - 混合：file_path 和 supplement_text 都有值
    """
    # 仅文字模式：直接用 supplement_text 提取场景
    if not file_path and supplement_text:
        scenes = _extract_scenes_from_text(supplement_text)
        return scenes, supplement_text

    # XMind 优先直接解析层级结构。旧版 XMind 8 可能只有 content.xml，
    # 通用文档加载器提取不到内容，但专用解析器可以处理。
    if file_path and file_type == ".xmind":
        scenes_with_meta = _parse_xmind_hierarchy(file_path)
        try:
            docs = rag_service.load_document(file_path, file_type)
            content = "\n".join([doc.page_content for doc in docs])
        except Exception:
            content = ""
        print(f"[PARSE] xmind parsed scenes count={len(scenes_with_meta)}")
        return scenes_with_meta, content

    # 有文件时，正常解析文件
    if file_path and file_type:
        docs = rag_service.load_document(file_path, file_type)
        content = "\n".join([doc.page_content for doc in docs])
    else:
        content = ""

    if not content.strip():
        if not file_path and not supplement_text:
            raise ValueError("仅文字模式下补充文字为空，无法提取测试场景")
        return [], content

    print(f"[PARSE] content length={len(content)}, file_type={file_type}")

    scenes_with_meta = _extract_scenes_from_text(content)
    return scenes_with_meta, content


def _get_all_category_ids(db: Session, category_ids: List[int]) -> List[int]:
    """递归获取分类及其所有子分类的 ID。"""
    all_ids = set(category_ids)
    queue = list(category_ids)
    while queue:
        current = queue.pop(0)
        children = db.query(Category.id).filter(Category.parent_id == current).all()
        for (child_id,) in children:
            if child_id not in all_ids:
                all_ids.add(child_id)
                queue.append(child_id)
    return list(all_ids)


def _fetch_knowledge_context(
    db: Session,
    category_ids: List[int],
    query: str,
    top_k: int = 15,
    max_chars: int = 4000,
) -> str:
    """从知识库检索与 query 相关的业务知识，返回拼接后的上下文字符串。"""
    try:
        # 1. 获取分类及子分类下的所有文档 ID
        all_category_ids = _get_all_category_ids(db, category_ids)
        doc_records = db.query(Document.id).filter(
            Document.category_id.in_(all_category_ids),
            Document.status == "completed"
        ).all()
        doc_ids = [d.id for d in doc_records]

        if not doc_ids:
            print(f"[RAG] no completed documents found for categories={all_category_ids}")
            return ""

        # 2. 检索相关 chunk
        results = rag_service.search_by_document_ids(query, doc_ids, top_k=top_k)
        if not results:
            print(f"[RAG] no relevant chunks found for query={query[:80]}...")
            return ""

        # 3. 去重、拼接、截断
        context_parts = []
        seen_contents = set()
        for doc, score in results:
            content = doc.page_content.strip()
            if content and content not in seen_contents:
                seen_contents.add(content)
                source = doc.metadata.get("document_name", "未知来源")
                context_parts.append(f"[来源: {source}]\n{content}")

        knowledge_context = "\n\n".join(context_parts)
        if len(knowledge_context) > max_chars:
            knowledge_context = knowledge_context[:max_chars] + "\n...（参考资料已截断）"

        print(f"[RAG] fetched knowledge context: {len(knowledge_context)} chars from {len(context_parts)} chunks")
        return knowledge_context
    except Exception as e:
        print(f"[RAG] fetch knowledge context failed: {e}")
        return ""


def _build_scene_knowledge_query(
    outline_title: Optional[str],
    supplement: Optional[str],
    scene_info: SceneInfo | dict,
) -> str:
    """Build a retrieval query that is specific enough for one test scene."""
    parts = [
        outline_title or "",
        scene_info.get("iteration_version") or "",
        scene_info.get("module") or "",
        scene_info.get("requirement") or "",
        scene_info.get("scene") or "",
        supplement or "",
    ]
    return " ".join([p for p in parts if p]).strip()[:1000]


def _merge_knowledge_contexts(*contexts: Optional[str], max_chars: int = 5000) -> str:
    """Merge scene-level and outline-level RAG contexts while removing exact duplicates."""
    parts: List[str] = []
    seen = set()
    for context in contexts:
        if not context:
            continue
        for part in re.split(r"\n{2,}", context):
            clean = part.strip()
            if clean and clean not in seen:
                seen.add(clean)
                parts.append(clean)

    merged = "\n\n".join(parts)
    if len(merged) > max_chars:
        merged = merged[:max_chars] + "\n...（参考资料已截断）"
    return merged


def _json_escape(value: Optional[str]) -> str:
    """对插入 JSON 模板中的字符串做基本转义，防止双引号破坏格式。"""
    if not value:
        return ""
    # 先处理反斜杠，再处理双引号
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _parse_expected_case_count(supplement: Optional[str]) -> Optional[int]:
    """从补充文字中解析用户期望的总用例数量。

    支持的自然语言示例：
    - "生成 10 条用例" / "共 10 条" / "10 个用例"
    - "总用例数控制在 20 条以内"
    - "每个场景 3 条"（返回 None，目前仅支持总数解析）

    返回解析到的正整数，未解析到则返回 None。
    """
    if not supplement:
        return None

    # 优先匹配总数：生成/共/总.*N 条/个/张
    total_patterns = [
        r'(?:生成|共|总|需要|只要|限定|限制).*?(\d+)\s*(?:条|个|张|份)?\s*(?:测试)?用例',
        r'(?:测试)?用例.*?(?:生成|共|总|需要|只要|限定|限制).*?(\d+)\s*(?:条|个|张|份)',
        r'(?:总数|总量|一共|总共)\s*(?:为|是)?\s*(\d+)',
    ]
    for pattern in total_patterns:
        match = re.search(pattern, supplement, re.IGNORECASE)
        if match:
            count = int(match.group(1))
            if count > 0:
                return count

    # 兜底：单独出现的 "N 条用例"
    match = re.search(r'(\d+)\s*(?:条|个|张)\s*(?:测试)?用例', supplement, re.IGNORECASE)
    if match:
        count = int(match.group(1))
        if count > 0:
            return count

    return None


def _format_parse_error(result_text: str, json_err: json.JSONDecodeError) -> str:
    """根据 LLM 返回内容构造更友好的解析错误信息。"""
    preview = result_text[:300].replace("\n", " ")
    stripped = result_text.strip()
    # 判断是否像被截断的 JSON
    if stripped.startswith("[") and not stripped.endswith("]"):
        return (
            f"LLM 返回的 JSON 数组似乎被截断（可能是响应超时或 max_tokens 不足），"
            f"无法解析: {preview}... (原始错误: {json_err})"
        )
    if stripped.startswith("{") and not stripped.endswith("}"):
        return (
            f"LLM 返回的 JSON 对象似乎被截断（可能是响应超时或 max_tokens 不足），"
            f"无法解析: {preview}... (原始错误: {json_err})"
        )
    return f"无法解析测试用例生成结果: {preview}... (原始错误: {json_err})"


def _coerce_case_result(result: Any) -> List[Any]:
    """Normalize LLM JSON result into a case list."""
    if isinstance(result, list):
        return result
    if isinstance(result, dict):
        if isinstance(result.get("cases"), list):
            return result["cases"]
        if isinstance(result.get("test_cases"), list):
            return result["test_cases"]
        return [result]
    return [result]


def _load_test_case_rules(template_id: Optional[int] = None, db: Optional[Session] = None) -> str:
    """加载 AI 测试用例生成规则。

    优先级：
    1. 指定 template_id -> 从数据库加载模板内容
    2. 未指定 -> 读取系统默认文件路径
    """
    if template_id is not None and db is not None:
        from app.db.models import TestCaseRuleTemplate
        template = db.query(TestCaseRuleTemplate).filter(
            TestCaseRuleTemplate.id == template_id,
            TestCaseRuleTemplate.is_active == True
        ).first()
        if template and template.content:
            print(f"[RULES] Loaded from template_id={template_id}, length={len(template.content)}")
            return template.content
        print(f"[RULES] Template {template_id} not found or inactive, fallback to default file")

    rules_path = settings.TEST_CASE_RULES_PATH
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            content = f.read()
        print(f"[RULES] Loaded default rules from {rules_path}, length={len(content)}")
        return content
    except FileNotFoundError:
        print(f"[RULES] Warning: test case rules file not found at {rules_path}, fallback to default prompt")
        return ""
    except Exception as e:
        print(f"[RULES] Error loading rules file: {e}, fallback to default prompt")
        return ""


def _load_skills_content(skill_ids: Optional[List[int]] = None, db: Optional[Session] = None) -> str:
    """加载选中的测试技能内容，合并为单个 markdown 字符串。"""
    if not skill_ids or db is None:
        return ""

    from app.db.models import TestCaseSkill
    skills = (
        db.query(TestCaseSkill)
        .filter(TestCaseSkill.id.in_(skill_ids))
        .filter(TestCaseSkill.is_active == True)
        .order_by(TestCaseSkill.id.asc())
        .all()
    )
    if not skills:
        print(f"[SKILLS] No active skills found for ids={skill_ids}")
        return ""

    parts = []
    for skill in skills:
        parts.append(f"## {skill.name}（{skill.category}）\n\n{skill.content}")

    combined = "\n\n---\n\n".join(parts)
    print(f"[SKILLS] Loaded {len(skills)} skill(s) for ids={skill_ids}, length={len(combined)}")
    return combined


def _deduplicate_cases(cases: List[dict], threshold: float = 0.72) -> List[dict]:
    """基于标题和预期结果的测试点签名去重，保留第一条。"""
    if not cases:
        return cases

    def case_signature(case: dict) -> str:
        title = _compact_text(case.get("title"))
        expected = _compact_text(case.get("expected_result"))
        text = f"{title} {expected[:80]}"
        text = re.sub(r"^(正面|正向|正常|逆向|反向|异常|边界|边界值|场景)\s*[:：\-—_]*", "", text)
        text = re.sub(r"[\s,，。.;；:：、\-—_【】\[\]()（）「」\"'“”]", "", text)
        return text

    unique_cases: List[dict] = []
    for case in cases:
        signature = case_signature(case)
        if not signature:
            continue

        is_duplicate = False
        for existing in unique_cases:
            existing_signature = case_signature(existing)
            if not existing_signature:
                continue

            # 快速子串检查：一个标题包含另一个标题的核心内容
            if signature in existing_signature or existing_signature in signature:
                is_duplicate = True
                break

            # 模糊相似度检查（中文文本基于字符匹配）
            similarity = difflib.SequenceMatcher(None, signature, existing_signature).ratio()
            if similarity >= threshold:
                is_duplicate = True
                break

        if not is_duplicate:
            unique_cases.append(case)

    removed = len(cases) - len(unique_cases)
    if removed > 0:
        print(f"[DEDUP] Removed {removed} duplicate case(s), kept {len(unique_cases)}")

    return unique_cases


def _normalize_priority(value: Any) -> str:
    text = _compact_text(value)
    if text in {"高", "中", "低"}:
        return text
    lower = text.lower()
    if any(token in lower for token in ["高", "high", "critical", "p0", "p1", "核心", "阻塞"]):
        return "高"
    if any(token in lower for token in ["低", "low", "p3", "次要"]):
        return "低"
    return "中"


def _normalize_steps(steps: Any) -> List[dict]:
    if isinstance(steps, str):
        raw_items = [line for line in re.split(r"[\n\r]+", steps) if line.strip()]
    elif isinstance(steps, list):
        raw_items = steps
    else:
        raw_items = []

    normalized: List[dict] = []
    for item in raw_items:
        if isinstance(item, dict):
            action = _compact_text(item.get("action") or item.get("step") or item.get("description"), 220)
        else:
            action = _compact_text(item, 220)
        action = re.sub(r"^\d+\s*[.、)]\s*", "", action).strip()
        if not action or action in PLACEHOLDER_TEXTS:
            continue
        normalized.append({"step_no": len(normalized) + 1, "action": action})
        if len(normalized) >= 5:
            break

    return normalized


def _normalize_generated_case(
    case: Any,
    *,
    scene: str,
    requirement: Optional[str],
    module: Optional[str],
    scene_index: int,
) -> Optional[dict]:
    if not isinstance(case, dict):
        return None

    raw_requirement = _compact_text(case.get("requirement"), 500)
    raw_module = _compact_text(case.get("module"), 255)
    module_fallback = module or requirement or "待确认模块"
    if raw_module in PLACEHOLDER_TEXTS:
        raw_module = ""

    return {
        "requirement": raw_requirement or requirement or scene,
        "module": raw_module or module_fallback,
        "title": _compact_text(case.get("title"), 255),
        "case_type": "测试用例",
        "priority": _normalize_priority(case.get("priority")),
        "precondition": _compact_text(case.get("precondition"), 1000) or "无特殊前置条件",
        "owner": _compact_text(case.get("owner"), 100) or "测试工程师",
        "steps": _normalize_steps(case.get("steps")),
        "expected_result": _compact_text(case.get("expected_result"), 1000),
        "test_data": _compact_text(case.get("test_data"), 1000) or "待确认: 测试数据",
        "scene_index": case.get("scene_index", scene_index),
    }


def _case_quality_issues(case: dict) -> List[str]:
    issues: List[str] = []
    title = _compact_text(case.get("title"))
    expected_result = _compact_text(case.get("expected_result"))
    steps = case.get("steps") or []

    if _is_placeholder_text(title) or len(title) < 6:
        issues.append("标题过短或为占位内容")
    if not isinstance(steps, list) or not steps:
        issues.append("缺少可执行步骤")
    if _is_placeholder_text(expected_result) or expected_result in VAGUE_EXPECTED_RESULTS or len(expected_result) < 8:
        issues.append("预期结果不可判定")

    return issues


def _normalize_and_filter_cases(
    cases: List[Any],
    *,
    scene: str,
    requirement: Optional[str],
    module: Optional[str],
    scene_index: int,
    max_cases_per_scene: Optional[int],
) -> List[dict]:
    normalized_cases: List[dict] = []
    rejected = 0

    for raw_case in cases:
        case = _normalize_generated_case(
            raw_case,
            scene=scene,
            requirement=requirement,
            module=module,
            scene_index=scene_index,
        )
        if not case:
            rejected += 1
            continue
        issues = _case_quality_issues(case)
        if issues:
            rejected += 1
            print(f"[QUALITY] rejected case title='{case.get('title', '')[:60]}', issues={issues}")
            continue
        normalized_cases.append(case)

    normalized_cases = _deduplicate_cases(normalized_cases)
    if max_cases_per_scene is not None and max_cases_per_scene > 0:
        normalized_cases = normalized_cases[:max_cases_per_scene]

    if rejected > 0:
        print(f"[QUALITY] rejected {rejected} low-quality generated case(s)")

    return normalized_cases


def _generate_test_case_with_retry(
    scene: str,
    requirement: Optional[str] = None,
    module: Optional[str] = None,
    iteration_version: Optional[str] = None,
    supplement: Optional[str] = None,
    knowledge_context: Optional[str] = None,
    rule_template_id: Optional[int] = None,
    skill_ids: Optional[List[int]] = None,
    scene_index: int = 0,
    scene_count: int = 1,
    db: Optional[Session] = None,
    max_cases_per_scene: Optional[int] = None,
    max_retries: int = 2,
) -> List[dict]:
    """带指数退避重试的单场景生成包装函数。"""
    last_exception: Optional[Exception] = None
    scene_short = scene[:50] if scene else ""
    for attempt in range(max_retries + 1):
        try:
            return generate_test_case(
                scene,
                requirement=requirement,
                module=module,
                iteration_version=iteration_version,
                supplement=supplement,
                knowledge_context=knowledge_context,
                rule_template_id=rule_template_id,
                skill_ids=skill_ids,
                scene_index=scene_index,
                scene_count=scene_count,
                db=db,
                max_cases_per_scene=max_cases_per_scene,
            )
        except Exception as e:
            last_exception = e
            print(
                f"[GEN_RETRY] scene [{scene_short}...] "
                f"attempt {attempt + 1}/{max_retries + 1} failed: {e}"
            )
            if attempt < max_retries:
                wait = 2 ** attempt
                print(f"[GEN_RETRY] waiting {wait}s before retry...")
                time.sleep(wait)
    raise last_exception or RuntimeError(f"场景生成失败: {scene_short}")


def generate_test_case(
    scene: str,
    requirement: Optional[str] = None,
    module: Optional[str] = None,
    iteration_version: Optional[str] = None,
    supplement: Optional[str] = None,
    knowledge_context: Optional[str] = None,
    rule_template_id: Optional[int] = None,
    skill_ids: Optional[List[int]] = None,
    scene_index: int = 0,
    scene_count: int = 1,
    db: Optional[Session] = None,
    max_cases_per_scene: Optional[int] = None,
) -> List[dict]:
    """为单个场景生成多条测试用例，覆盖正面、逆向、边界场景，支持全局补充上下文和知识库参考。"""
    req_context = f"\n该场景所属需求为：{requirement}" if requirement else ""
    module_context = f"\n该场景所属模块为：{module}" if module else ""
    version_context = f"\n该场景所属迭代版本为：{iteration_version}" if iteration_version else ""
    supplement_context = f"\n\n补充要求（全局）：{supplement}" if supplement else ""
    knowledge_section = (
        f"\n\n参考资料（来自知识库）：\n{knowledge_context}\n\n"
        f"请结合以上参考资料深入理解业务系统的需求和规则，生成更准确、更全面的测试用例。"
        if knowledge_context else ""
    )

    safe_requirement = _json_escape(requirement) or "该场景对应的需求描述"
    safe_module = _json_escape(module or requirement) or "待确认模块"
    safe_scene = _json_escape(scene) or ""

    count_constraint = ""
    if max_cases_per_scene is not None and max_cases_per_scene > 0:
        count_constraint = f"\n16. **本次该场景最多生成 {max_cases_per_scene} 条用例，严禁超过此数量。**"

    prompt = f"""请根据以下测试场景，生成多条完整的结构化测试用例。

测试场景：{safe_scene}{req_context}{module_context}{version_context}{supplement_context}{knowledge_section}

本次生成上下文：
- 当前是第 {scene_index + 1} / {scene_count} 个测试场景
- 每个生成的用例必须包含 `scene_index` 字段，表示该用例最对应第几个测试场景（从 0 开始计数）
- 如果某条用例明显属于其他场景，可填写其他场景的下标；否则默认填写当前场景下标 {scene_index}

要求：
1. **数量控制：以"最小充分覆盖"为原则决定用例数量。**
   根据场景复杂度和风险覆盖需求生成足够多的用例：必须覆盖核心 Happy Path、关键 Negative Path 和必要 Edge Cases，但不要过度展开。简单场景 1-2 条即可，普通场景建议 2-4 条，复杂场景（多状态、多输入、多权限角色）最多 5 条。严禁为了凑数生成低价值用例，也严禁遗漏高风险测试点。
2. **应用测试方法论时遵循"精选原则"，严禁过度展开：**
   - BVA：只对最关键的 1 个输入选取 2 个代表性边界值（最小值、最大值），不要对每个字段都测试边界
   - ECP：每个等价类只选 1 个代表值，不要列出所有等价类
   - 同一类错误（如多种格式错误、多种越权场景）只生成 1 条最具代表性的用例
   - 状态迁移只覆盖最核心的 1-2 条路径，不要穷举所有状态组合
3. 每条用例只验证一个测试点（原子性），步骤不超过 5 步
4. **严禁生成语义重复或测试点相同的用例。每条用例的 title 必须唯一，禁止通过添加"正面场景：""逆向场景：""边界场景："等前缀来变相重复同一条用例。同一个测试点只能出现一次。**
5. **去重示例（登录场景）：**
   - 正确做法：正确密码登录 / 错误密码登录 / 输入空用户名登录 / 输入超长用户名登录
   - 错误做法：正确密码登录 + 正确用户名登录 + 正常登录 —— 测试点重复
   - 错误做法：密码最小值 + 密码最大值 + 用户名最小值 + 用户名最大值 + 手机号最小值... —— BVA 过度展开
6. **输出长度控制**：`precondition`、`test_data`、`expected_result` 保持精简，避免冗长描述；若场景复杂，优先控制用例总数而不是扩展单条用例的字段长度，确保输出不会被截断。
7. case_type 固定值为 "测试用例"
8. priority 只能是 "高"、"中"、"低" 之一，按场景重要性合理分配
9. 步骤必须包含 step_no 和 action 字段，action 使用动宾结构
10. requirement 字段请保持简洁，优先使用提供的需求描述，不要额外扩展
11. module 字段必须是具体业务模块或功能名；如果已提供所属模块，优先使用提供值，禁止输出"所属模块/功能""功能模块"等占位内容
12. title 必须体现业务动作、输入条件或期望结果，禁止输出"测试用例""验证功能"等泛化标题
13. expected_result 必须精准可判定，包含可观察的页面状态、接口状态码/响应字段、数据变化、提示文案或流程状态；禁止只写"正常""正确""成功""失败"等模糊词
14. test_data 必须给出可替换的具体值；信息不足时用"待确认: 字段/规则"，不要只写"无"
15. 输出必须是合法的 JSON 数组，不要有任何其他文字说明{count_constraint}

请严格按照以下 JSON 数组格式输出（不要包含 markdown 代码块标记）：
[
  {{
    "requirement": "{safe_requirement}",
    "module": "{safe_module}",
    "title": "用例标题",
    "case_type": "测试用例",
    "priority": "中",
    "precondition": "执行该用例的前置条件",
    "owner": "建议的负责人角色",
    "steps": [
      {{"step_no": 1, "action": "第一步操作"}},
      {{"step_no": 2, "action": "第二步操作"}}
    ],
    "expected_result": "预期结果描述",
    "test_data": "需要的测试数据",
    "scene_index": {scene_index}
  }},
  {{
    ...
  }}
]"""

    rules_content = _load_test_case_rules(template_id=rule_template_id, db=db)
    skills_content = _load_skills_content(skill_ids=skill_ids, db=db)

    system_message_content = rules_content
    if skills_content:
        system_message_content += f"\n\n---\n\n{skills_content}"
    if not system_message_content:
        system_message_content = "你是一个资深测试工程师，擅长根据测试场景生成结构化的测试用例。"

    messages = [
        SystemMessage(content=system_message_content),
        HumanMessage(content=prompt)
    ]

    try:
        response = rag_service.llm.invoke(messages)
    except Exception as e:
        print(f"[GENERATE] LLM invoke failed for scene '{scene[:50]}...': {e}")
        raise
    result_text = response.content
    print(f"[GENERATE] raw response (first 500 chars): {result_text[:500]}")

    # 解析 JSON，优先尝试数组格式，兼容单条对象回退
    try:
        result = json.loads(result_text)
        result = _coerce_case_result(result)
    except json.JSONDecodeError as json_err:
        cleaned = re.sub(r'```json\s*|\s*```', '', result_text).strip()
        # 优先匹配 JSON 数组
        match = re.search(r'\[.*\]', cleaned, re.DOTALL)
        if match:
            try:
                result = json.loads(match.group())
                result = _coerce_case_result(result)
            except json.JSONDecodeError:
                # 回退到匹配单个对象
                match = re.search(r'\{{.*\}}', cleaned, re.DOTALL)
                if match:
                    result = _coerce_case_result(json.loads(match.group()))
                else:
                    print(f"[GENERATE] no valid JSON found in response")
                    raise ValueError(
                        _format_parse_error(result_text, json_err)
                    )
        else:
            match = re.search(r'\{{.*\}}', cleaned, re.DOTALL)
            if match:
                result = _coerce_case_result(json.loads(match.group()))
            else:
                print(f"[GENERATE] no JSON found in response")
                raise ValueError(
                    _format_parse_error(result_text, json_err)
                )

    result = _coerce_case_result(result)

    result = _normalize_and_filter_cases(
        result,
        scene=scene,
        requirement=requirement,
        module=module,
        scene_index=scene_index,
        max_cases_per_scene=max_cases_per_scene,
    )
    if not result:
        raise ValueError(f"LLM 返回结果未通过质量校验: {scene[:50]}")
    print(f"[GENERATE] parsed {len(result)} valid test case(s) for scene '{scene[:50]}...'")
    return result


def _build_excel(cases: List[dict]) -> str:
    """将测试用例写入 Excel 文件，返回文件路径。"""
    output_dir = os.path.join(settings.UPLOAD_DIR, "testcases")
    os.makedirs(output_dir, exist_ok=True)

    filename = f"test_cases_{os.urandom(4).hex()}.xlsx"
    file_path = os.path.join(output_dir, filename)

    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例"

    headers = [
        "需求", "所属模块", "标题", "类型", "优先级",
        "前置条件", "负责人", "步骤", "预期结果", "数据",
    ]
    ws.append(headers)

    for case in cases:
        steps = case.get("steps", [])
        steps_str = "\n".join(
            [f"{s.get('step_no', i+1)}. {s.get('action', '')}" for i, s in enumerate(steps)]
        )
        ws.append([
            case.get("requirement", ""),
            case.get("module", ""),
            case.get("title", ""),
            case.get("case_type", "测试用例"),
            case.get("priority", ""),
            case.get("precondition", ""),
            case.get("owner", ""),
            steps_str,
            case.get("expected_result", ""),
            case.get("test_data", ""),
        ])

    # 调整列宽
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                length = len(str(cell.value))
                if length > max_length:
                    max_length = length
            except Exception:
                pass
        adjusted_width = min(max_length + 2, 80)
        ws.column_dimensions[column].width = adjusted_width

    wb.save(file_path)
    return file_path


def _update_outline(db: Session, outline_id: int, **kwargs):
    """使用显式 UPDATE 语句更新 outline，避免 ORM detached 问题。"""
    from sqlalchemy import update
    db.execute(update(TestCaseOutline).where(TestCaseOutline.id == outline_id).values(**kwargs))
    db.commit()


def generate_test_cases_for_outline(
    outline_id: int,
    scenes: List[SceneInfo],
    db: Session,
    category_ids: Optional[List[int]] = None,
    rule_template_id: Optional[int] = None,
    skill_ids: Optional[List[int]] = None,
) -> str:
    """为整个大纲批量生成测试用例并导出为 Excel。返回 Excel 文件路径。"""
    # 一次性读取需要使用的字段，之后不再访问 ORM 对象属性
    row = db.query(
        TestCaseOutline.id,
        TestCaseOutline.title,
        TestCaseOutline.supplement,
        TestCaseOutline.content,
        TestCaseOutline.rule_template_id,
    ).filter(TestCaseOutline.id == outline_id).first()
    if not row:
        print(f"[GEN_BATCH] outline_id={outline_id} not found")
        return ""

    # 如果调用方未传 template_id，使用 outline 自身记录的
    effective_template_id = rule_template_id or row.rule_template_id

    # 如果 supplement 为空，回退到 content（仅文字模式下 content 和 supplement 应该一致）
    supplement = row.supplement or row.content or None
    print(f"[GEN_BATCH] outline_id={outline_id}, scenes={len(scenes)}, supplement={'yes' if supplement else 'no'}, template_id={effective_template_id}, skill_ids={skill_ids}")

    # 解析用户指定的总用例数量
    expected_total_count = _parse_expected_case_count(supplement)
    per_scene_limits: List[Optional[int]] = [None] * len(scenes)
    if expected_total_count is not None and len(scenes) > 0:
        if expected_total_count < len(scenes):
            # 不为了满足总数而丢掉场景覆盖，每个场景至少保留 1 条。
            per_scene_limits = [1] * len(scenes)
        else:
            base_count = expected_total_count // len(scenes)
            remainder = expected_total_count % len(scenes)
            per_scene_limits = [base_count + (1 if i < remainder else 0) for i in range(len(scenes))]
        print(f"[GEN_BATCH] outline_id={outline_id}, expected_total_count={expected_total_count}, per_scene_limits={per_scene_limits}")

    # 如果有关联分类，先检索知识库获取业务上下文
    global_knowledge_context = ""
    scene_context_cache: dict[str, str] = {}
    if category_ids:
        scenes_query = " ".join(
            [
                (s.get("scene", "") if isinstance(s, dict) else str(s))
                for s in scenes[:30]
            ]
        )
        query = f"{row.title or ''} {supplement or ''} {scenes_query}"[:1000]
        global_knowledge_context = _fetch_knowledge_context(db, category_ids, query, top_k=10, max_chars=2500)
        print(
            f"[GEN_BATCH] outline_id={outline_id}, global_knowledge_context="
            f"{'有值' if global_knowledge_context else '空'} ({len(global_knowledge_context)} chars)"
        )

    # 标记为生成中
    _update_outline(db, outline_id, status="generating", total_scenes=len(scenes), generated_count=0, result_file_path=None)

    if not scenes:
        print(f"[GEN_BATCH] outline_id={outline_id}, no scenes to generate")
        _update_outline(db, outline_id, status="failed", error_message="未提取到任何测试场景")
        return ""

    # 清理旧用例，避免重新生成时把历史结果与新结果混在一起。
    try:
        deleted = db.query(TestCase).filter(TestCase.outline_id == outline_id).delete(synchronize_session=False)
        db.commit()
        if deleted:
            print(f"[GEN_BATCH] outline_id={outline_id}, deleted {deleted} old test case(s)")
    except Exception as e:
        db.rollback()
        print(f"[GEN_BATCH] outline_id={outline_id}, failed to delete old test cases: {e}")
        _update_outline(db, outline_id, status="failed", error_message=f"清理旧用例失败: {str(e)}")
        return ""

    generated_cases = []
    failed_scenes: List[str] = []
    for i, scene_info in enumerate(scenes):
        scene = scene_info.get("scene", "") if isinstance(scene_info, dict) else str(scene_info)
        try:
            print(f"[GEN_BATCH] outline_id={outline_id}, generating scene {i+1}/{len(scenes)}: {scene[:60]}...")
            scene_knowledge_context = ""
            if category_ids and isinstance(scene_info, dict):
                scene_query = _build_scene_knowledge_query(row.title, supplement, scene_info)
                if scene_query not in scene_context_cache:
                    scene_context_cache[scene_query] = _fetch_knowledge_context(
                        db,
                        category_ids,
                        scene_query,
                        top_k=8,
                        max_chars=3000,
                    )
                scene_knowledge_context = scene_context_cache[scene_query]
            merged_knowledge_context = _merge_knowledge_contexts(
                scene_knowledge_context,
                global_knowledge_context,
                max_chars=5000,
            )
            case_data_list = _generate_test_case_with_retry(
                scene,
                requirement=scene_info.get("requirement") if isinstance(scene_info, dict) else None,
                module=scene_info.get("module") if isinstance(scene_info, dict) else None,
                iteration_version=scene_info.get("iteration_version") if isinstance(scene_info, dict) else None,
                supplement=supplement,
                knowledge_context=merged_knowledge_context if merged_knowledge_context else None,
                rule_template_id=effective_template_id,
                skill_ids=skill_ids,
                scene_index=i,
                scene_count=len(scenes),
                db=db,
                max_cases_per_scene=per_scene_limits[i] if i < len(per_scene_limits) else None,
                max_retries=2,
            )
            # 校验并归一化 scene_index
            for case in case_data_list:
                idx = case.get("scene_index", i)
                try:
                    idx = int(idx)
                except (TypeError, ValueError):
                    idx = i
                if not (0 <= idx < len(scenes)):
                    idx = i
                case["scene_index"] = idx
                case["match_status"] = "matched"
                case["matched_by"] = "ai"
                case["approval_status"] = "pending"
            generated_cases.extend(case_data_list)
            _update_outline(db, outline_id, generated_count=len(generated_cases))
            print(f"[GEN_BATCH] outline_id={outline_id}, scene {i+1} succeeded, cases={len(case_data_list)}")
        except Exception as e:
            scene_desc = scene[:50] if scene else ""
            print(f"[GEN_BATCH] outline_id={outline_id}, scene {i+1} FAILED [{scene_desc}...]: {e}")
            failed_scenes.append(f"场景{i+1}: {scene_desc}")
            continue

    print(f"[GEN_BATCH] outline_id={outline_id}, total succeeded={len(generated_cases)}/{len(scenes)}, failed={len(failed_scenes)}")
    if not generated_cases:
        _update_outline(db, outline_id, status="failed", error_message="所有场景生成失败")
        return ""

    before_global_dedup = len(generated_cases)
    generated_cases = _deduplicate_cases(generated_cases, threshold=0.82)
    if len(generated_cases) < before_global_dedup:
        print(
            f"[GEN_BATCH] outline_id={outline_id}, global dedup removed "
            f"{before_global_dedup - len(generated_cases)} case(s)"
        )
        _update_outline(db, outline_id, generated_count=len(generated_cases))

    # 持久化到 test_cases 表
    try:
        for case in generated_cases:
            tc = TestCase(
                outline_id=outline_id,
                requirement=case.get("requirement"),
                module=case.get("module"),
                title=case.get("title"),
                case_type=case.get("case_type", "测试用例"),
                priority=case.get("priority", "中"),
                precondition=case.get("precondition"),
                owner=case.get("owner"),
                steps=case.get("steps", []),
                expected_result=case.get("expected_result"),
                test_data=case.get("test_data"),
                status="草稿",
                scene_index=case.get("scene_index"),
                match_status="matched",
                matched_by="ai",
                approval_status="pending",
            )
            db.add(tc)
        db.commit()
        print(f"[GEN_BATCH] outline_id={outline_id}, persisted {len(generated_cases)} test case(s) to DB")
    except Exception as e:
        db.rollback()
        print(f"[GEN_BATCH] outline_id={outline_id}, failed to persist test cases: {e}")
        _update_outline(db, outline_id, status="failed", error_message=f"用例持久化失败: {str(e)}")
        return ""

    try:
        excel_path = _build_excel(generated_cases)
        error_msg = None
        if failed_scenes:
            error_msg = f"部分场景生成失败（{len(failed_scenes)}/{len(scenes)}），已保存成功部分: " + "; ".join(failed_scenes[:5])
            if len(failed_scenes) > 5:
                error_msg += f" 等共{len(failed_scenes)}个场景"
        _update_outline(db, outline_id, result_file_path=excel_path, status="completed", error_message=error_msg)
        return excel_path
    except Exception as e:
        _update_outline(db, outline_id, status="failed", error_message=f"Excel 导出失败: {str(e)}")
        return ""


def read_excel_preview(file_path: str, limit: int = 100, offset: int = 0) -> tuple[List[dict], int]:
    """读取 Excel 文件，返回指定范围的数据和总行数（用于预览）。"""
    from openpyxl import load_workbook
    if not os.path.exists(file_path):
        return [], 0

    wb = load_workbook(file_path, data_only=True)
    ws = wb.active
    rows = []
    headers = [cell.value for cell in ws[1]]
    total = max(0, ws.max_row - 1)  # 减去表头行

    start_row = 2 + offset
    end_row = min(start_row + limit - 1, ws.max_row)

    for row in ws.iter_rows(min_row=start_row, max_row=end_row, values_only=True):
        row_dict = {}
        for i, header in enumerate(headers):
            row_dict[header or f"col_{i}"] = row[i] if i < len(row) else None
        rows.append(row_dict)

    return rows, total
