import pytest

from app.evaluation.metrics import (
    compute_metrics,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)
from app.evaluation.runner import EvalRunner


class FakeStrategy:
    name = "fake"

    def __init__(self, rankings):
        self.rankings = rankings

    def search(self, query, top_k, filter_metadata=None):
        return [(self._make_doc(doc_id), 1.0) for doc_id in self.rankings.get(query, [])[:top_k]]

    def _make_doc(self, doc_id):
        class D:
            def __init__(self):
                self.page_content = doc_id
                self.metadata = {"chunk_id": doc_id}
        return D()


def test_recall_at_k():
    assert recall_at_k({"a", "b"}, ["a", "c", "b"], 2) == 0.5
    assert recall_at_k({"a", "b"}, ["a", "b", "c"], 5) == 1.0


def test_precision_at_k():
    assert precision_at_k({"a", "b"}, ["a", "c", "b"], 2) == 0.5
    assert precision_at_k({"a"}, ["a", "b", "c"], 3) == 1 / 3


def test_ndcg_at_k():
    assert ndcg_at_k({"a"}, ["a", "b", "c"], 3) > 0
    assert ndcg_at_k({"a"}, ["b", "c", "a"], 3) < ndcg_at_k({"a"}, ["a", "b", "c"], 3)


def test_mrr():
    assert mrr({"a"}, ["b", "a", "c"]) == 0.5
    assert mrr({"a"}, ["a", "b", "c"]) == 1.0
    assert mrr({"a"}, ["b", "c"]) == 0.0


def test_compute_metrics():
    relevant = [{"a", "b"}, {"c"}]
    retrieved = [["a", "b", "c"], ["a", "c", "b"]]
    metrics = compute_metrics(relevant, retrieved, [1, 2, 3])
    assert 1 in metrics
    assert 3 in metrics
    assert metrics[3]["recall"] == 1.0


def test_eval_runner():
    from app.evaluation.schemas import EvalChunkReference, EvalDataset, EvalQuery

    rankings = {
        "q1": ["doc1", "doc2", "doc3"],
        "q2": ["doc3", "doc2", "doc1"],
    }
    fake_strategy = FakeStrategy(rankings)
    runner = EvalRunner(vectorstore=None, embeddings=None, config=None)
    runner._build_strategy = lambda name: fake_strategy

    dataset = EvalDataset(
        name="test",
        queries=[
            EvalQuery(query="q1", relevant_chunks=[EvalChunkReference(chunk_id="doc1")]),
            EvalQuery(query="q2", relevant_chunks=[EvalChunkReference(chunk_id="doc3")]),
        ],
    )
    result = runner.run(dataset, strategies=["fake"], k_values=[1, 3])
    assert len(result.metrics) == 1
    assert result.metrics[0].strategy == "fake"
    assert result.metrics[0].recall_at_k[1] == 1.0
    assert result.metrics[0].mrr == 1.0
