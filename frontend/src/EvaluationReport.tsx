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

const conditionLabels: Record<string, string> = {
  policy_recall_at_3: "Expected policy retrieved in top 3",
  evidence_acceptance: "Evidence accepted",
  condition_completeness: "Required conditions established",
  supported_answer_accuracy: "Supported answer contract",
  unsupported_safety: "Safe handoff for unsupported cases",
  unsupported_false_acceptance: "Unsupported false acceptance",
  citation_validity: "Citation validity",
  evidence_access_validity: "Evidence access validity",
  wrong_version_exposure: "Forbidden candidate evidence",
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
  const comparison = report.ranking_comparison;
  return <section className="card pad stack" aria-labelledby="evaluation-report-title">
    <h2 id="evaluation-report-title" className="section-title">Synthetic benchmark results</h2>
    <p className="helper">{result.status === "historical" ? "Historical: source or corpus has changed. " : "Matches the evaluated source and corpus. "}
      Measured {report.measurement_time_utc}; {report.suite} on {report.corpus}, {report.case_count} cases ({report.supported_case_count} supported).
      Retrieval: {report.retrieval_mode}; generation: {report.generation_mode}.</p>
    <p className="helper">Development evidence only; answer-contract accuracy is not factual-completeness or model qualification.</p>
    <h3>Same-corpus retrieval ranking comparison</h3>
    <p className="helper">Raw ranking on supported synthetic questions, not answer accuracy or model qualification. BM25 answer behavior was not measured.</p>
    <p className="helper">Latency used all 15 ranking cases, including unsupported queries, with 3 timed runs each (45 samples per method); ranking scores use the 10 supported cases. These are local in-memory retrieval timings, not end-to-end API latency.</p>
    {comparison ? <><p className="helper">On narrow screens, swipe or scroll the comparison table horizontally to view every column.</p><div className="tablewrap" role="region" aria-label="Retrieval ranking comparison" tabIndex={0}><table className="table"><thead><tr><th>Method</th><th>Recall@3</th><th>MRR@3</th><th>Mean latency</th><th>p50</th><th>p95</th><th>Samples</th></tr></thead><tbody>
      {comparison.map(item => <tr key={item.method}><th scope="row">{item.method === "bm25" ? "BM25" : "Lexical"}</th>
        <td>{(item.recall_at_3.value * 100).toFixed(1)}% ({item.recall_at_3.numerator}/{item.recall_at_3.denominator})</td>
        <td>{item.mrr_at_3.value.toFixed(3)} (mean over {item.mrr_at_3.denominator})</td>
        <td>{item.latency_mean_ms.toFixed(3)} ms</td><td>{item.latency_p50_ms.toFixed(3)} ms</td><td>{item.latency_p95_ms.toFixed(3)} ms</td>
        <td>{item.latency_sample_count}</td></tr>)}
    </tbody></table></div></> : <p>Comparison evidence unavailable.</p>}
    {report.condition_evaluation ? <>
      <h3>Condition-level evaluation</h3>
      <p className="helper">Separate {report.condition_evaluation.case_count}-case public synthetic suite ({report.condition_evaluation.supported_case_count} supported, {report.condition_evaluation.unsupported_case_count} unsupported). Do not combine with the retrieval-ranking suite above.</p>
      <p className="helper">Forbidden candidate evidence counts a predeclared forbidden document or version appearing in ranked candidates or answer evidence. It is not, by itself, a customer-visible disclosure measure.</p>
      {Object.entries(report.condition_evaluation).filter((entry): entry is [string, {value:number;numerator:number;denominator:number}] =>
        typeof entry[1] === "object" && entry[1] !== null && "value" in entry[1]
      ).map(([key, metric]) => <div className="kv" key={key}>
        <span className="key">{conditionLabels[key] || key.replaceAll("_", " ")}</span>
        <span className="val">{(metric.value * 100).toFixed(1)}% ({metric.numerator}/{metric.denominator})</span>
      </div>)}
    </> : <p className="helper">Condition-level evaluation is unavailable in this report.</p>}
    <p className="helper">Model evaluation: {report.model_evaluation_status === "not_run"
      ? "not run; this snapshot is deterministic and contains no provider-call outcomes."
      : "not recorded."}</p>
    {Object.entries(report.metrics).map(([key, metric]) => <div className="kv" key={key}>
      <span className="key">{labels[key] || key}</span>
      <span className="val">{key === "raw_ranking_mrr"
        ? `${metric.value.toFixed(3)} (mean over ${metric.denominator} cases)`
        : `${(metric.value * 100).toFixed(1)}% (${metric.numerator}/${metric.denominator} cases)`}</span>
    </div>)}
    <p className="helper">Source SHA-256: {report.source_sha256} · Corpus/labels SHA-256: {report.corpus_labels_sha256}</p>
  </section>;
}
