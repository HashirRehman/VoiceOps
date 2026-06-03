import json
import os
import asyncio
import pytest
import httpx

BASE_URL = "http://localhost:8000"
WORKFLOWS_DIR = os.path.join(os.path.dirname(__file__), "workflows")


def load_workflow(filename: str) -> dict:
    path = os.path.join(WORKFLOWS_DIR, filename)
    with open(path) as f:
        return json.load(f)


@pytest.fixture
def cleanup_ids():
    ids = []
    yield ids
    async def _cleanup():
        async with httpx.AsyncClient() as client:
            for wf_id in ids:
                try:
                    await client.delete(f"{BASE_URL}/workflow/{wf_id}", timeout=10)
                except Exception:
                    pass
    # asyncio.run gives a fresh loop — get_event_loop() raises on a closed loop
    # under pytest-asyncio on Python 3.12+.
    asyncio.run(_cleanup())


@pytest.mark.asyncio
async def test_health_check():
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/health", timeout=10)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_deploy_simple_webhook(cleanup_ids):
    wf = load_workflow("simple_webhook.json")
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert resp.status_code == 200
    data = resp.json()
    assert "workflow_id" in data
    assert data["node_count"] == 2
    cleanup_ids.append(data["workflow_id"])


@pytest.mark.asyncio
async def test_deploy_email_to_drive(cleanup_ids):
    wf = load_workflow("email_to_drive.json")
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert resp.status_code == 200
    data = resp.json()
    assert data["node_count"] == 3
    cleanup_ids.append(data["workflow_id"])


@pytest.mark.asyncio
async def test_deploy_multi_branch(cleanup_ids):
    wf = load_workflow("multi_branch.json")
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert resp.status_code == 200
    data = resp.json()
    assert data["node_count"] == 4
    cleanup_ids.append(data["workflow_id"])


@pytest.mark.asyncio
async def test_deploy_invalid_workflow():
    wf = load_workflow("invalid_workflow.json")
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_run_workflow(cleanup_ids):
    wf = load_workflow("simple_webhook.json")
    async with httpx.AsyncClient() as client:
        deploy = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert deploy.status_code == 200
    workflow_id = deploy.json()["workflow_id"]
    cleanup_ids.append(workflow_id)

    async with httpx.AsyncClient() as client:
        run = await client.post(
            f"{BASE_URL}/workflow/run",
            json={"workflow_id": workflow_id, "mock_payload": {"test": True}},
            timeout=60,
        )
    assert run.status_code == 200
    data = run.json()
    assert data["status"] in ("success", "error")
    assert isinstance(data["node_results"], dict)


@pytest.mark.asyncio
async def test_get_execution_result(cleanup_ids):
    wf = load_workflow("simple_webhook.json")
    async with httpx.AsyncClient() as client:
        deploy = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    workflow_id = deploy.json()["workflow_id"]
    cleanup_ids.append(workflow_id)

    async with httpx.AsyncClient() as client:
        run = await client.post(
            f"{BASE_URL}/workflow/run",
            json={"workflow_id": workflow_id, "mock_payload": {"test": True}},
            timeout=60,
        )
    execution_id = run.json()["execution_id"]

    async with httpx.AsyncClient() as client:
        result = await client.get(f"{BASE_URL}/workflow/result/{execution_id}", timeout=15)
    assert result.status_code == 200
    assert result.json()["execution_id"] == execution_id


@pytest.mark.asyncio
async def test_delete_workflow():
    wf = load_workflow("simple_webhook.json")
    async with httpx.AsyncClient() as client:
        deploy = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    workflow_id = deploy.json()["workflow_id"]

    async with httpx.AsyncClient() as client:
        resp = await client.delete(f"{BASE_URL}/workflow/{workflow_id}", timeout=15)
    assert resp.status_code == 200
    assert resp.json()["deleted"] is True


@pytest.mark.asyncio
async def test_list_workflows():
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/workflows", timeout=15)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_full_pipeline():
    wf = load_workflow("email_to_drive.json")

    async with httpx.AsyncClient() as client:
        deploy = await client.post(f"{BASE_URL}/workflow/deploy", json={"workflow_json": wf}, timeout=30)
    assert deploy.status_code == 200
    workflow_id = deploy.json()["workflow_id"]

    async with httpx.AsyncClient() as client:
        run = await client.post(
            f"{BASE_URL}/workflow/run",
            json={"workflow_id": workflow_id, "mock_payload": {"from": "test@example.com"}},
            timeout=60,
        )
    assert run.status_code == 200
    run_data = run.json()
    execution_id = run_data["execution_id"]

    async with httpx.AsyncClient() as client:
        result = await client.get(f"{BASE_URL}/workflow/result/{execution_id}", timeout=15)
    assert result.status_code == 200
    node_results = result.json()["node_results"]
    expected_nodes = {"Gmail Trigger", "Save to Drive", "Notify Slack"}
    assert expected_nodes.issubset(set(node_results.keys()))

    async with httpx.AsyncClient() as client:
        delete = await client.delete(f"{BASE_URL}/workflow/{workflow_id}", timeout=15)
    assert delete.json()["deleted"] is True

    async with httpx.AsyncClient() as client:
        workflows = await client.get(f"{BASE_URL}/workflows", timeout=15)
    ids = [str(w.get("id")) for w in workflows.json()]
    assert workflow_id not in ids
