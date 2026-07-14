import os
from unittest.mock import patch

import pytest

from app.db.models import WikiLink, WikiPage
from app.schemas.document import DocumentCreate
from app.schemas.wiki import (
    WikiCompilationOutput,
    WikiConcept,
    WikiEntity,
    WikiEntityConceptExtraction,
)
from app.services.document_service import create_document_record
from app.services.document_service import delete_document
from app.services.wiki_service import _to_slug, generate_document_wiki


def test_to_slug_keeps_cjk_readable():
    assert _to_slug("测试文档") == "测试文档"
    assert _to_slug("  测试 文档  ") == "测试-文档"
    assert _to_slug("") == "untitled"
    assert _to_slug("Hello World") == "hello-world"
    assert _to_slug("Café") == "cafe"


def _make_document(db_session, upload_dir, original_name="sample.docx", file_type=".docx"):
    file_path = os.path.join(upload_dir, original_name)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("sample content")
    doc_in = DocumentCreate(
        filename=original_name,
        original_name=original_name,
        file_path=file_path,
        file_type=file_type,
        file_size=20,
        uploaded_by=None,
    )
    return create_document_record(db_session, doc_in)


def test_wiki_links_resolve_to_created_entity_and_concept_pages(db_session, upload_dir):
    """来源页中的 [[实体]] / [[概念]] 链接应解析为新建页面的 target_id。"""
    doc = _make_document(db_session, upload_dir)

    compiled = WikiCompilationOutput(
        title="sample",
        source_url_or_path=str(doc.id),
        core_conclusions=[],
        challenges=[],
        cross_references=[],
        mentioned_entities=["TestCorp"],
        mentioned_concepts=["TestConcept"],
        tags=[],
    )
    extraction = WikiEntityConceptExtraction(
        entities=[
            WikiEntity(
                name="TestCorp",
                entity_type="公司",
                one_liner="A test company",
                key_facts=["fact 1"],
            )
        ],
        concepts=[
            WikiConcept(
                name="TestConcept",
                definition="A test concept",
                key_data_points=[],
                core_principle="",
                application_scenarios=[],
                limitations=[],
            )
        ],
    )

    with patch("app.services.wiki_service._compile_source", return_value=compiled), \
         patch("app.services.wiki_service._extract_entities_concepts", return_value=extraction):
        success, slug = generate_document_wiki(db_session, doc.id)

    assert success is True
    assert slug is not None

    source = db_session.query(WikiPage).filter(WikiPage.type == "source").first()
    entity = db_session.query(WikiPage).filter(WikiPage.type == "entity").first()
    concept = db_session.query(WikiPage).filter(WikiPage.type == "concept").first()

    assert source is not None
    assert entity is not None
    assert concept is not None

    source_links = db_session.query(WikiLink).filter(WikiLink.source_id == source.id).all()
    target_map = {link.target_title: link.target_id for link in source_links}
    assert target_map.get("TestCorp") == entity.id
    assert target_map.get("TestConcept") == concept.id

    entity_links = db_session.query(WikiLink).filter(WikiLink.source_id == entity.id).all()
    assert any(
        link.target_id == source.id and link.target_title == doc.original_name
        for link in entity_links
    )

    concept_links = db_session.query(WikiLink).filter(WikiLink.source_id == concept.id).all()
    assert any(
        link.target_id == source.id and link.target_title == doc.original_name
        for link in concept_links
    )


def test_delete_document_removes_source_wiki_page(db_session, upload_dir):
    """删除文档时应同步删除关联的 source WikiPage 及其链接。"""
    doc = _make_document(db_session, upload_dir)
    compiled = WikiCompilationOutput(
        title="sample",
        source_url_or_path=str(doc.id),
        core_conclusions=[],
        challenges=[],
        cross_references=[],
        mentioned_entities=["TestCorp"],
        mentioned_concepts=["TestConcept"],
        tags=[],
    )
    extraction = WikiEntityConceptExtraction(
        entities=[
            WikiEntity(
                name="TestCorp",
                entity_type="公司",
                one_liner="A test company",
                key_facts=["fact 1"],
            )
        ],
        concepts=[
            WikiConcept(
                name="TestConcept",
                definition="A test concept",
                key_data_points=[],
                core_principle="",
                application_scenarios=[],
                limitations=[],
            )
        ],
    )

    with patch("app.services.wiki_service._compile_source", return_value=compiled), \
         patch("app.services.wiki_service._extract_entities_concepts", return_value=extraction):
        generate_document_wiki(db_session, doc.id)

    source = db_session.query(WikiPage).filter(WikiPage.type == "source").first()
    assert source is not None
    links = db_session.query(WikiLink).filter(
        (WikiLink.source_id == source.id) | (WikiLink.target_id == source.id)
    ).all()
    assert len(links) > 0

    delete_document(db_session, doc.id)

    assert db_session.query(WikiPage).filter(WikiPage.id == source.id).first() is None
    remaining = db_session.query(WikiLink).filter(
        (WikiLink.source_id == source.id) | (WikiLink.target_id == source.id)
    ).all()
    assert remaining == []
