"""Wiki generation service: convert uploaded documents into structured wiki pages.

Phase 1 implementation:
- Compile each document into a `source` WikiPage using the three-step method
  (distill -> challenge -> cross-reference) from otherfile/wikidesign.md.
- Preserve Document.wiki_content / wiki_status for backward compatibility.
- Parse [[WikiLinks]] and store them in WikiLink for future graph features.
"""
import os
import re
import traceback
import unicodedata
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import LOGGER as logger
from app.core.time import utc_now
from app.db.models import Document, WikiPage, WikiLink
from app.db.session import SessionLocal
from app.schemas.wiki import WikiCompilationOutput, WikiEntity, WikiConcept, WikiEntityConceptExtraction
from app.services.document_service import get_document_by_id, update_document_wiki
from app.services.rag_service import rag_service


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

COMPILATION_SYSTEM_PROMPT = """你是一名严谨的技术文档整理与知识萃取专家。请严格遵循以下规则：

1. 工作语言为中文；技术术语、产品名、公司名可保留英文原文。
2. 对原文进行「三步编译」：
   - 第一步「浓缩」：提炼不超过 3 条核心结论，每条结论附 1-3 条关键证据。
   - 第二步「质疑」：针对每条核心结论，分析其前提假设、局限性、数据来源可靠性、潜在反例。
   - 第三步「对标」：跨领域寻找类似现象、可迁移场景，并提出可能需要创建的新概念。
3. 提取文中值得建库的「实体」（人、公司、产品、工具、组织）和「概念」（原理、方法论、术语）。
4. 标签最多 5 个，使用中文，简洁明确，优先复用常见标签。
5. 只输出 JSON，不要附加解释。
"""

COMPILATION_USER_PROMPT_TEMPLATE = """请对以下文档执行三步编译，并输出结构化 JSON。

文档标题：{title}
来源：{source}

=== 原始内容 ===
{content}

=== 要求 ===
- 核心结论要具体、可验证，避免泛泛而谈。
- 质疑部分要指出可能不成立的场景。
- 对标部分要跨越不同领域（技术/商业/管理/科学等）。
- 实体和概念只保留有实质内容的条目。
"""

EXTRACTION_SYSTEM_PROMPT = """你是一名知识库整理助手。请从给定的 Wiki 来源页内容中，提取应该单独建库的实体和概念。

规则：
1. 实体包括：人、公司、产品、工具、组织。
2. 概念包括：原理、方法论、技术术语、框架。
3. 只提取有实质内容、值得反复引用的条目；一次性提到的无需提取。
4. 输出 JSON，不要附加解释。
"""

EXTRACTION_USER_PROMPT_TEMPLATE = """请从以下 Wiki 来源页中提取实体和概念：

=== 来源页内容 ===
{content}
"""


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _extract_document_text(file_path: str, file_type: str) -> str:
    """Extract raw text from a document file using existing RAG loaders."""
    raw_docs = rag_service.load_document(file_path, file_type)
    return "\n\n".join(doc.page_content for doc in raw_docs)


def _to_slug(text: str, max_length: int = 80) -> str:
    """Create a URL-friendly slug from arbitrary text (supports CJK)."""
    text = text.strip()
    if not text:
        return "untitled"

    # First try ASCII normalization for Latin/alphanumeric titles
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    ascii_text = re.sub(r"[^\w\s-]", "", ascii_text).strip().lower()
    ascii_text = re.sub(r"[-\s]+", "-", ascii_text)

    if ascii_text:
        return ascii_text[:max_length]

    # Fallback: keep CJK characters and alphanumerics, collapse others to hyphens
    slug = re.sub(r"[^\w一-鿿]+", "-", text)
    slug = slug.strip("-")
    slug = re.sub(r"-+", "-", slug)
    if not slug:
        return "untitled"
    return slug[:max_length]


def _source_slug(doc_id: int, title: str) -> str:
    """Generate a unique slug for a source page."""
    base = _to_slug(title) or "source"
    return f"{doc_id}-{base}"


def _source_path(slug: str) -> str:
    return f"wiki/来源/{slug}.md"


def _today_str() -> str:
    return utc_now().strftime("%Y-%m-%d")


def _truncate_text(text: str, max_chars: int = 12000) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n\n[内容过长，已截断处理]"


# ---------------------------------------------------------------------------
# Markdown builders
# ---------------------------------------------------------------------------


