import { useRef, useState } from "react";

// Minimal typing for the browser's Web Speech API (not in lib.dom by default).
type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
};
function getSpeechRecognition(): (new () => SpeechRecognitionLike) | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

interface JsonInputProps {
  onVisualize: (json: object) => void;
  onDeploy: (json: object) => void;
  onGenerate: (prompt: string) => Promise<object>;
  loading: boolean;
  activeAction?: "visualize" | "deploy" | null;
}

export default function JsonInput({ onVisualize, onDeploy, onGenerate, loading, activeAction }: JsonInputProps) {
  const [raw, setRaw] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [aiPrompt, setAiPrompt] = useState("");
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const speechSupported = typeof window !== "undefined" && getSpeechRecognition() !== null;

  function handleMic() {
    if (listening) {
      recognitionRef.current?.stop();
      return;
    }
    const SR = getSpeechRecognition();
    if (!SR) {
      setGenError("Voice input isn't supported in this browser (try Chrome/Edge).");
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    rec.continuous = false;
    rec.interimResults = false;
    rec.onresult = (e) => {
      const transcript = Array.from(e.results)
        .map((r) => r[0].transcript)
        .join(" ")
        .trim();
      setAiPrompt((prev) => (prev ? prev.trim() + " " : "") + transcript);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setGenError(null);
    setListening(true);
    rec.start();
  }

  async function handleGenerate() {
    if (!aiPrompt.trim()) {
      setGenError("Describe the workflow you want first.");
      return;
    }
    setGenError(null);
    setGenerating(true);
    try {
      const json = await onGenerate(aiPrompt);
      setRaw(JSON.stringify(json, null, 2));
      setError(null);
      onVisualize(json); // auto-render the generated graph
    } catch (e: unknown) {
      // Surface the backend's detail message (missing key, bad model output, etc.).
      const detail =
        (e as { response?: { data?: { detail?: string } }; message?: string })?.response?.data
          ?.detail ?? (e as { message?: string })?.message;
      setGenError(detail ?? "Generation failed.");
    } finally {
      setGenerating(false);
    }
  }

  function parse(): object | null {
    if (!raw.trim()) {
      setError("Paste a workflow JSON first.");
      return null;
    }
    try {
      const parsed = JSON.parse(raw);
      setError(null);
      return parsed;
    } catch (e) {
      setError("Invalid JSON — " + (e instanceof Error ? e.message : String(e)));
      return null;
    }
  }

  function handleVisualize() {
    const json = parse();
    if (json) onVisualize(json);
  }

  function handleDeploy() {
    const json = parse();
    if (json) onDeploy(json);
  }

  return (
    <div className="flex flex-col gap-3 h-full">
      {/* AI generation */}
      <div className="rounded-lg border border-[var(--accent)]/40 bg-[var(--accent)]/5 p-3 flex flex-col gap-2">
        <label className="text-sm font-semibold text-[var(--text)] flex items-center gap-1.5">
          ✨ Generate with AI
        </label>
        <textarea
          className="w-full rounded-md border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] text-sm p-2 resize-none focus:outline-none focus:border-[var(--accent)] placeholder:text-[var(--text-muted)]"
          placeholder="Describe a workflow, e.g. “When a webhook is called, post the body to Slack”"
          value={aiPrompt}
          onChange={(e) => setAiPrompt(e.target.value)}
          rows={2}
          disabled={generating}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") handleGenerate();
          }}
        />
        {genError && <p className="text-xs text-[var(--error)]">{genError}</p>}
        <div className="flex items-center gap-2">
          <button
            onClick={handleGenerate}
            disabled={generating}
            className="flex items-center justify-center gap-2 px-3 py-1.5 rounded-md bg-[var(--accent)] text-white font-medium text-sm hover:bg-[var(--accent)]/90 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {generating ? (
              <>
                <Spinner /> Generating…
              </>
            ) : (
              "✨ Generate"
            )}
          </button>
          {speechSupported && (
            <button
              onClick={handleMic}
              disabled={generating}
              title={listening ? "Stop listening" : "Dictate your workflow"}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md border text-sm font-medium transition-colors disabled:opacity-50 ${
                listening
                  ? "border-[var(--error)] text-[var(--error)] bg-[var(--error)]/10 animate-pulse"
                  : "border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--accent)] hover:text-[var(--accent)]"
              }`}
            >
              🎤 {listening ? "Listening…" : "Speak"}
            </button>
          )}
        </div>
      </div>

      <h2 className="text-lg font-semibold text-[var(--text)]">Workflow JSON</h2>

      <textarea
        className="flex-1 min-h-[420px] w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] font-mono text-sm p-3 resize-none focus:outline-none focus:border-[var(--accent)] placeholder:text-[var(--text-muted)]"
        placeholder="Paste your n8n workflow JSON here..."
        value={raw}
        onChange={(e) => setRaw(e.target.value)}
        rows={20}
        spellCheck={false}
      />

      {error && (
        <p className="text-sm text-[var(--error)] bg-[var(--error)]/10 border border-[var(--error)]/30 rounded px-3 py-2">
          {error}
        </p>
      )}

      <div className="flex gap-2">
        <button
          onClick={handleVisualize}
          disabled={loading}
          className="flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-lg border border-[var(--accent)] text-[var(--accent)] font-medium text-sm hover:bg-[var(--accent)]/10 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          {loading && activeAction === "visualize" ? <Spinner /> : "👁 Visualise"}
        </button>

        <button
          onClick={handleDeploy}
          disabled={loading}
          className="flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-[var(--accent)] text-white font-medium text-sm hover:bg-[var(--accent)]/90 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          {loading && activeAction === "deploy" ? <Spinner /> : "🚀 Deploy & Test"}
        </button>
      </div>
    </div>
  );
}

function Spinner() {
  return (
    <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24" fill="none">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
    </svg>
  );
}
