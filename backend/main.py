import asyncio
import json
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from n8n_client import n8n
from ai_generator import generate_n8n_workflow, LLMError

app = FastAPI(title="VoiceOps Sandbox API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    await n8n.ensure_authenticated()


class WorkflowImportRequest(BaseModel):
    workflow_json: dict


class GenerateRequest(BaseModel):
    prompt: str


class GenerateResponse(BaseModel):
    workflow_json: dict


class TestRunRequest(BaseModel):
    workflow_id: str
    mock_payload: dict = {}


class WorkflowResponse(BaseModel):
    workflow_id: str
    name: str
    node_count: int


class ExecutionResult(BaseModel):
    execution_id: str
    status: str
    node_results: dict
    finished_at: Optional[str] = None


def parse_execution(execution: dict) -> ExecutionResult:
    execution_id = str(execution.get("id", ""))
    finished_at = execution.get("stoppedAt") or execution.get("finishedAt")

    raw_status = execution.get("status", "unknown")
    if raw_status in ("success", "finished"):
        status = "success"
    elif raw_status in ("error", "crashed", "failed"):
        status = "error"
    elif raw_status == "running":
        status = "running"
    else:
        status = "error"

    run_data: dict = (
        execution.get("data", {})
        .get("resultData", {})
        .get("runData", {})
    )

    node_results = {}
    any_error = False
    for node_name, runs in run_data.items():
        if not runs:
            node_results[node_name] = {"status": "pending", "output_summary": ""}
            continue
        first_run = runs[0] if isinstance(runs, list) else runs
        error = first_run.get("error")
        if error:
            msg = error.get("message", str(error))
            node_results[node_name] = {"status": "error", "output_summary": msg[:200]}
            any_error = True
            continue

        output = first_run.get("data", {})
        # With continue-on-fail, a failed node still "succeeds" at the run level
        # but emits an item carrying an `error` field — surface that as an error.
        item_error = _first_item_error(output)
        if item_error:
            node_results[node_name] = {"status": "error", "output_summary": item_error[:200]}
            any_error = True
        else:
            node_results[node_name] = {"status": "success", "output_summary": json.dumps(output)[:200]}

    # Reflect node-level failures in the overall status so the UI badge is meaningful.
    if status == "success" and any_error:
        status = "error"

    return ExecutionResult(
        execution_id=execution_id,
        status=status,
        node_results=node_results,
        finished_at=finished_at,
    )


def _first_item_error(output: dict) -> Optional[str]:
    """Return an error message if the node's first output item carries one."""
    try:
        item = output["main"][0][0]["json"]
        if isinstance(item, dict) and "error" in item:
            return str(item["error"])
    except (KeyError, IndexError, TypeError):
        pass
    return None


@app.get("/health")
async def health():
    client = n8n
    reachable = await client.health_check()
    return {"status": "ok", "n8n_reachable": reachable}


@app.post("/workflow/generate", response_model=GenerateResponse)
async def generate_workflow(req: GenerateRequest):
    """Turn a natural-language description into an n8n workflow JSON."""
    try:
        workflow_json = await generate_n8n_workflow(req.prompt)
    except LLMError as e:
        # Config / upstream issues the user can act on (missing key, bad model output).
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Generation failed: {e}")
    return GenerateResponse(workflow_json=workflow_json)


@app.post("/workflow/deploy", response_model=WorkflowResponse)
async def deploy_workflow(req: WorkflowImportRequest):
    client = n8n
    try:
        result = await client.import_workflow(req.workflow_json)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to import workflow: {e}")

    workflow_id = str(result.get("id", ""))
    name = result.get("name", "Untitled")
    node_count = len(result.get("nodes", req.workflow_json.get("nodes", [])))

    try:
        await client.activate_workflow(workflow_id)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to activate workflow: {e}")

    return WorkflowResponse(workflow_id=workflow_id, name=name, node_count=node_count)


@app.post("/workflow/run", response_model=ExecutionResult)
async def run_workflow(req: TestRunRequest):
    client = n8n

    # Manual execution with the mock payload pinned to the trigger node. This
    # works for every trigger type (webhook, Gmail, schedule, …) without needing
    # the n8n editor to be listening for a live webhook.
    try:
        execution_id = await client.execute_workflow(req.workflow_id, req.mock_payload)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to start execution: {e}")

    if not execution_id:
        raise HTTPException(status_code=422, detail="Could not obtain execution ID")

    for _ in range(15):
        await asyncio.sleep(2)
        try:
            execution = await client.get_execution(execution_id)
            status = execution.get("status", "running")
            if status not in ("running", "waiting", "new"):
                return parse_execution(execution)
        except Exception:
            pass

    try:
        execution = await client.get_execution(execution_id)
        return parse_execution(execution)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Execution timed out or failed: {e}")


@app.get("/workflow/result/{execution_id}", response_model=ExecutionResult)
async def get_result(execution_id: str):
    client = n8n
    try:
        execution = await client.get_execution(execution_id)
        return parse_execution(execution)
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.delete("/workflow/{workflow_id}")
async def delete_workflow(workflow_id: str):
    client = n8n
    try:
        await client.delete_workflow(workflow_id)
        return {"deleted": True}
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/workflows")
async def list_workflows():
    client = n8n
    try:
        return await client.list_workflows()
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))
