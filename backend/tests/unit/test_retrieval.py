import pytest
from unittest.mock import MagicMock

from app.services.retrieval.bm25 import _char_bigram_tokenize
from app.services.retrieval.dense import DenseRetrieval
from app.services.retrieval.fusion import reciprocal_rank_fusion, weighted_linear_fusion
from app.services.retrieval.registry import build, get_strategy_names


class FakeLCDocument:
    def __init__(self, content, metadata=None):
        self.page_content = content
        self.metadata = metadata or {}


def make_doc(content, meta=None):
    return FakeLCDocument(content, meta or {})


def test_char_bigram_tokenize():
    assert _char_bigram_tokenize("登录") == ["登录"]
    assert _char_bigram_tokenize("登录功能") == ["登录", "录功", "功能"]


def test_dense_retrieval_search():
    vectorstore = MagicMock()
    vectorstore.similarity_search_with_score.return_value = [
        (make_doc("doc1"), 0.0),
        (make_doc("doc2"), 1.0),
    ]
    strategy = DenseRetrieval(vectorstore)
    results = strategy.search("query", top_k=5)
    assert len(results) == 2
    assert results[0][1] > results[1][1]  # lower distance -> higher score


def test_reciprocal_rank_fusion():
    docs = [make_doc(f"doc{i}") for i in range(4)]
    list1 = [(docs[0], 1.0), (docs[1], 0.8), (docs[2], 0.6)]
    list2 = [(docs[1], 1.0), (docs[3], 0.8), (docs[0], 0.6)]
    fused = reciprocal_rank_fusion([list1, list2], k=60)
    assert len(fused) == 4
    # doc1 appears at rank 0 in list2 and rank 1 in list1; should be high
    contents = [d.page_content for d, _ in fused]
    assert contents[0] in ("doc0", "doc1")


def test_weighted_linear_fusion():
    docs = [make_doc(f"doc{i}") for i in range(3)]
    list1 = [(docs[0], 1.0), (docs[1], 0.6), (docs[2], 0.2)]
    list2 = [(docs[2], 1.0), (docs[1], 0.5), (docs[0], 0.0)]
    fused = weighted_linear_fusion([list1, list2], [0.5, 0.5])
    for d, s in fused:
        print(f"FUSED {d.page_content}: {s}")
    assert len(fused) == 3
    # Accept any order when all tied; the function is deterministic but ties are OK
    scores = [s for _, s in fused]
    assert all(s == scores[0] for s in scores)


def test_strategy_registry_build_unknown():
    vectorstore = MagicMock()
    strategy = build("unknown", vectorstore, None, None)
    assert strategy.name == "dense"


def test_get_strategy_names():
    names = get_strategy_names()
    assert "dense" in names
    assert "dense_rerank" in names
    assert "hybrid" in names
