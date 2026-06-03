import { useMemo } from "react";
import ReactFlow, {
  Background,
  Controls,
  BackgroundVariant,
  Handle,
  Position,
  type NodeProps,
} from "reactflow";
import "reactflow/dist/style.css";
import { parseN8NWorkflow, applyExecutionResults } from "../utils/n8nParser";
import type { WorkflowNodeData, N8NWorkflow } from "../utils/n8nParser";

interface ExecutionResults {
  node_results: Record<string, { status: string; output_summary: string }>;
}

interface WorkflowGraphProps {
  workflowJson: N8NWorkflow | null;
  executionResults: ExecutionResults | null;
}

function WorkflowNode({ data }: NodeProps<WorkflowNodeData>) {
  const borderColor =
    data.status === "success"
      ? "#22c55e"
      : data.status === "error"
      ? "#ef4444"
      : "#6366f1";

  return (
    <div
      style={{
        border: `2px solid ${borderColor}`,
        borderRadius: 10,
        background: "#1a1a24",
        padding: "10px 16px",
        minWidth: 160,
        maxWidth: 220,
        color: "#e2e2e8",
        fontSize: 13,
      }}
    >
      {/* Connection points so edges (and their arrows) attach left -> right. */}
      <Handle type="target" position={Position.Left} style={{ background: borderColor, border: "none" }} />
      <Handle type="source" position={Position.Right} style={{ background: borderColor, border: "none" }} />
      <div style={{ color: "#8888aa", fontSize: 11, marginBottom: 2, display: "flex", alignItems: "center", gap: 4 }}>
        <span>{data.icon}</span>
        <span>{data.nodeType}</span>
      </div>
      <div style={{ fontWeight: 700, marginBottom: data.status ? 6 : 0, wordBreak: "break-word" }}>
        {data.label}
      </div>
      {data.status === "success" && (
        <div style={{ color: "#22c55e", fontSize: 11 }}>● success</div>
      )}
      {data.status === "error" && (
        <div style={{ color: "#ef4444", fontSize: 11 }}>✗ error</div>
      )}
    </div>
  );
}

const nodeTypes = { workflowNode: WorkflowNode };

export default function WorkflowGraph({ workflowJson, executionResults }: WorkflowGraphProps) {
  const { nodes, edges } = useMemo(() => {
    if (!workflowJson) return { nodes: [], edges: [] };
    try {
      return parseN8NWorkflow(workflowJson);
    } catch {
      return { nodes: [], edges: [] };
    }
  }, [workflowJson]);

  const finalNodes = useMemo(() => {
    if (!executionResults?.node_results) return nodes;
    return applyExecutionResults(nodes, executionResults.node_results);
  }, [nodes, executionResults]);

  if (!workflowJson) {
    return (
      <div className="graph-panel rounded-xl border border-[var(--border)] h-[500px] flex items-center justify-center">
        <p className="text-[var(--text-muted)] text-sm">Paste JSON and click Visualise to see the graph</p>
      </div>
    );
  }

  return (
    <div className="graph-panel rounded-xl border border-[var(--border)] h-[500px]">
      <ReactFlow
        nodes={finalNodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        panOnDrag
        zoomOnScroll
      >
        <Background variant={BackgroundVariant.Dots} gap={24} size={1} color="#2e2e3e" />
        <Controls />
      </ReactFlow>
    </div>
  );
}
