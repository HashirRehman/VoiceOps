"""Natural-language → n8n workflow JSON, via an open-weight model on OpenRouter.

OpenRouter exposes an OpenAI-compatible chat API. We default to a free,
open-source coder model (good at emitting structured JSON) and let the model be
overridden by env. The model's reply is extracted, parsed, and normalised so the
result is always valid n8n JSON that both the React Flow parser and n8n accept.
"""
import asyncio
import json
import os
import re

import httpx

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
# OPENROUTER_MODEL may be a comma-separated fallback chain — the free tier is a
# shared pool that's frequently rate-limited, so we try several open-weight
# models in order. Pick free ones from https://openrouter.ai/models?max_price=0
_DEFAULT_MODELS = (
    "openai/gpt-oss-120b:free,"
    "openai/gpt-oss-20b:free,"
    "qwen/qwen3-coder:free,"
    "meta-llama/llama-3.3-70b-instruct:free,"
    "qwen/qwen3-next-80b-a3b-instruct:free,"
    "google/gemma-4-31b-it:free"
)
OPENROUTER_MODELS = [
    m.strip()
    for m in os.environ.get("OPENROUTER_MODEL", _DEFAULT_MODELS).split(",")
    if m.strip()
]
# Status codes worth retrying / falling back on (transient upstream capacity).
_TRANSIENT = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Raised for configuration / upstream problems the user should act on."""


SYSTEM_PROMPT = """You are an expert n8n workflow author. Given a plain-English \
description, output ONE valid n8n workflow as JSON and NOTHING else — no prose, \
no markdown fences.

The JSON must have exactly this shape:
{
  "name": "<short title>",
  "nodes": [
    {
      "id": "<unique-id>",
      "name": "<Human Readable Node Name>",
      "type": "n8n-nodes-base.<nodeType>",
      "typeVersion": 1,
      "position": [x, y],
      "parameters": { }
    }
  ],
  "connections": {
    "<Source Node Name>": {
      "main": [[{ "node": "<Target Node Name>", "type": "main", "index": 0 }]]
    }
  },
  "settings": { "executionOrder": "v1" }
}

Rules:
- Every workflow starts with a trigger node (e.g. n8n-nodes-base.webhook,
  n8n-nodes-base.gmailTrigger, n8n-nodes-base.scheduleTrigger, n8n-nodes-base.manualTrigger).
- Use real n8n-nodes-base.* node types. Common ones: webhook, httpRequest, gmail,
  gmailTrigger, googleDrive, slack, set, if, code, scheduleTrigger, noOp.
- Connections are keyed by the source node's NAME (not id). An IF node has two
  outputs: connections[ifName].main[0] is the true branch, main[1] is the false branch.
  Each link uses "index": 0 (the index is the INPUT index of the target, not the output).
- Lay nodes left-to-right: first node at [100, 300], each next node +260 on x.
  Put parallel branches at different y (e.g. 150 and 450).
- Keep "parameters" MINIMAL and valid. Prefer leaving parameters as {} and letting
  n8n apply defaults rather than guessing fields — wrong/invalid parameters make the
  workflow unexecutable. Only set a parameter when you are sure of its exact name.
- For an IF node (typeVersion 1), conditions are grouped by value type, e.g.:
  "parameters": { "conditions": { "boolean": [ { "value1": "={{ $json.urgent }}", "value2": true } ] } }