def _build_frontmatter(
    page_type: str,
    title: str,
    tags: List[str],
    sources: List,
    created: str,
    updated: str,
) -> str:
    tags_line = ", ".join(f'"{t}"' for t in tags[:5])
    sources_line = ", ".join(f'"{str(s)}"' for s in sources)
    return f"""---
type: {page_type}
tags: [{tags_line}]
sources: [{sources_line}]
created: {created}
updated: {updated}
---
"""


def _build_source_markdown(output: WikiCompilationOutput, created: str, updated: str) -> str:
    """Convert compilation output into a markdown wiki page following the design schema."""
    frontmatter = _build_frontmatter(
        page_type="source",
        title=output.title,
        tags=output.tags,
        sources=[output.source_url_or_path] if output.source_url_or_path else [],
        created=created,
        updated=updated,
    )

    lines = [
        frontmatter,
        f"# {output.title}",
        f"- 来源：{output.source_url_or_path or '本系统上传文档'}",
        f"- 编译日期：{updated}",
        "",
        "## 第一步：浓缩",
        "",
        "### 核心结论",
        "",
    ]

    for idx, conclusion in enumerate(output.core_conclusions, 1):
        lines.append(f"{idx}. {conclusion.conclusion}")
        for evidence in conclusion.evidence:
            lines.append(f"   - {evidence}")
        lines.append("")

    lines.extend([
        "## 第二步：质疑",
        "",
    ])

    for challenge in output.challenges:
        lines.append(f"### {challenge.conclusion}")
        if challenge.assumptions:
            lines.append("- 前提假设：")
            for item in challenge.assumptions:
                lines.append(f"  - {item}")
        if challenge.limitations:
            lines.append("- 局限性与反例：")
            for item in challenge.limitations + challenge.counter_examples:
                lines.append(f"  - {item}")
        if challenge.data_reliability:
            lines.append(f"- 数据可靠性：{challenge.data_reliability}")
        lines.append("")

    lines.extend([
        "## 第三步：对标",
        "",
    ])

    for xref in output.cross_references:
        lines.append(f"### {xref.domain}")
        for item in xref.similar_phenomena:
            lines.append(f"- 类似现象：{item}")
        for item in xref.transferable_scenarios:
            lines.append(f"- 可迁移场景：{item}")
        for concept in xref.new_concepts:
            lines.append(f"- 跨域概念：[[{concept}]]")
        lines.append("")

    if output.mentioned_entities:
        lines.extend([
            "## 提到的实体",
            ", ".join(f"[[{e}]]" for e in output.mentioned_entities),
            "",
        ])

    if output.mentioned_concepts:
        lines.extend([
            "## 提到的概念",
            ", ".join(f"[[{c}]]" for c in output.mentioned_concepts),
            "",
        ])

    lines.extend([
        "## 和我的关联",
        "（待补充：这条信息与我正在做的事有什么关系）",
        "",
    ])

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entity & concept extraction
# ---------------------------------------------------------------------------


def _extract_entities_concepts(content: str) -> WikiEntityConceptExtraction:
    """Extract structured entities and concepts from a source wiki page."""
    if not content or len(content.strip()) < 10:
        return WikiEntityConceptExtraction(entities=[], concepts=[])

    truncated = _truncate_text(content, max_chars=10000)
    prompt = EXTRACTION_USER_PROMPT_TEMPLATE.format(content=truncated)
    try:
        structured_llm = rag_service.get_structured_llm(WikiEntityConceptExtraction)
        response = structured_llm.invoke([
            ("system", EXTRACTION_SYSTEM_PROMPT),
            ("human", prompt),
        ])
        return response
    except Exception as e:
        logger.warning(f"[WIKI] Entity/concept extraction failed: {e}")
        return WikiEntityConceptExtraction(entities=[], concepts=[])


def _entity_slug(name: str) -> str:
    return f"entity-{_to_slug(name)}"


def _concept_slug(name: str) -> str:
    return f"concept-{_to_slug(name)}"


def _entity_path(slug: str) -> str:
    return f"wiki/实体/{slug}.md"


def _concept_path(slug: str) -> str:
    return f"wiki/概念/{slug}.md"


