interface NodeResult {
  status: string;
  output_summary: string;
}

interface ExecutionResults {
  execution_id: string;
  status: string;
  node_results: Record<string, NodeResult>;
  finished_at?: string | null;
}

interface ExecutionPanelProps {
  executionResults: ExecutionResults | null;
  status: string;
}

export default function ExecutionPanel({ executionResults, status }: ExecutionPanelProps) {
  if (!executionResults) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 mt-3">
        <p className="text-[var(--text-muted)] text-sm text-center py-4">
          Run a test to see results here.
        </p>
      </div>
    );
  }

  const entries = Object.entries(executionResults.node_results);

  return (
    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 mt-3">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold text-[var(--text)]">Execution Results</h3>
        <div className="flex items-center gap-2">
          <span className="text-xs text-[var(--text-muted)]">ID: {executionResults.execution_id}</span>
          <StatusBadge status={executionResults.status} />
        </div>
      </div>

      {entries.length === 0 ? (
        <p className="text-[var(--text-muted)] text-sm text-center py-2">No node results available.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="border-b border-[var(--border)]">
                <th className="text-left py-2 pr-4 text-[var(--text-muted)] font-medium">Node Name</th>
                <th className="text-left py-2 pr-4 text-[var(--text-muted)] font-medium w-24">Status</th>
                <th className="text-left py-2 text-[var(--text-muted)] font-medium">Output</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(([nodeName, result]) => (
                <tr key={nodeName} className="border-b border-[var(--border)]/40 last:border-0">
                  <td className="py-2 pr-4 text-[var(--text)] font-medium">{nodeName}</td>
                  <td className="py-2 pr-4">
                    <StatusBadge status={result.status} small />
                  </td>
                  <td className="py-2 text-[var(--text-muted)] font-mono text-xs break-all">
                    {result.output_summary || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {executionResults.finished_at && (
        <p className="text-xs text-[var(--text-muted)] mt-3">
          Finished: {new Date(executionResults.finished_at).toLocaleString()}
        </p>
      )}
    </div>
  );
}

function StatusBadge({ status, small }: { status: string; small?: boolean }) {
  const isSuccess = status === "success";
  const isError = status === "error";
  const base = small ? "text-xs px-1.5 py-0.5 rounded" : "text-xs px-2 py-1 rounded-md font-medium";

  if (isSuccess) {
    return <span className={`${base} bg-[var(--success)]/15 text-[var(--success)]`}>✅ ok</span>;
  }
  if (isError) {
    return <span className={`${base} bg-[var(--error)]/15 text-[var(--error)]`}>❌ err</span>;
  }
  return <span className={`${base} bg-[var(--border)] text-[var(--text-muted)]`}>{status}</span>;
}
