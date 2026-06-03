"""Unit tests for the AI generator's JSON extraction + repair logic.

These run offline (no OpenRouter call) — they cover the fragile part: turning a
model's free-form reply into valid, normalised n8n workflow JSON.

    pytest tests/test_ai_generator.py
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from ai_generator import extract_json, normalise_workflow, LLMError  # noqa: E402


def _valid_workflow() -> dict:
    return {
        "name": "Demo",
        "nodes": [
            {"id": "a", "name": "Webhook", "type": "n8n-nodes-base.webhook",
             "typeVersion": 1, "position": [100, 300], "parameters": {}},
        ],
        "connections": {},
        "settings": {"executionOrder": "v1"},
    }


def test_extract_plain_json():
    text = json.dumps(_valid_workflow())
    assert extract_json(text)["name"] == "Demo"


def test_extract_from_markdown_fences():
    text = "Here is your workflow:\n```json\n" + json.dumps(_valid_workflow()) + "\n```\nEnjoy!"
    assert extract_json(text)["nodes"][0]["name"] == "Webhook"


def test_extract_from_surrounding_prose():
    text = "Sure! " + json.dumps(_valid_workflow()) + " Let me know if you need changes."
    assert "nodes" in extract_json(text)


def test_extract_empty_raises():
    with pytest.raises(LLMError):
        extract_json("")


def test_extract_no_json_raises():
    with pytest.raises(LLMError):
        extract_json("I cannot help with that.")


def test_extract_invalid_json_raises():
    with pytest.raises(LLMError):
        extract_json("{ this is : not valid json, }")


def test_normalise_fills_missing_fields():
    wf = normalise_workflow({"nodes": [{"name": "Start", "type": "n8n-nodes-base.webhook"}]})
    node = wf["nodes"][0]
    assert node["id"] == "Start"
    assert node["typeVersion"] == 1
    assert node["parameters"] == {}
    assert isinstance(node["position"], list) and len(node["position"]) == 2
    assert wf["connections"] == {}
    assert wf["settings"] == {"executionOrder": "v1"}
    assert wf["name"]


def test_normalise_unwraps_nested_workflow():
    wrapped = {"workflow": _valid_workflow()}
    assert normalise_workflow(wrapped)["nodes"][0]["name"] == "Webhook"


def test_normalise_assigns_incremental_positions():
    wf = normalise_workflow({"nodes": [
        {"name": "A", "type": "n8n-nodes-base.webhook"},
        {"name": "B", "type": "n8n-nodes-base.set"},
    ]})
    assert wf["nodes"][0]["position"][0] != wf["nodes"][1]["position"][0]


def test_normalise_rejects_no_nodes():
    with pytest.raises(LLMError):
        normalise_workflow({"name": "empty"})


def test_normalise_rejects_non_object():
    with pytest.raises(LLMError):
        normalise_workflow([1, 2, 3])


def _link(target="B"):
    return {"node": target, "type": "main", "index": 0}


def test_normalise_connections_wraps_shallow_main():
    # Model emits main: [{...}] — one level too shallow.
    wf = normalise_workflow({
        "nodes": [{"name": "A", "type": "n8n-nodes-base.webhook"}],
        "connections": {"A": {"main": [_link()]}},
    })
    assert wf["connections"]["A"]["main"] == [[_link()]]


def test_normalise_connections_wraps_dict_main():
    wf = normalise_workflow({
        "nodes": [{"name": "A", "type": "n8n-nodes-base.webhook"}],
        "connections": {"A": {"main": _link()}},
    })
    assert wf["connections"]["A"]["main"] == [[_link()]]


def test_normalise_connections_preserves_correct_shape():
    correct = [[_link("B")], [_link("C")]]  # e.g. an IF node's two branches
    wf = normalise_workflow({
        "nodes": [{"name": "A", "type": "n8n-nodes-base.if"}],
        "connections": {"A": {"main": [[_link("B")], [_link("C")]]}},
    })
    assert wf["connections"]["A"]["main"] == correct