def _build_entity_markdown(
    entity: WikiEntity,
    sources: List,
    created: str,
    updated: str,
) -> str:
    frontmatter = _build_frontmatter(
        page_type="entity",
        title=entity.name,
        tags=[entity.entity_type],
        sources=sources,
        created=created,
        updated=updated,
    )
    lines = [
        frontmatter,
        f"# {entity.name}",
        f"- 类型：{entity.entity_type}",
        f"- 一句话描述：{entity.one_liner}",
        "",
        "## 关键信息",
    ]
    for fact in entity.key_facts:
        lines.append(f"- {fact}")
    lines.append("")
    lines.append("## 相关笔记")
    lines.append("（待补充）")
    lines.append("")
    return "\n".join(lines)


def _build_concept_markdown(
    concept: WikiConcept,
    sources: List,
    created: str,
    updated: str,
) -> str:
    frontmatter = _build_frontmatter(
        page_type="concept",
        title=concept.name,
        tags=["概念"],
        sources=sources,
        created=created,
        updated=updated,
    )
    lines = [
        frontmatter,
        f"# {concept.name}",
        "",
        "## 定义",
        concept.definition,
        "",
    ]
    if concept.key_data_points:
        lines.extend(["## 关键数据点（附来源）", ""])
        for point in concept.key_data_points:
            lines.append(f"- {point}")
        lines.append("")
    if concept.core_principle:
        lines.extend(["## 核心原理", concept.core_principle, ""])
    if concept.application_scenarios:
        lines.extend(["## 应用场景", ""])
        for scenario in concept.application_scenarios:
            lines.append(f"- {scenario}")
        lines.append("")
    if concept.limitations:
        lines.extend(["## 前提与局限性", ""])
        for limitation in concept.limitations:
            lines.append(f"- {limitation}")
        lines.append("")
    lines.extend(["## 关联概念", "（待补充）", ""])
    return "\n".join(lines)


def _upsert_entity_concept_pages(
    db: Session,
    source_page: WikiPage,
    extraction: WikiEntityConceptExtraction,
    doc_id: int,
) -> Tuple[List[WikiPage], List[WikiPage]]:
    """Create or update entity/concept pages from extraction output.

    Returns:
        (created_pages, updated_pages)
    """
    created_pages: List[WikiPage] = []
    updated_pages: List[WikiPage] = []
    now = _today_str()
    source_ref = f"[[{source_page.title}]]"

    for entity in extraction.entities:
        if not entity.name or not entity.one_liner:
            continue
        slug = _entity_slug(entity.name)
        path = _entity_path(slug)
        page = db.query(WikiPage).filter(WikiPage.slug == slug).first()
        if page:
            # Merge new source reference if not present
            existing_sources = page.sources or []
            if doc_id not in existing_sources:
                existing_sources.append(doc_id)
                page.sources = existing_sources
            page.updated_at = utc_now()
            updated_pages.append(page)
        else:
            page = WikiPage(
                slug=slug,
                type="entity",
                path=path,
                title=entity.name,
            )
            page.content = _build_entity_markdown(entity, [doc_id], now, now)
            page.tags = [entity.entity_type]
            page.sources = [doc_id]
            page.frontmatter = {
                "type": "entity",
                "tags": [entity.entity_type],
                "sources": [doc_id],
                "created": now,
                "updated": now,
            }
            db.add(page)
            db.flush()
            created_pages.append(page)

        # Append source link to content if not already there
        if source_ref not in (page.content or ""):
            page.content = (page.content or "").rstrip() + f"\n\n- 来源：{source_ref}\n"

    for concept in extraction.concepts:
        if not concept.name or not concept.definition:
            continue
        slug = _concept_slug(concept.name)
        path = _concept_path(slug)
        page = db.query(WikiPage).filter(WikiPage.slug == slug).first()
        if page:
            existing_sources = page.sources or []
            if doc_id not in existing_sources:
                existing_sources.append(doc_id)
                page.sources = existing_sources
            page.updated_at = utc_now()
            updated_pages.append(page)
        else:
            page = WikiPage(
                slug=slug,
                type="concept",
                path=path,
                title=concept.name,
            )
            page.content = _build_concept_markdown(concept, [doc_id], now, now)
            page.tags = ["概念"]
            page.sources = [doc_id]
            page.frontmatter = {
                "type": "concept",
                "tags": ["概念"],
                "sources": [doc_id],
                "created": now,
                "updated": now,
            }
            db.add(page)
            db.flush()
            created_pages.append(page)

        if source_ref not in (page.content or ""):
            page.content = (page.content or "").rstrip() + f"\n\n- 来源：{source_ref}\n"

    db.commit()
    return created_pages, updated_pages


