import { useEffect, useState } from "react";
import { getEvaluationReport, type EvaluationReportResponse } from "./api";

const labels: Record<string, string> = {
  raw_ranking_recall_at_3: "Raw recall@3",
  raw_ranking_mrr: "Raw mean reciprocal rank",
  supported_grounded_answer_contract_accuracy: "Supported answer contract",
  unsupported_false_acceptance_rate: "Unsupported false acceptance",
  unsupported_safe_handoff_rate: "Unsupported safe handoff",
  citation_visibility_accuracy: "Citation and visibility validity",
  evidence_visibility_accuracy: "Evidence visibility",
  wrong_version_exposure: "Wrong-version exposure",
};

export default function EvaluationReport({ sessionId }: { sessionId: string }) {
  const [result, setResult] = useState<EvaluationReportResponse | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setResult(null); setError("");
    getEvaluationReport(sessionId, controller.signal).then(
      value => { if (!controller.signal.aborted) setResult(value); },
      () => { if (!controller.signal.aborted) setError("Evaluation report could not be loaded."); },
    );
    return () => controller.abort();
  }, [sessionId, attempt]);

  if (error) return <div role="alert">{error} <button className="btn" onClick={() => setAttempt(n => n + 1)}>Retry</button></div>;
  if (!result) return <p role="status">Loading evaluation evidence…</p>;
  if (!result.report) return <p role="status">Evaluation evidence is unavailable.</p>;
  const { report } = result;
  return <section className="card pad stack" aria-labelledby="evaluation-report-title">
    <h2 id="evaluation-report-title" className="section-title">Synthetic benchmark results</h2>
    <p className="helper">{result.status === "historical" ? "Historical: source or corpus has changed. " : "Matches the evaluated source and corpus. "}
      Measured {report.measurement_time_utc}; {report.suite}, {report.case_count} cases ({report.supported_case_count} supported).
      Retrieval: {report.retrieval_mode}; generation: {report.generation_mode}.</p>
    <p className="helper">Development evidence only; answer-contract accuracy is not factual-completeness or model qualification.</p>
    {Object.entries(report.metrics).map(([key, metric]) => <div className="kv" key={key}>
      <span className="key">{labels[key] || key}</span>
      <span className="val">{(metric.value * 100).toFixed(1)}% ({metric.numerator}/{metric.denominator})</span>
    </div>)}
    <p className="helper">Source SHA-256: {report.source_sha256} · Corpus/labels SHA-256: {report.corpus_labels_sha256}</p>
  </section>;
}
