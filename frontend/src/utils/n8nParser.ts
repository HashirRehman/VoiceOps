import { MarkerType } from "reactflow";
import type { Node, Edge } from "reactflow";

export interface N8NWorkflow {
  nodes?: N8NNode[];
  connections?: Record<string, N8NConnections>;
  name?: string;
}

interface N8NNode {
  name: string;
  type: string;
  position: [number, number];
  parameters?: Record<string, unknown>;
  [key: string]: unknown;
}

interface N8NConnection {
  node: string;
  type: string;
  index: number;
}

type N8NConnections = {
  main?: N8NConnection[][];
};

export interface WorkflowNodeData {
  label: string;
  type: string;
  nodeType: string;
  icon: string;
  status?: "success" | "error" | "pending";
  outputSummary?: string;
}

const NODE_ICONS: Record<string, string> = {
  webhook: "🔗",
  gmail: "📧",
  gmailTrigger: "📧",
  googleDrive: "📁",
  slack: "💬",
  httpRequest: "🌐",
  code: "💻",
  if: "🔀",
  set: "✏️",
};

export function extractNodeType(fullType: string): string {
  return fullType.replace("n8n-nodes-base.", "").replace("@n8n/n8n-nodes-langchain.", "");
}

function getIcon(nodeType: string): string {
  return NODE_ICONS[nodeType] ?? "⚙️";
}

export function parseN8NWorkflow(workflowJson: N8NWorkflow): {
  nodes: Node<WorkflowNodeData>[];
  edges: Edge[];
} {
  const rawNodes: N8NNode[] = workflowJson.nodes ?? [];
  const connections: Record<string, N8NConnections> = workflowJson.connections ?? {};

  const nodes: Node<WorkflowNodeData>[] = rawNodes.map((n) => {
    const nodeType = extractNodeType(n.type);
    return {
      id: n.name,
      type: "workflowNode",
      position: { x: n.position[0], y: n.position[1] },
      data: {
        label: n.name,
        type: n.type,
        nodeType,
        icon: getIcon(nodeType),
      },
    };
  });

  const edges: Edge[] = [];
  for (const [sourceName, conn] of Object.entries(connections)) {
    const outputs = conn.main ?? [];
    for (const outputGroup of outputs) {
      for (const target of outputGroup) {
        edges.push({
          id: `e-${sourceName}-${target.node}`,
          source: sourceName,
          target: target.node,
          animated: true,
          style: { stroke: "#6366f1", strokeWidth: 2 },
          markerEnd: { type: MarkerType.ArrowClosed, color: "#6366f1", width: 20, height: 20 },
        });
      }
    }
  }

  return { nodes, edges };
}

export function applyExecutionResults(
  nodes: Node<WorkflowNodeData>[],
  nodeResults: Record<string, { status: string; output_summary: string }>
): Node<WorkflowNodeData>[] {
  return nodes.map((node) => {
    const result = nodeResults[node.data.label];
    if (!result) {
      return { ...node, data: { ...node.data, status: "pending" } };
    }
    return {
      ...node,
      data: {
        ...node.data,
        status: result.status === "success" ? "success" : "error",
        outputSummary: result.output_summary,
      },
    };
  });
}