# ---------------------------------------------------------------------------
# Index & log maintenance
# ---------------------------------------------------------------------------


def _index_slug() -> str:
    return "index"


def _log_slug() -> str:
    return "log"


def _index_path() -> str:
    return "wiki/index.md"


def _log_path() -> str:
    return "wiki/log.md"


def _update_wiki_index(db: Session) -> None:
    """Regenerate wiki/index.md with a summary of all pages."""
    pages = db.query(WikiPage).filter(
        WikiPage.type.in_(["source", "entity", "concept", "comparison"])
    ).order_by(WikiPage.type, WikiPage.updated_at.desc()).all()

    now = _today_str()
    lines = [
        "---",
        "type: index",
        f"tags: [\"索引\"]",
        f"updated: {now}",
        "---",
        "",
        "# Wiki 索引",
        "",
        f"最后更新：{now}",
        "",
        "## 来源",
        "",
    ]

    by_type = {"source": [], "entity": [], "concept": [], "comparison": []}
    for page in pages:
        by_type.setdefault(page.type, []).append(page)

    for page in by_type.get("source", []):
        lines.append(f"- [[{page.title}]]")
    lines.extend(["", "## 实体", ""])
    for page in by_type.get("entity", []):
        lines.append(f"- [[{page.title}]]")
    lines.extend(["", "## 概念", ""])
    for page in by_type.get("concept", []):
        lines.append(f"- [[{page.title}]]")
    if by_type.get("comparison"):
        lines.extend(["", "## 对比", ""])
        for page in by_type.get("comparison", []):
            lines.append(f"- [[{page.title}]]")

    content = "\n".join(lines)
    index_page = db.query(WikiPage).filter(WikiPage.slug == _index_slug()).first()
    if not index_page:
        index_page = WikiPage(
            slug=_index_slug(),
            type="index",
            path=_index_path(),
            title="Wiki 索引",
        )
    index_page.content = content
    index_page.type = "index"
    index_page.frontmatter = {"type": "index", "tags": ["索引"], "updated": now}
    db.add(index_page)
    db.commit()
    db.refresh(index_page)
    _sync_wiki_links(db, index_page)


def _append_wiki_log(
    db: Session,
    source_page: WikiPage,
    created_pages: List[WikiPage],
    updated_pages: List[WikiPage],
    conflicts: List[str],
    cross_refs: List[str],
) -> None:
    """Append a compilation entry to wiki/log.md."""
    now = utc_now().strftime("%Y-%m-%d %H:%M")
    created_names = [f"{p.path}（新建）" for p in created_pages]
    updated_names = [f"{p.path}（更新）" for p in updated_pages]
    all_changes = created_names + updated_names

    entry_lines = [
        f"## {now} 编译 {source_page.title}",
        f"- 来源：{source_page.path}",
        "- 创建/更新的文件：",
    ]
    if all_changes:
        for name in all_changes:
            entry_lines.append(f"  - {name}")
    else:
        entry_lines.append("  - 无")

    if conflicts:
        entry_lines.append(f"- 发现的冲突：{'; '.join(conflicts)}")
    else:
        entry_lines.append("- 发现的冲突：无")

    if cross_refs:
        entry_lines.append(f"- 跨域关联：{'; '.join(cross_refs)}")
    else:
        entry_lines.append("- 跨域关联：无")

    entry_lines.append("")
    entry = "\n".join(entry_lines)

    log_page = db.query(WikiPage).filter(WikiPage.slug == _log_slug()).first()
    if not log_page:
        log_page = WikiPage(
            slug=_log_slug(),
            type="log",
            path=_log_path(),
            title="Wiki 操作日志",
        )
        log_page.content = f"---\ntype: log\ntags: [\"日志\"]\ncreated: {_today_str()}\n---\n\n# Wiki 操作日志\n\n{entry}"
    else:
        log_page.content = (log_page.content or "").rstrip() + f"\n\n{entry}"

    log_page.frontmatter = {"type": "log", "tags": ["日志"], "updated": _today_str()}
    db.add(log_page)
    db.commit()
    db.refresh(log_page)
    _sync_wiki_links(db, log_page)


