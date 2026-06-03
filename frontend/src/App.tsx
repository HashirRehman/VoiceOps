import { useState } from "react";
import axios from "axios";
import JsonInput from "./components/JsonInput";
import WorkflowGraph from "./components/WorkflowGraph";
import ExecutionPanel from "./components/ExecutionPanel";

const API = "http://localhost:8000";

type Status = "idle" | "deploying" | "running" | "done" | "error";

interface ExecutionResult {
  execution_id: string;
  status: string;
  node_results: Record<string, { status: string; output_summary: string }>;
  finished_at?: string | null;
}

function generateMockPayload(workflowJson: Record<string, unknown>): Record<string, unknown> {
  const nodes = (workflowJson.nodes as Array<{ type?: string }>) ?? [];
  for (const node of nodes) {
    const t = (node.type ?? "").toLowerCase();
    if (t.includes("webhook")) {
      return { body: { test: true, timestamp: new Date().toISOString() } };
    }
    if (t.includes("gmail") || t.includes("email")) {
      return { from: "test@example.com", subject: "Test Email", body: "Mock email body" };
    }
  }
  return {};
}

export default function App() {
  const [workflowJson, setWorkflowJson] = useState<Record<string, unknown> | null>(null);
  const [executionResults, setExecutionResults] = useState<ExecutionResult | null>(null);
  const [deployedWorkflowId, setDeployedWorkflowId] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("idle");
  const [statusMessage, setStatusMessage] = useState<string>("");
  const [activeAction, setActiveAction] = useState<"visualize" | "deploy" | null>(null);

  function onVisualize(json: object) {
    setWorkflowJson(json as Record<string, unknown>);
    setExecutionResults(null);
    setStatus("idle");
    setStatusMessage("");
  }

  // Natural language -> n8n workflow JSON via the backend (OpenRouter).
  // Returns the workflow object so JsonInput can fill the textarea + auto-visualise.
  async function onGenerate(prompt: string): Promise<object> {
    const res = await axios.post(`${API}/workflow/generate`, { prompt });
    return res.data.workflow_json;
  }

  async function onDeploy(json: object) {
    const wf = json as Record<string, unknown>;
    setWorkflowJson(wf);
    setExecutionResults(null);
    setActiveAction("deploy");
    setStatus("deploying");
    setStatusMessage("Deploying workflow to n8n...");

    let workflowId: string;
    try {
      const deployRes = await axios.post(`${API}/workflow/deploy`, { workflow_json: wf });
      workflowId = deployRes.data.workflow_id;
      setDeployedWorkflowId(workflowId);
      setStatus("running");
      setStatusMessage(`Deployed "${deployRes.data.name}" — running test...`);
    } catch (e: unknown) {
      const msg = axios.isAxiosError(e)
        ? e.response?.data?.detail ?? e.message
        : String(e);
      setStatus("error");
      setStatusMessage(`Deploy failed: ${msg}`);
      setActiveAction(null);
      return;
    }

    try {
      const mockPayload = generateMockPayload(wf);
      const runRes = await axios.post(`${API}/workflow/run`, {
        workflow_id: workflowId,
        mock_payload: mockPayload,
      });
      setExecutionResults(runRes.data);
      setStatus("done");
      setStatusMessage("Test run complete.");
    } catch (e: unknown) {
      const msg = axios.isAxiosError(e)
        ? e.response?.data?.detail ?? e.message
        : String(e);
      setStatus("error");
      setStatusMessage(`Run failed: ${msg}`);
    } finally {
      setActiveAction(null);
    }
  }

  const loading = status === "deploying" || status === "running";

  const statusColors: Record<Status, string> = {
    idle: "text-[var(--text-muted)]",
    deploying: "text-[var(--accent)]",
    running: "text-[var(--accent)]",
    done: "text-[var(--success)]",
    error: "text-[var(--error)]",
  };

  return (
    <div className="min-h-screen bg-[var(--bg)] flex flex-col">
      {/* Top bar */}
      <header className="border-b border-[var(--border)] px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-lg font-bold text-[var(--text)]">⚡ VoiceOps Sandbox</span>
        </div>
        {statusMessage && (
          <span className={`text-sm ${statusColors[status]} flex items-center gap-2`}>
            {loading && (
              <svg className="animate-spin h-3 w-3" viewBox="0 0 24 24" fill="none">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
              </svg>
            )}
            {statusMessage}
          </span>
        )}
        {deployedWorkflowId && (
          <span className="text-xs text-[var(--text-muted)]">
            Workflow ID: {deployedWorkflowId}
          </span>
        )}
      </header>

      {/* Main layout */}
      <main className="flex-1 grid grid-cols-[40%_60%] gap-4 p-6 overflow-hidden">
        {/* Left panel */}
        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 flex flex-col overflow-y-auto">
          <JsonInput
            onVisualize={onVisualize}
            onDeploy={onDeploy}
            onGenerate={onGenerate}
            loading={loading}
            activeAction={activeAction}
          />
        </div>

        {/* Right panel */}
        <div className="flex flex-col gap-0 overflow-y-auto">
          <WorkflowGraph
            workflowJson={workflowJson}
            executionResults={executionResults}
          />
          <ExecutionPanel
            executionResults={executionResults}
            status={status}
          />
        </div>
      </main>
    </div>
  );
}
