import { useEffect, useRef, useState, type FormEvent } from "react";
import { previewPolicyAnswer, type PolicyPreviewResponse } from "./api";

export default function PolicyPreview({ sessionId }: { sessionId: string }) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<PolicyPreviewResponse | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    setQuery("");
    setResult(null);
    setError("");
    setBusy(false);
    return () => {
      active.current?.abort();
      active.current = null;
    };
  }, [sessionId]);

  async function run(event: FormEvent) {
    event.preventDefault();
    if (active.current || !query.trim()) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setResult(null);
    setError("");
    try {
      const response = await previewPolicyAnswer(sessionId, query.trim(), controller.signal);
      if (!controller.signal.aborted) setResult(response);
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(cause instanceof Error ? cause.message : "Policy preview unavailable.");
      }
    } finally {
      if (active.current === controller) active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="card pad stack" aria-busy={busy} aria-labelledby="policy-preview-title">
      <h2 id="policy-preview-title" className="section-title">Customer policy preview</h2>
      <p className="helper">Deterministic answers from customer-visible policy evidence. No external model calls.</p>
      <form className="stack" onSubmit={run}>
        <label className="field">
          Preview question
          <textarea className="input" rows={3} value={query} maxLength={500} required
            disabled={busy} onChange={event => setQuery(event.target.value)}
            placeholder="What should I do if my shipment is delayed?" />
        </label>
        <button className="btn primary" type="submit" disabled={busy || !query.trim()}>
          {busy ? "Checking policy…" : "Run policy preview"}
        </button>
      </form>
      {error && <div className="flag warning" role="alert">{error}</div>}
      {busy && <p className="helper" role="status">Retrieving policy evidence…</p>}
      {result && <div className="stack">
        <p className="helper">Retrieval: {result.retrieval_mode} · Generation: {result.generation_mode}</p>
        <p role="status">{result.grounded ? result.answer : result.retrieval_mode === "semantic_unavailable"
          ? "Policy retrieval is unavailable. Retry when the service is available; use human handoff meanwhile."
          : "No supported policy answer. Human handoff required."}</p>
        {result.evidence.map((item, index) => (
          <div className="source" key={JSON.stringify([item.document_id, item.document_version, item.section, item.release_id, index])}>
            <b>{item.section}</b>
            <p className="helper">{item.document_id} · {item.document_version} · {item.release_id}</p>
            <p className="helper">Retrieval score: {item.score.toFixed(3)}{result.citation_ids.includes("evidence-" + (index + 1)) ? " · Cited" : ""}</p>
            <p>{item.text}</p>
          </div>
        ))}
      </div>}
    </section>
  );
}