def health_check_wiki(db: Session) -> dict:
    """Run a 4-dimension health check on the wiki knowledge base.

    Returns a dict with consistency, completeness, island and cross-dir reports.
    """
    from collections import defaultdict
    from sqlalchemy import func
    from app.db.models import DocumentChunk, WikiNote

    pages = db.query(WikiPage).all()
    links = db.query(WikiLink).all()

    # Build link stats
    outgoing_counts = defaultdict(int)
    incoming_counts = defaultdict(int)
    for link in links:
        outgoing_counts[link.source_id] += 1
        if link.target_id:
            incoming_counts[link.target_id] += 1

    # 1. Consistency: same title appearing in multiple concept pages
    title_to_pages = defaultdict(list)
    for page in pages:
        if page.type in ("concept", "entity"):
            title_to_pages[page.title].append(page)
    consistency_issues = [
        {
            "title": title,
            "pages": [p.slug for p in pages_list],
            "suggestion": "检查是否需要合并或统一定义",
        }
        for title, pages_list in title_to_pages.items()
        if len(pages_list) > 1
    ]

    # 2. Completeness: concept pages missing required sections
    required_sections = ["## 定义", "## 关键数据点", "## 前提与局限性", "## 关联概念"]
    completeness_issues = []
    for page in pages:
        if page.type != "concept":
            continue
        missing = [s for s in required_sections if s not in (page.content or "")]
        if missing:
            completeness_issues.append({
                "slug": page.slug,
                "title": page.title,
                "missing_sections": missing,
            })

    # 3. Islands: pages with total links < 2
    island_pages = [
        {
            "slug": page.slug,
            "title": page.title,
            "type": page.type,
            "outgoing": outgoing_counts.get(page.id, 0),
            "incoming": incoming_counts.get(page.id, 0),
        }
        for page in pages
        if page.type in ("source", "entity", "concept", "comparison")
        and outgoing_counts.get(page.id, 0) + incoming_counts.get(page.id, 0) < 2
    ]

    # 4. Cross-directory consistency: count pages by type and flag empty core dirs
    type_counts = defaultdict(int)
    for page in pages:
        type_counts[page.type] += 1
    cross_dir_report = {
        "page_counts": dict(type_counts),
        "notes": [],
    }
    if type_counts.get("concept", 0) == 0:
        cross_dir_report["notes"].append("概念目录为空")
    if type_counts.get("entity", 0) == 0:
        cross_dir_report["notes"].append("实体目录为空")

    anchored_note_count = db.query(WikiNote).filter(WikiNote.note_type != "page").count()
    orphaned_note_count = db.query(WikiNote).filter(WikiNote.anchor_status == "orphaned").count()
    failed_note_indexes = db.query(WikiNote).filter(WikiNote.index_status == "failed").count()
    chunk_document_count = db.query(func.count(func.distinct(DocumentChunk.document_id))).scalar() or 0
    non_text_types = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".m4a", ".mp4", ".webm", ".mov"]
    parsed_document_count = db.query(Document).filter(
        Document.parse_status == "completed",
        ~Document.file_type.in_(non_text_types),
    ).count()

    return {
        "consistency": {
            "issue_count": len(consistency_issues),
            "issues": consistency_issues,
        },
        "completeness": {
            "issue_count": len(completeness_issues),
            "issues": completeness_issues,
        },
        "islands": {
            "issue_count": len(island_pages),
            "issues": island_pages,
        },
        "cross_directory": cross_dir_report,
        "content_consumption": {
            "parse_failures": db.query(Document).filter(Document.parse_status == "failed").count(),
            "index_failures": db.query(Document).filter(Document.index_status == "failed").count(),
            "parsed_documents": parsed_document_count,
            "chunked_documents": chunk_document_count,
            "chunk_consistency_gap": max(0, parsed_document_count - chunk_document_count),
            "anchored_notes": anchored_note_count,
            "orphaned_notes": orphaned_note_count,
            "orphaned_note_rate": round(orphaned_note_count / anchored_note_count, 4) if anchored_note_count else 0,
            "note_index_failures": failed_note_indexes,
        },
    }


# ---------------------------------------------------------------------------
# Link parsing
# ---------------------------------------------------------------------------


def _extract_wiki_links(content: str) -> List[str]:
    """Extract [[Title]] links from markdown content."""
    if not content:
        return []
    pattern = r"\[\[(.*?)\]\]"
    return [match.strip() for match in re.findall(pattern, content)]


