import { useEffect, useState } from "react";
import {
  ApiError, getGatewayMonitor, type GatewayMonitorSnapshot, type GatewayProviderStatus,
  type GatewayProviderMetrics, type GatewayQuotaWindow,
} from "./api";
import { Icon } from "./DesignShell";
import "./gateway-monitor.css";

const number = new Intl.NumberFormat();
const names: Record<string, string> = { groq: "Groq", gemini: "Google Gemini", openrouter: "OpenRouter" };
const breakers: Record<string, string> = {
  unverified: "Unverified", closed: "Closed · eligible state", open: "Open · cooling down",
  half_open: "Half-open · recovery probe", open_or_awaiting_probe: "Awaiting recovery probe",
};

function providerName(value: string): string {
  return names[value] ?? value;
}

function quantity(value: number | null | undefined): string {
  return value == null ? "—" : number.format(value);
}

function milliseconds(value: number | null | undefined): string {
  return value == null ? "—" : number.format(Math.round(value)) + " ms";
}

function percentage(numerator: number | undefined, denominator: number | undefined): string {
  return numerator == null || !denominator ? "—" : (100 * numerator / denominator).toFixed(1) + "%";
}

function utc(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "Unavailable" : date.toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC");
}

function Metric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <section className="card gateway-metric">
    <p className="gateway-label">{label}</p>
    <strong>{value}</strong>
    <p className="helper">{detail}</p>
  </section>;
}

function QuotaBar({ label, used, limit }: { label: string; used: number; limit: number }) {
  return <div className="gateway-quota-bar">
    <div><span>{label}</span><b>{quantity(used)} / {quantity(limit)}</b></div>
    <progress value={Math.min(used, limit)} max={limit} aria-label={label} />
  </div>;
}

function QuotaWindow({ label, window }: { label: string; window: GatewayQuotaWindow | null }) {
  return <section className="gateway-window">
    <h4>{label}</h4>
    {!window ? <p className="helper">Capacity not verified or unavailable.</p> : <>
      <QuotaBar label={label + " requests"} used={window.requests_used} limit={window.request_limit} />
      <QuotaBar label={label + " tokens"} used={window.tokens_used} limit={window.token_limit} />
      <p className="helper">In flight: {window.in_flight} / {window.concurrency_limit}</p>
      <p className="helper">Next estimated capacity release: {utc(window.reset_at)}</p>
    </>}
  </section>;
}

function ProviderCard({ provider, metrics }: { provider: GatewayProviderStatus; metrics?: GatewayProviderMetrics }) {
  const { windows } = provider;
  return <article className="card pad gateway-provider">
    <div className="gateway-provider-heading">
      <div><p className="gateway-label">Priority {provider.priority}</p><h3>{providerName(provider.provider)}</h3></div>
      <span className="state-badge">{breakers[provider.breaker] ?? "Unknown state"}</span>
    </div>
    <dl className="gateway-facts">
      <div><dt>Credential</dt><dd>{provider.credential_present ? "Present" : "Not configured"}</dd></div>
      <div><dt>Provider enabled</dt><dd>{provider.enabled_in_config ? "Yes" : "No"}</dd></div>
      <div><dt>Account cap settings</dt><dd>{provider.verified_limits_configured ? "Configured" : "Missing"}</dd></div>
      <div><dt>Attempts · this process</dt><dd>{quantity(metrics?.attempts)}</dd></div>
      <div><dt>Provider failures / 429s</dt><dd>{quantity(metrics?.failures)} / {quantity(metrics?.rate_limits)}</dd></div>
      <div><dt>Cancelled attempts</dt><dd>{quantity(metrics?.cancelled)}</dd></div>
      <div><dt>P95 upstream attempt</dt><dd>{milliseconds(metrics?.p95_attempt_ms)}</dd></div>
      <div><dt>Accounted tokens</dt><dd>{quantity(metrics?.accounted_tokens)}</dd></div>
    </dl>
    <div className="gateway-windows">
      <QuotaWindow label="Rolling minute" window={windows.minute} />
      <QuotaWindow label="Rolling day" window={windows.day} />
    </div>
    <section className="gateway-models">
      <h4>Configured models</h4>
      {provider.models.length === 0 ? <p className="helper">No configured model evidence is available.</p> :
        provider.models.map(model => <div className="gateway-model" key={model.model_id}>
          <b>{model.model_id}</b>
          <p className="helper">{model.lifecycle} · {model.health}</p>
          <p className="helper">Qualification: {model.evaluation_version ?? "Unverified"} · Free: {model.free_eligible === true ? "Eligible" : model.free_eligible === false ? "No" : "Unverified"} · Privacy: {model.privacy_eligible ? "Eligible" : "Not admitted"}</p>
          {model.cooldown_until && <p className="helper">Cooldown: {utc(model.cooldown_until)}</p>}
        </div>)}
    </section>
  </article>;
}

