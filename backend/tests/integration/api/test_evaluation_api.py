import pytest
from unittest.mock import patch, MagicMock

from app.evaluation.schemas import EvalChunkReference, EvalDataset, EvalMetrics, EvalQuery, EvalResult


@pytest.fixture
def sample_dataset_payload():
    return {
        "name": "integration-test-dataset",
        "description": "test",
        "document_ids": [1, 2],
        "queries": [
            {
                "query": "登录失败",
                "relevant_chunks": [{"chunk_id": "1_0", "content_substring": "登录失败"}],
            }
        ],
    }


def test_create_dataset_and_run_eval(authorized_client, sample_dataset_payload):
    # Create dataset
    resp = authorized_client.post("/evaluation/datasets", json=sample_dataset_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    dataset_id = data["data"]["id"]

    # Mock the runner to return deterministic metrics
    fake_metrics = EvalMetrics(
        strategy="dense",
        recall_at_k={1: 1.0, 3: 1.0},
        precision_at_k={1: 1.0, 3: 1.0},
        ndcg_at_k={1: 1.0, 3: 1.0},
        mrr=1.0,
        mean_latency_ms=10.0,
        query_count=1,
    )
    fake_result = EvalResult(
        dataset=EvalDataset(name="x", queries=[EvalQuery(query="q", relevant_chunks=[])]),
        metrics=[fake_metrics],
    )

    with patch("app.api.evaluation.EvalRunner") as MockRunner:
        MockRunner.return_value.run.return_value = fake_result
        resp = authorized_client.post(
            f"/evaluation/datasets/{dataset_id}/run",
            json={"strategies": ["dense"], "k_values": [1, 3]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == 200
        assert data["data"]["metrics"][0]["strategy"] == "dense"


def test_list_datasets(authorized_client, sample_dataset_payload):
    authorized_client.post("/evaluation/datasets", json=sample_dataset_payload)
    resp = authorized_client.get("/evaluation/datasets")
    assert resp.status_code == 200
    data = resp.json()
    assert data["code"] == 200
    assert data["data"]["total"] >= 1


def test_get_run(authorized_client, sample_dataset_payload):
    resp = authorized_client.post("/evaluation/datasets", json=sample_dataset_payload)
    dataset_id = resp.json()["data"]["id"]

    fake_metrics = EvalMetrics(
        strategy="dense",
        recall_at_k={1: 1.0},
        precision_at_k={1: 1.0},
        ndcg_at_k={1: 1.0},
        mrr=1.0,
        mean_latency_ms=5.0,
        query_count=1,
    )
    fake_result = EvalResult(
        dataset=EvalDataset(name="x", queries=[EvalQuery(query="q", relevant_chunks=[])]),
        metrics=[fake_metrics],
    )

    with patch("app.api.evaluation.EvalRunner") as MockRunner:
        MockRunner.return_value.run.return_value = fake_result
        resp = authorized_client.post(
            f"/evaluation/datasets/{dataset_id}/run",
            json={"strategies": ["dense"], "k_values": [1]},
        )
        run_id = resp.json()["data"]["id"]

    resp = authorized_client.get(f"/evaluation/runs/{run_id}")
    assert resp.status_code == 200
    assert resp.json()["data"]["id"] == run_id


def test_unauthorized_eval(client):
    resp = client.get("/evaluation/datasets")
    assert resp.status_code == 401