def _sync_wiki_links(db: Session, page: WikiPage) -> None:
    """Delete old outgoing links and recreate them based on current content."""
    db.query(WikiLink).filter(WikiLink.source_id == page.id).delete(synchronize_session=False)

    titles = _extract_wiki_links(page.content or "")
    if not titles:
        return

    # Bulk lookup existing targets by title
    existing_pages = {
        p.title: p.id
        for p in db.query(WikiPage).filter(WikiPage.title.in_(titles)).all()
    }

    seen = set()
    for title in titles:
        if title in seen:
            continue
        seen.add(title)
        link = WikiLink(
            source_id=page.id,
            target_id=existing_pages.get(title),
            target_title=title,
        )
        db.add(link)

    db.commit()


# ---------------------------------------------------------------------------
# Compilation
# ---------------------------------------------------------------------------


def _compile_source(
    title: str,
    source: str,
    content: str,
) -> WikiCompilationOutput:
    """Run the three-step compilation via structured LLM output."""
    truncated = _truncate_text(content)
    prompt = COMPILATION_USER_PROMPT_TEMPLATE.format(
        title=title,
        source=source,
        content=truncated,
    )

    structured_llm = rag_service.get_structured_llm(WikiCompilationOutput)
    response = structured_llm.invoke([
        ("system", COMPILATION_SYSTEM_PROMPT),
        ("human", prompt),
    ])
    return response