export default function AiGatewayMonitor({ sessionId }: { sessionId: string }) {
  const [snapshot, setSnapshot] = useState<GatewayMonitorSnapshot | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setBusy(true);
    setError("");
    getGatewayMonitor(sessionId, controller.signal).then(
      value => { if (!controller.signal.aborted) setSnapshot(value); },
      cause => {
        if (controller.signal.aborted) return;
        // An authorization failure must not leave protected operational data visible.
        if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) {
          setSnapshot(null);
          setError("Gateway monitoring authorization is no longer available.");
        } else {
          setError("Gateway monitoring could not be loaded.");
        }
      },
    ).finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [sessionId, refresh]);

  const runtime = snapshot?.runtime;
  const cacheEligible = runtime ? runtime.cache_hit + runtime.cache_shared + runtime.cache_miss : undefined;
  const statusText = snapshot?.status === "disabled"
    ? "Hosted inference disabled. No live provider health is claimed."
    : snapshot?.status === "unavailable"
      ? "Gateway not admitted. Check verified limits, qualification and backend configuration."
      : "Gateway configured. Eligibility is not proof of live availability.";

  return <div className="gateway-monitor stack" aria-busy={busy}>
    <div className="gateway-toolbar">
      <div><span className="gateway-label">Merchant admin · read-only</span>
        {snapshot && <p className="helper">Snapshot: {utc(snapshot.generated_at)}</p>}
      </div>
      <button className="btn" type="button" disabled={busy} onClick={() => setRefresh(n => n + 1)}>
        <Icon name="refresh" size={15} /> {busy ? "Refreshing…" : "Refresh monitor"}
      </button>
    </div>
    {error && <div className="flag warning" role="alert">{error}{snapshot ? " Showing the last successful snapshot; values may be stale." : ""}</div>}
    {busy && !snapshot && <p role="status" className="helper">Loading authorized gateway metrics…</p>}
    {snapshot && <>
      <div className="flag soft" role="status"><Icon name="info" /><span>{statusText}</span></div>
      <div className="gateway-kpis">
        <Metric label="Provider attempts" value={quantity(runtime?.attempts)} detail="Actual recorded dispatches" />
        <Metric label="P95 gateway latency" value={milliseconds(runtime?.p95_gateway_ms)} detail={runtime ? "Last " + runtime.latency_sample_count + " generation requests" : "No measurements"} />
        <Metric label="Cache reuse rate" value={percentage(runtime ? runtime.cache_hit + runtime.cache_shared : undefined, cacheEligible)} detail="Hits + shared results / eligible requests" />
        <Metric label="Accepted failover rate" value={percentage(runtime?.failover_accepted, runtime?.failover_requests)} detail="Validated answers after multiple attempts" />
      </div>
      <section className="card pad gateway-summary">
        <h2 className="section-title">Gateway policy and usage</h2>
        <dl className="gateway-facts gateway-summary-facts">
          <div><dt>Dispatch budget</dt><dd>{snapshot.dispatch_budget_seconds} s</dd></div>
          <div><dt>Maximum distinct attempts</dt><dd>{snapshot.max_attempts}</dd></div>
          <div><dt>Public FAQ cache</dt><dd>{snapshot.cache_enabled ? "Enabled" : "Disabled"}</dd></div>
          <div><dt>Logical generation requests</dt><dd>{quantity(runtime?.requests)}</dd></div>
          <div><dt>Accepted / unaccepted</dt><dd>{quantity(runtime?.accepted)} / {quantity(runtime?.unaccepted)}</dd></div>
          <div><dt>Accounted tokens</dt><dd>{quantity(runtime?.accounted_tokens)}</dd></div>
          <div><dt>Cache hits / shared</dt><dd>{quantity(runtime?.cache_hit)} / {quantity(runtime?.cache_shared)}</dd></div>
          <div><dt>Unknown-usage attempts</dt><dd>{quantity(runtime?.unknown_usage_attempts)}</dd></div>
        </dl>
        <p className="helper">Request metrics and cache are process-local{runtime ? " since " + utc(runtime.since_utc) : ""}. Account windows use the durable ledger. Unknown usage is charged conservatively. Gateway latency excludes retrieval and other UI/API work; the dispatch budget is not an end-to-end SLA.</p>
      </section>
      <section aria-labelledby="gateway-providers-title">
        <h2 id="gateway-providers-title" className="section-title gateway-section-title">Provider routing and quota windows</h2>
        <div className="gateway-provider-grid">
          {snapshot.providers.map(provider => <ProviderCard key={provider.provider} provider={provider} metrics={runtime?.providers[provider.provider]} />)}
        </div>
      </section>
      <section className="card pad gateway-attempts" aria-labelledby="gateway-attempts-title">
        <h2 id="gateway-attempts-title" className="section-title">Recent provider attempts</h2>
        <p className="helper">Latest 50 recorded attempts in this process. No prompts, customer details or credentials are shown.</p>
        {!runtime?.recent_attempts.length ? <p role="status" className="helper">No provider attempts have been recorded.</p> :
          <div className="gateway-table-scroll" tabIndex={0} aria-label="Recent provider attempts table">
            <table className="table">
              <thead><tr>{["Time (UTC)", "Provider", "Result", "Latency", "Accounted tokens", "Attempt"].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
              <tbody>{runtime.recent_attempts.map((attempt, index) => <tr key={attempt.time_utc + "-" + index}>
                <td>{utc(attempt.time_utc)}</td><td>{providerName(attempt.provider)}</td><td>{attempt.result.replaceAll("_", " ")}</td>
                <td>{milliseconds(attempt.elapsed_ms)}</td><td>{quantity(attempt.accounted_tokens)}{attempt.usage_known ? "" : " (reserved)"}</td>
                <td>{attempt.ordinal}{attempt.recovery_probe ? " · probe" : ""}</td>
              </tr>)}</tbody>
            </table>
          </div>}
      </section>
    </>}
  </div>;
}
