import asyncio
import json
import os
from typing import Optional
import httpx

N8N_BASE_URL = os.environ.get("N8N_BASE_URL", "http://localhost:5678")
# Bootstrap credentials for the local, ephemeral n8n instance. Not a secret —
# n8n is not exposed publicly — but overridable via env so nothing is hardcoded.
_SETUP_EMAIL = os.environ.get("N8N_SETUP_EMAIL", "admin@voiceops.local")
_SETUP_PASSWORD = os.environ.get("N8N_SETUP_PASSWORD", "Voiceops123!")

# n8n persists execution data with the `flatted` library — a reference-based
# array encoding (supports cycles). Every string in a structure is an index
# into the top-level array; numbers/bools/null are inline. Decode it back to
# plain nested dicts/lists.
def flatted_loads(text: str):
    arr = json.loads(text)
    memo: dict = {}

    def resolve(i: int):
        if i in memo:
            return memo[i]
        v = arr[i]
        if isinstance(v, dict):
            out: dict = {}
            memo[i] = out
            for k, x in v.items():
                out[k] = deref(x)
            return out
        if isinstance(v, list):
            lst: list = []
            memo[i] = lst
            for x in v:
                lst.append(deref(x))
            return lst
        memo[i] = v
        return v

    def deref(v):
        return resolve(int(v)) if isinstance(v, str) else v

    return resolve(0)


# Heuristic: which node fires the workflow. We start manual executions from it.
_TRIGGER_KEYWORDS = ("trigger", "webhook", "schedule", "cron", "interval", "start")


def find_trigger_node(nodes: list) -> Optional[dict]:
    for node in nodes:
        if any(k in node.get("type", "").lower() for k in _TRIGGER_KEYWORDS):
            return node
    return nodes[0] if nodes else None