def _compile_markdown_fallback(
    title: str,
    source: str,
    content: str,
) -> str:
    """Fallback when structured compilation fails: produce a simple markdown page."""
    truncated = _truncate_text(content, max_chars=8000)
    frontmatter = _build_frontmatter(
        page_type="source",
        title=title,
        tags=["待整理"],
        sources=[source] if source else [],
        created=_today_str(),
        updated=_today_str(),
    )
    return f"""{frontmatter}
# {title}

- 来源：{source or '本系统上传文档'}
- 编译日期：{_today_str()}

## 原始内容摘要

{truncated[:2000]}

## 说明

本次编译未生成结构化输出，已回退到原始内容摘要。请检查文档质量或重新生成。
"""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def generate_document_wiki(
    db: Session,
    doc_id: int,
    file_path: Optional[str] = None,
    file_type: Optional[str] = None,
    document_name: Optional[str] = None,
) -> Tuple[bool, Optional[str]]:
    """Compile or refresh the source WikiPage for a document.

    Returns:
        (success, slug)
    """
    doc = get_document_by_id(db, doc_id)
    if not doc:
        logger.warning(f"[WIKI] Document {doc_id} not found")
        return False, None

    actual_file_path = file_path or doc.file_path
    actual_file_type = file_type or doc.file_type
    actual_document_name = document_name or doc.original_name

    if not actual_file_path or not os.path.exists(actual_file_path):
        update_document_wiki(
            db, doc_id,
            status="failed",
            error_message="源文件不存在或已丢失",
        )
        return False, None

    update_document_wiki(db, doc_id, status="processing")

    try:
        raw_text = _extract_document_text(actual_file_path, actual_file_type)

        # For plain markdown/text, do a light cleanup; otherwise run three-step compilation
        if actual_file_type in (".md", ".txt", ".markdown"):
            created = doc.created_at.strftime("%Y-%m-%d") if doc.created_at else _today_str()
            updated = _today_str()
            frontmatter = _build_frontmatter(
                page_type="source",
                title=actual_document_name,
                tags=[],
                sources=[str(doc_id)],
                created=created,
                updated=updated,
            )
            content = f"{frontmatter}\n# {actual_document_name}\n\n{raw_text}"
            tags = []
        else:
            compiled = _compile_source(
                title=actual_document_name,
                source=str(doc_id),
                content=raw_text,
            )
            created = doc.created_at.strftime("%Y-%m-%d") if doc.created_at else _today_str()
            updated = _today_str()
            content = _build_source_markdown(compiled, created, updated)
            tags = compiled.tags

        slug = _source_slug(doc.id, actual_document_name)
        path = _source_path(slug)

        # Upsert WikiPage
        page = db.query(WikiPage).filter(WikiPage.slug == slug).first()
        if not page:
            page = WikiPage(slug=slug, type="source", path=path)
        page.title = actual_document_name
        page.content = content
        page.tags = tags
        page.sources = [doc_id]
        page.frontmatter = {
            "type": "source",
            "tags": tags,
            "sources": [doc_id],
            "created": created,
            "updated": updated,
        }
        db.add(page)
        db.commit()
        db.refresh(page)

        # Extract entities/concepts and create/update pages (skip for plain text fallback)
        created_pages: List[WikiPage] = []
        updated_pages: List[WikiPage] = []
        conflicts: List[str] = []
        cross_refs: List[str] = []
        if actual_file_type not in (".md", ".txt", ".markdown"):
            extraction = _extract_entities_concepts(content)
            if extraction.entities or extraction.concepts:
                created_pages, updated_pages = _upsert_entity_concept_pages(
                    db, page, extraction, doc_id
                )

            # Collect conflict markers and cross-domain references from compilation output
            if 'compiled' in locals() and compiled:
                for challenge in compiled.challenges:
                    if challenge.counter_examples:
                        conflicts.append(
                            f"{challenge.conclusion} 存在反例/边界条件"
                        )
                for xref in compiled.cross_references:
                    refs = xref.similar_phenomena + xref.transferable_scenarios + xref.new_concepts
                    if refs:
                        cross_refs.append(f"{xref.domain}: {', '.join(refs[:3])}")

        # Sync outgoing links after dependent entity/concept pages exist so
        # source page links can resolve to real targets. Also sync entity/concept
        # pages so their appended source references become graph edges.
        _sync_wiki_links(db, page)
        for related_page in created_pages + updated_pages:
            _sync_wiki_links(db, related_page)

        # Maintain global index and operation log
        _update_wiki_index(db)
        _append_wiki_log(
            db,
            source_page=page,
            created_pages=created_pages,
            updated_pages=updated_pages,
            conflicts=conflicts,
            cross_refs=cross_refs,
        )

        # Sync back to Document for backward compatibility
        update_document_wiki(
            db, doc_id,
            wiki_content=content,
            status="completed",
            error_message=None,
        )

        logger.info(f"[WIKI] Generated source page for document {doc_id}: {slug}")
        return True, slug

    except Exception as e:
        error_detail = f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        logger.error(f"[WIKI] Failed to compile document {doc_id}: {error_detail}")

        # Try to store a fallback page so users have something
        try:
            slug = _source_slug(doc.id, actual_document_name)
            path = _source_path(slug)
            fallback_content = _compile_markdown_fallback(actual_document_name, str(doc_id), raw_text if 'raw_text' in locals() else "")
            page = db.query(WikiPage).filter(WikiPage.slug == slug).first()
            if not page:
                page = WikiPage(slug=slug, type="source", path=path)
            page.title = actual_document_name
            page.content = fallback_content
            page.tags = ["待整理"]
            page.sources = [doc_id]
            page.frontmatter = {
                "type": "source",
                "tags": ["待整理"],
                "sources": [doc_id],
                "created": _today_str(),
                "updated": _today_str(),
            }
            db.add(page)
            db.commit()
            db.refresh(page)
            _sync_wiki_links(db, page)
            update_document_wiki(db, doc_id, wiki_content=fallback_content, status="completed")
            logger.info(f"[WIKI] Stored fallback source page for document {doc_id}")
            return True, slug
        except Exception as fallback_error:
            logger.error(f"[WIKI] Fallback also failed for document {doc_id}: {fallback_error}")
            update_document_wiki(
                db, doc_id,
                status="failed",
                error_message=str(e)[:1000],
            )
            return False, None


def generate_wiki_task(doc_id: int) -> None:
    """Background task wrapper for wiki generation.

    Creates its own DB session so it can be run by the durable job worker.
    """
    db = SessionLocal()
    try:
        generate_document_wiki(db, doc_id)
    finally:
        db.close()


def get_wiki_page_by_slug(db: Session, slug: str) -> Optional[WikiPage]:
    return db.query(WikiPage).filter(WikiPage.slug == slug).first()


def list_wiki_pages(
    db: Session,
    page_type: Optional[str] = None,
    keyword: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
) -> Tuple[List[WikiPage], int]:
    query = db.query(WikiPage)
    if page_type:
        query = query.filter(WikiPage.type == page_type)
    if keyword:
        query = query.filter(WikiPage.title.ilike(f"%{keyword}%"))
    total = query.count()
    items = query.order_by(WikiPage.updated_at.desc()).offset(skip).limit(limit).all()
    return items, total


def refresh_wiki_page(db: Session, slug: str) -> Tuple[bool, Optional[str]]:
    """Re-compile a source wiki page."""
    page = get_wiki_page_by_slug(db, slug)
    if not page or page.type != "source" or not page.sources:
        return False, None

    doc_id = page.sources[0]
    return generate_document_wiki(db, doc_id)