- Use n8n expressions in the "={{ ... }}" form (note the leading =).
- Output ONLY the JSON object."""


def extract_json(text: str) -> dict:
    """Pull a JSON object out of a model reply that may include fences/prose."""
    if not text or not text.strip():
        raise LLMError("Model returned an empty response")

    # Strip ```json ... ``` or ``` ... ``` fences if present.
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text

    # Fall back to the outermost { ... } span.
    start, end = candidate.find("{"), candidate.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise LLMError("No JSON object found in the model response")

    snippet = candidate[start : end + 1]
    try:
        return json.loads(snippet)
    except json.JSONDecodeError as e:
        raise LLMError(f"Model produced invalid JSON: {e}")


def normalise_workflow(wf: dict) -> dict:
    """Coerce a model-produced workflow into something n8n + the UI accept.

    Small models occasionally omit ids/positions or wrap the workflow under a
    key — repair what we safely can and reject what we can't.
    """
    if not isinstance(wf, dict):
        raise LLMError("Generated workflow is not a JSON object")

    # Some models wrap the result, e.g. {"workflow": {...}}.
    if "nodes" not in wf:
        for key in ("workflow", "data", "result"):
            if isinstance(wf.get(key), dict) and "nodes" in wf[key]:
                wf = wf[key]
                break

    nodes = wf.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise LLMError("Generated workflow has no nodes")

    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise LLMError("A generated node is not an object")
        name = node.get("name") or node.get("id") or f"Node {i + 1}"
        node["name"] = name
        node.setdefault("id", name)
        node.setdefault("type", "n8n-nodes-base.noOp")
        node.setdefault("typeVersion", 1)
        node.setdefault("parameters", {})
        pos = node.get("position")
        if not (isinstance(pos, list) and len(pos) == 2):
            node["position"] = [100 + i * 260, 300]

    wf["connections"] = _normalise_connections(wf.get("connections"))
    wf.setdefault("name", "Generated Workflow")
    wf.setdefault("settings", {"executionOrder": "v1"})
    return wf


def _normalise_connections(connections) -> dict:
    """Force n8n's doubly-nested `main` shape: list-of-outputs of list-of-links.

    Models commonly emit `main: [{...}]` (one level too shallow) or `main: {...}`,
    which breaks both n8n and the React Flow edge parser. Coerce to `main: [[{...}]]`.
    """
    if not isinstance(connections, dict):
        return {}
    for outputs in connections.values():
        if not isinstance(outputs, dict):
            continue
        main = outputs.get("main")
        if main is None:
            continue
        if isinstance(main, dict):  # a single link object
            main = [main]
        if not isinstance(main, list):
            outputs["main"] = []
            continue
        fixed = []
        for group in main:
            if isinstance(group, dict):       # single link -> wrap in a group
                fixed.append([group])
            elif isinstance(group, list):     # already a group of links
                fixed.append(group)
            else:
                fixed.append([])
        outputs["main"] = fixed
    return connections


async def _call_model(client: httpx.AsyncClient, model: str, messages: list) -> str:
    """One chat-completion call. Returns content, or raises LLMError.

    Retries a couple of times on transient (rate-limit / capacity) errors before
    giving up on this model so the caller can fall back to the next one.
    """
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        # Optional attribution headers OpenRouter recommends.
        "HTTP-Referer": "http://localhost:5173",
        "X-Title": "VoiceOps Sandbox",
    }
    body = {"model": model, "temperature": 0.2, "messages": messages}

    last = ""
    for attempt in range(3):
        resp = await client.post(OPENROUTER_URL, headers=headers, json=body)
        if resp.status_code == 401:
            raise LLMError("OpenRouter rejected the API key (401). Check OPENROUTER_API_KEY.")
        if resp.is_success:
            data = resp.json()
            try:
                return data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                raise LLMError(f"Unexpected OpenRouter response: {json.dumps(data)[:200]}")
        last = f"{resp.status_code}: {resp.text[:200]}"
        if resp.status_code in _TRANSIENT and attempt < 2:
            await asyncio.sleep(1.5 * (attempt + 1))
            continue
        break
    raise LLMError(f"OpenRouter error {last}")


async def generate_n8n_workflow(prompt: str) -> dict:
    if not prompt or not prompt.strip():
        raise LLMError("Describe the workflow you want to generate")
    if not OPENROUTER_API_KEY:
        raise LLMError(
            "OPENROUTER_API_KEY is not set. Create a free key at "
            "https://openrouter.ai/keys and add it to your .env, then restart."
        )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Build an n8n workflow that: {prompt.strip()}"},
    ]

    errors = []
    async with httpx.AsyncClient(timeout=90) as client:
        for model in OPENROUTER_MODELS:
            try:
                content = await _call_model(client, model, messages)
                return normalise_workflow(extract_json(content))
            except LLMError as e:
                # Bad/empty JSON or transient model failure — try the next model.
                errors.append(f"{model.split('/')[-1]} → {e}")
                continue

    raise LLMError(
        "All free models were unavailable (the OpenRouter free tier is shared and "
        "frequently rate-limited). Try again shortly, or set OPENROUTER_MODEL to "
        "another free model. Details: " + " | ".join(errors)
    )