class N8NClient:
    """Singleton client. Uses /rest/ endpoints with session cookie after auto-setup."""

    def __init__(self):
        self.base_url = N8N_BASE_URL
        self._cookie_value: str = ""   # raw value of n8n-auth cookie

    def _cookie_headers(self) -> dict:
        """Headers that authenticate requests via session cookie."""
        if not self._cookie_value:
            return {}
        return {
            "Cookie": f"n8n-auth={self._cookie_value}",
            # n8n 2.x CSRF check: Origin must match the n8n host
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/",
        }

    async def ensure_authenticated(self) -> None:
        print(f"[n8n setup] starting ({self.base_url})…")
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            # 1. Complete owner setup (safe to call even if already done — n8n ignores it)
            setup = await client.post(
                f"{self.base_url}/rest/owner/setup",
                json={
                    "firstName": "Admin",
                    "lastName": "User",
                    "email": _SETUP_EMAIL,
                    "password": _SETUP_PASSWORD,
                    "agreed": True,
                },
            )
            print(f"[n8n setup] owner setup → {setup.status_code}")

            # 2. Login — client jar stores n8n-auth cookie automatically
            login = await client.post(
                f"{self.base_url}/rest/login",
                json={"emailOrLdapLoginId": _SETUP_EMAIL, "password": _SETUP_PASSWORD},
            )
            print(f"[n8n setup] login → {login.status_code}: {login.text[:200]}")
            if not login.is_success:
                print("[n8n setup] login failed — requests will be unauthenticated")
                return

            self._cookie_value = client.cookies.get("n8n-auth", "")
            print(f"[n8n setup] cookie captured: {'yes' if self._cookie_value else 'NO'}")

            # 3. Verify cookie works on a GET
            check = await client.get(f"{self.base_url}/rest/workflows")
            print(f"[n8n setup] GET /rest/workflows → {check.status_code}: {check.text[:200]}")

    async def _req(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers = {**self._cookie_headers(), **kwargs.pop("headers", {})}
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            return await client.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                **kwargs,
            )

    async def health_check(self) -> bool:
        try:
            resp = await self._req("GET", "/healthz")
            return resp.status_code == 200
        except Exception:
            return False

    async def import_workflow(self, workflow_json: dict) -> dict:
        payload = dict(workflow_json)
        payload.pop("id", None)
        if "settings" not in payload:
            payload["settings"] = {"executionOrder": "v1"}
        resp = await self._req("POST", "/rest/workflows", json=payload)
        print(f"[n8n] POST /rest/workflows → {resp.status_code}: {resp.text[:300]}")
        if not resp.is_success:
            raise Exception(f"n8n {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        return data.get("data", data)

    async def activate_workflow(self, workflow_id: str) -> bool:
        resp = await self._req(
            "PATCH", f"/rest/workflows/{workflow_id}",
            json={"active": True},
        )
        print(f"[n8n] PATCH /rest/workflows/{workflow_id} → {resp.status_code}")
        return resp.is_success

    async def trigger_webhook_test(self, webhook_path: str, mock_payload: dict) -> dict:
        # An *active* workflow registers its production webhook at /webhook/{path}.
        # /webhook-test/{path} only responds while the editor is actively listening,
        # so hit production first and fall back to test. Best-effort: never raise —
        # the caller locates the resulting execution by polling /rest/executions.
        for prefix in ("/webhook", "/webhook-test"):
            try:
                resp = await self._req("POST", f"{prefix}/{webhook_path}", json=mock_payload)
                print(f"[n8n] POST {prefix}/{webhook_path} → {resp.status_code}")
                if resp.is_success:
                    return resp.json() if resp.text else {}
            except Exception as e:
                print(f"[n8n] POST {prefix}/{webhook_path} failed: {e}")
        return {}

    async def get_workflow(self, workflow_id: str) -> dict:
        resp = await self._req("GET", f"/rest/workflows/{workflow_id}")
        if not resp.is_success:
            raise Exception(f"n8n {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return data.get("data", data)

    async def execute_workflow(self, workflow_id: str, mock_payload: Optional[dict] = None) -> str:
        """Run a deployed workflow manually with mock data.

        n8n won't manually run a trigger-based workflow that has no pinned data —
        it returns ``waitingForWebhook`` instead of executing. So we (1) pin the
        mock payload onto the trigger node and (2) make every node continue past
        errors (credential-less Slack/Drive nodes would otherwise halt the run),
        then start the execution from the trigger.
        """
        full = await self.get_workflow(workflow_id)
        nodes = full.get("nodes", [])
        for node in nodes:
            node["onError"] = "continueRegularOutput"
            node["continueOnFail"] = True
            node["alwaysOutputData"] = True

        trigger = find_trigger_node(nodes)
        pin_data: dict = {}
        body: dict = {}
        if trigger:
            pin_data = {trigger["name"]: [{"json": mock_payload or {"test": True}}]}
            body["triggerToStartFrom"] = {"name": trigger["name"]}

        patch = await self._req(
            "PATCH", f"/rest/workflows/{workflow_id}",
            json={
                "nodes": nodes,
                "connections": full.get("connections", {}),
                "settings": full.get("settings", {"executionOrder": "v1"}),
                "pinData": pin_data,
            },
        )
        print(f"[n8n] PATCH (pinData) /rest/workflows/{workflow_id} → {patch.status_code}")

        # n8n occasionally reports a transient 5xx (e.g. it's still re-validating
        # the workflow right after the PATCH above) — retry the run a couple times.
        resp = None
        for attempt in range(3):
            resp = await self._req("POST", f"/rest/workflows/{workflow_id}/run", json=body)
            print(f"[n8n] POST /rest/workflows/{workflow_id}/run → {resp.status_code}: {resp.text[:200]}")
            if resp.is_success:
                break
            if resp.status_code >= 500 and attempt < 2:
                await asyncio.sleep(1.5)
                continue
            break
        if resp is None or not resp.is_success:
            code = resp.status_code if resp is not None else "??"
            text = resp.text[:500] if resp is not None else ""
            raise Exception(f"n8n {code}: {text}")
        inner = resp.json().get("data", {})
        return str(inner.get("executionId") or inner.get("id") or "")

    async def get_execution(self, execution_id: str) -> dict:
        resp = await self._req("GET", f"/rest/executions/{execution_id}")
        if not resp.is_success:
            raise Exception(f"n8n {resp.status_code}: {resp.text[:300]}")
        execution = resp.json().get("data", resp.json())
        # The nested `data` field is flatted-encoded — decode to plain JSON so
        # callers can read data.resultData.runData directly.
        raw = execution.get("data")
        if isinstance(raw, str):
            try:
                execution["data"] = flatted_loads(raw)
            except Exception as e:
                print(f"[n8n] failed to decode execution data: {e}")
                execution["data"] = {}
        return execution

    async def delete_workflow(self, workflow_id: str) -> bool:
        # n8n 2.x refuses to delete a workflow that isn't archived, so archive
        # first (idempotent enough — ignore its failure) then delete.
        archive = await self._req("POST", f"/rest/workflows/{workflow_id}/archive", json={})
        print(f"[n8n] POST /rest/workflows/{workflow_id}/archive → {archive.status_code}")
        resp = await self._req("DELETE", f"/rest/workflows/{workflow_id}")
        print(f"[n8n] DELETE /rest/workflows/{workflow_id} → {resp.status_code}: {resp.text[:200]}")
        if not resp.is_success:
            raise Exception(f"n8n {resp.status_code}: {resp.text[:300]}")
        return True

    async def list_workflows(self) -> list:
        resp = await self._req("GET", "/rest/workflows")
        if not resp.is_success:
            raise Exception(f"n8n {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        if isinstance(data, list):
            return data
        inner = data.get("data", [])
        return inner if isinstance(inner, list) else []

    async def list_executions_for_workflow(self, workflow_id: str) -> list:
        resp = await self._req(
            "GET", "/rest/executions",
            params={"workflowId": workflow_id, "limit": 1},
        )
        if not resp.is_success:
            return []
        data = resp.json()
        if isinstance(data, list):
            return data
        inner = data.get("data", [])
        return inner if isinstance(inner, list) else []


n8n = N8NClient()
