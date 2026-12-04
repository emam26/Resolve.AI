import { useState, type FormEvent, type ReactNode } from 'react';
import {
  getCaseOrder,
  getSupportInbox,
  getWorkspacePolicyAudit,
  getKnowledgePolicies,
  getKnowledgePolicy,
  type KnowledgePolicyAuditEvent,
  type KnowledgePolicySummary,
  type KnowledgePolicyDetail,
  type SupportConversationSummary,
  type OrderSummary,
  type DemoLoginResponse,
} from './api';
import { Icon, PageHeading, type Surface } from './DesignShell';
import PolicyPreview from './PolicyPreview';
import EvaluationReport from './EvaluationReport';
import AiGatewayMonitor from './AiGatewayMonitor';

type LoadingAction = 'cases' | 'order' | 'catalog' | 'document' | 'audit';

function Panel({
  title,
  subtitle,
  children,
  busy = false,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  busy?: boolean;
}) {
  return (
    <section className="card pad" aria-busy={busy}>
      <div className="section-head">
        <div>
          <h2 className="section-title" style={{ margin: 0 }}>{title}</h2>
          {subtitle && <div className="section-sub">{subtitle}</div>}
        </div>
      </div>
      {children}
    </section>
  );
}

function Unavailable({ children }: { children: ReactNode }) {
  return <div className="flag soft"><Icon name="info" /><span>{children}</span></div>;
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return <>{rows.map(([key, value]) => <div className="kv" key={key}><span className="key">{key}</span><span className="val">{value}</span></div>)}</>;
}

function Empty({ title, description, icon = 'lock' }: { title: string; description: string; icon?: string }) {
  return <div className="empty-state"><div className="symbol"><Icon name={icon} size={24} /></div><h3>{title}</h3><p>{description}</p></div>;
}

export default function ExtraSurface({
  surface,
  navigate,
  session,
  startSession,
  starting,
  notice,
  supportSession,
  supportInbox,
  supportQueueLoading,
  supportQueueLoaded,
  supportQueueError,
  startSupport,
  supportStarting,
  endSupport,
  selectCase,
}: {
  surface: Surface;
  supportSession: DemoLoginResponse | null;
  supportInbox: SupportConversationSummary[];
  supportQueueLoading: boolean;
  supportQueueLoaded: boolean;
  supportQueueError: string;
  startSupport: () => void;
  supportStarting: boolean;
  endSupport: () => void;
  selectCase: (id: string) => void;
  navigate: (surface: Surface) => void;
  session: DemoLoginResponse | null;
  startSession: () => void;
  starting: boolean;
  notice?: string;
  production?: boolean;
}) {
  const [order, setOrder] = useState('');
  const [result, setResult] = useState<OrderSummary | null>(null);
  const [orderLookupFailed, setOrderLookupFailed] = useState(false);
  const [error, setError] = useState('');
  const [loadingAction, setLoadingAction] = useState<LoadingAction | null>(null);
  const [step, setStep] = useState(0);
  const [cases, setCases] = useState<SupportConversationSummary[] | null>(null);
  const [audits, setAudits] = useState<KnowledgePolicyAuditEvent[] | null>(null);
  const [policies, setPolicies] = useState<KnowledgePolicySummary[] | null>(null);
  const [detail, setDetail] = useState<KnowledgePolicyDetail | null>(null);
  const [selectedPolicy, setSelectedPolicy] = useState<KnowledgePolicySummary | null>(null);
  const [query, setQuery] = useState('');
  const loading = loadingAction !== null;
  const visibleCases = supportSession ? (cases ?? supportInbox) : [];
  const hasQueueSnapshot = cases !== null || supportQueueLoaded;

  const button = (text: string, route: Surface, primary = false) => (
    <button className={`btn ${primary ? 'primary' : ''}`} type="button" onClick={() => navigate(route)}>{text}</button>
  );

  async function refreshCases() {
    if (!supportSession || loading) return;
    setLoadingAction('cases');
    setError('');
    try {
      setCases((await getSupportInbox(supportSession.session_id)).conversations);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Inbox unavailable.');
    } finally {
      setLoadingAction(null);
    }
  }

  async function lookup(event: FormEvent) {
    event.preventDefault();
    if (!supportSession || loading || !order) return;
    setLoadingAction('order');
    setError('');
    setResult(null);
    setOrderLookupFailed(false);
    try {
      setResult(await getCaseOrder(supportSession.session_id, order));
    } catch (cause) {
      setOrderLookupFailed(true);
      setError(cause instanceof Error ? cause.message : 'Case order lookup failed.');
    } finally {
      setLoadingAction(null);
    }
  }

  async function searchCatalog(event: FormEvent) {
    event.preventDefault();
    if (!session || loading || !query.trim()) return;
    setLoadingAction('catalog');
    setError('');
    setDetail(null);
    setSelectedPolicy(null);
    setPolicies(null);
    try {
      setPolicies((await getKnowledgePolicies(session.session_id, { query: query.trim(), status: 'published' })).policies);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Catalog unavailable.');
    } finally {
      setLoadingAction(null);
    }
  }

  async function openDocument(policy: KnowledgePolicySummary) {
    if (!session || loading) return;
    setLoadingAction('document');
    setError('');
    setDetail(null);
    setSelectedPolicy(policy);
    try {
      setDetail(await getKnowledgePolicy(session.session_id, policy.document_id, policy.document_version));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Policy unavailable.');
    } finally {
      setLoadingAction(null);
    }
  }

  async function loadAudit() {
    if (!session || loading) return;
    setLoadingAction('audit');
    setError('');
    setAudits(null);
    try {
      setAudits((await getWorkspacePolicyAudit(session.session_id)).events);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Audit unavailable.');
    } finally {
      setLoadingAction(null);
    }
  }

  const alert = (error || notice) && <div className="flag warning" role="alert">{error || notice}</div>;
  const supportLogin = !supportSession ? (
    <button className="btn primary" type="button" onClick={startSupport} disabled={supportStarting}>
      {supportStarting ? 'Starting support session…' : 'Start Demo Support session'}
    </button>
  ) : (
    <div className="actions">
      <button className="btn" type="button" onClick={() => void refreshCases()} disabled={loading || supportQueueLoading}>
        {loadingAction === 'cases' ? 'Refreshing…' : 'Refresh queue'}
      </button>
      <button className="btn" type="button" onClick={() => { setCases(null); setResult(null); setOrder(''); setOrderLookupFailed(false); endSupport(); }}>End support session</button>
    </div>
  );

  if (surface === 'orders') {
    const linkedCases = visibleCases.filter((conversation) => conversation.order_id);
    const queueLoading = supportQueueLoading || loadingAction === 'cases';
    const queueError = error || (cases === null ? supportQueueError : '');
    const ordersAlert = (queueError || notice) && <div className="flag warning" role="alert">{queueError || notice}</div>;
    return <>
      <PageHeading title="Orders" subtitle="Read-only order details for authorized support cases." actions={button('Open conversations', 'support')} />
      <Unavailable>This is a case-linked directory, not unrestricted merchant order search. Order amounts and full store history are not available in this API.</Unavailable>
      {ordersAlert}
      <div className="grid g64">
        <Panel title="Linked orders" subtitle="Orders in the current support queue" busy={queueLoading}>
          {supportLogin}
          {supportSession && <form className="stack" onSubmit={(event) => void lookup(event)} style={{ marginTop: 18 }}>
            <label className="field">Select case
              <select className="select" value={order} onChange={(event) => { setOrder(event.target.value); setResult(null); setOrderLookupFailed(false); }} disabled={loading || queueLoading} required>
                <option value="">Choose a linked order</option>
                {linkedCases.map((conversation) => <option key={conversation.conversation_id} value={conversation.conversation_id}>{conversation.order_id} · {conversation.conversation_id}</option>)}
              </select>
            </label>
            <button className="btn primary" type="submit" disabled={loading || queueLoading || !order}>{loadingAction === 'order' ? 'Checking…' : 'Find order'}</button>
            {queueError && (cases !== null || supportQueueLoaded) && <p className="helper" role="status" aria-live="polite">The latest queue refresh failed. Showing the last successfully loaded queue.</p>}
            {queueLoading && linkedCases.length === 0 && <p className="helper" role="status" aria-live="polite">Loading the authorized support queue…</p>}
            {!queueLoading && !queueError && linkedCases.length === 0 && (cases !== null || supportQueueLoaded) && <p className="helper" role="status" aria-live="polite">No linked orders are available in the loaded support queue. Refresh the queue or open a case.</p>}
          </form>}
        </Panel>
        <Panel title={result ? `${result.order_id} · order detail` : 'Order detail'} subtitle="Read-only server response" busy={loadingAction === 'order'}>
          {loadingAction === 'order'
            ? <p className="helper" role="status" aria-live="polite">Checking the authorized order record…</p>
            : result
              ? <Facts rows={Object.entries(result).map(([key, value]) => [key.replaceAll('_', ' '), value ?? 'Not provided'])} />
              : orderLookupFailed
                ? <Empty title="Order details unavailable" description="The lookup did not return order details. Review the error above and retry." icon="bag" />
              : <Empty title="No order selected" description="Select a linked case to request its authorized order record." icon="bag" />}
        </Panel>
      </div>
    </>;
  }

  if (surface === 'tickets') {
    const openCases = visibleCases.filter((conversation) => conversation.state === 'HANDOFF_QUEUED' || conversation.state === 'HUMAN_ACTIVE');
    return <>
      <PageHeading title="Support tickets" subtitle="Follow up queued and human-active conversations." actions={button('Open conversations', 'support')} />
      <Unavailable>Case-based follow-up view. No separate ticket entity, priority or SLA service is implemented.</Unavailable>
      {alert}
      <div className="grid g3" style={{ marginBottom: 16 }}>
        {[
          ['Open cases', openCases.length],
          ['Waiting for human', visibleCases.filter((conversation) => conversation.state === 'HANDOFF_QUEUED').length],
          ['Human active', visibleCases.filter((conversation) => conversation.state === 'HUMAN_ACTIVE').length],
        ].map(([label, value]) => <div className="card metric" key={label}>
          <div className="metric-name">{label}</div>
          <div className="metric-value">{supportSession && hasQueueSnapshot ? value : '—'}</div>
          <div className="metric-foot">Current support queue</div>
        </div>)}
      </div>
      <Panel title="Case follow-up queue" subtitle="Server-owned conversation records" busy={loadingAction === 'cases'}>
        {supportLogin}
        <div className="tablewrap" style={{ marginTop: 18 }}>
          <table className="table">
            <thead><tr>{['Case', 'Customer', 'Order', 'Ownership', 'Action'].map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
            <tbody>
              {visibleCases.map((conversation) => <tr key={conversation.conversation_id}>
                <td>{conversation.conversation_id}</td>
                <td>{conversation.customer_id ?? 'Not provided'}</td>
                <td>{conversation.order_id ?? '—'}</td>
                <td>{conversation.state.replaceAll('_', ' ')}</td>
                <td><button className="btn sm" type="button" onClick={() => selectCase(conversation.conversation_id)}>Open case</button></td>
              </tr>)}
            </tbody>
          </table>
        </div>
        {supportSession && loadingAction === 'cases' && <p className="helper" role="status" aria-live="polite">Loading the support queue…</p>}
        {supportSession && !loading && !error && cases === null && visibleCases.length === 0 && <p className="helper" role="status" aria-live="polite">The queue has not been refreshed in this view yet. Refresh queue to check for cases.</p>}
        {supportSession && !loading && !error && cases?.length === 0 && <p className="helper" role="status" aria-live="polite">No conversations are currently in the support queue.</p>}
        {supportSession && error && hasQueueSnapshot && <p className="helper" role="status" aria-live="polite">The latest refresh failed. Showing the last available queue snapshot.</p>}
      </Panel>
    </>;
  }

  if (surface === 'playground') {
    return <>
      <PageHeading title="Retrieval playground" subtitle="Preview grounded policy answers and inspect their source records." actions={button('Open knowledge base', 'knowledge')} />
      {session?.actor.role === 'merchant_admin' && <PolicyPreview key={session.session_id} sessionId={session.session_id} />}
      <Unavailable>Catalog search below is separate from the deterministic policy preview. It is not a retrieval evaluation.</Unavailable>
      {alert}
      <div className="grid g64">
        <Panel title="Search published policies" subtitle="No model calls" busy={loadingAction === 'catalog'}>
          <div className="policy-box">Search by a policy title or term. Select a result to inspect its source text and version.</div>
          {!session
            ? <button className="btn primary" type="button" style={{ marginTop: 16 }} onClick={startSession} disabled={starting}>{starting ? 'Starting workspace session…' : 'Start Demo Workspace session'}</button>
            : <form className="composer" style={{ padding: 0, marginTop: 18, border: 0 }} onSubmit={(event) => void searchCatalog(event)}>
              <input className="input" aria-label="Policy search query" value={query} maxLength={200} onChange={(event) => setQuery(event.target.value)} placeholder="Delivery policy" required />
              <button className="btn primary" type="submit" disabled={loading}>{loadingAction === 'catalog' ? 'Searching…' : 'Search'}</button>
            </form>}
          <div className="stack" style={{ marginTop: 18 }}>
            {loadingAction === 'catalog' && <p className="helper" role="status" aria-live="polite">Searching the published policy catalog…</p>}
            {policies?.map((policy) => <button className="doc-row" type="button" key={`${policy.document_id}:${policy.document_version}`} onClick={() => void openDocument(policy)} disabled={loading}>
              <div className="tile-icon"><Icon name="file" /></div>
              <div className="txt"><b>{policy.title}</b><small>{policy.document_version} · {policy.status} · {policy.visibility}</small></div>
            </button>)}
            {!loading && policies === null && !error && session && <p className="helper">Search the catalog to see published policy records.</p>}
            {!loading && policies?.length === 0 && <p className="helper" role="status" aria-live="polite">No published policy records match this search.</p>}
          </div>
        </Panel>
        <Panel title="Evidence inspection" subtitle="Catalog source, not a validated answer" busy={loadingAction === 'document'}>
          {loadingAction === 'document'
            ? <p className="helper" role="status" aria-live="polite">Loading the selected policy source…</p>
            : detail
              ? <>
                <Facts rows={[["Document", detail.document_id], ["Version", detail.document_version], ["Status", detail.status], ["Visibility", detail.visibility]]} />
                {detail.sections.map((section, index) => <div className="source" key={`${section.section}:${index}`}><b>{section.section}</b>{section.content}</div>)}
              </>
              : selectedPolicy && error
                ? <p className="helper" role="status" aria-live="polite">Could not load {selectedPolicy.title}. Select it again to retry the source request.</p>
              : <Empty title="No source selected" description="Select a catalog record to inspect its sections." icon="flask" />}
        </Panel>
      </div>
    </>;
  }

  if (surface === 'ai-gateway') {
    return <>
      <PageHeading title="AI Gateway" subtitle="Provider routing, capacity and validated answer performance · read-only" />
      {session?.actor.role === 'merchant_admin'
        ? <AiGatewayMonitor key={session.session_id} sessionId={session.session_id} />
        : <Panel title="Merchant admin access required" subtitle="Gateway metrics are restricted to authorized administrators.">
            {!session && <button className="btn primary" type="button" onClick={startSession} disabled={starting}>
              {starting ? "Starting workspace session…" : "Start Demo Workspace session"}
            </button>}
            {notice && <div className="flag warning" role="alert">{notice}</div>}
          </Panel>}
    </>;
  }

  if (surface === 'evaluations') {
    return <>
      <PageHeading title="AI evaluations" subtitle="Review the quality gates required before enabling unattended customer answers." actions={button('Retrieval playground', 'playground')} />
      {session?.actor.role === 'merchant_admin'
        ? <EvaluationReport key={session.session_id} sessionId={session.session_id} />
        : <Unavailable>Sign in as a merchant administrator to view evaluation evidence.</Unavailable>}
      <div className="grid g64">
        <Panel title="Planned test suite" subtitle="Release requirements; not measured results">
          {['Policy version mismatch', 'Unauthorized order request', 'Ambiguous refund eligibility', 'Human takeover concurrency', 'Approval vs execution', 'Missing provider transaction'].map((item) => <div className="checkline" key={item}>
            <div className="checkball wait"><Icon name="clock" /></div>
            <div className="desc"><strong>{item}</strong><span>Evaluation evidence not connected</span></div>
            <span className="badge gray">UNVERIFIED</span>
          </div>)}
        </Panel>
        <Panel title="Evaluation release gate">
          <p className="subtitle">Requires actual evaluation run IDs, model versions, failures and release decisions.</p>
          <div className="notice-inline"><Icon name="shield" /> No unverified provider is marked qualified.</div>
          <div style={{ marginTop: 18 }}>{button('Inspect knowledge', 'knowledge')}</div>
        </Panel>
      </div>
    </>;
  }

  if (surface === 'onboarding') {
    const steps = ['Workspace & scope', 'Connect store', 'Publish policies', 'Activate widget'];
    const destinations: Surface[] = ['settings', 'integrations', 'knowledge', 'widget-preview'];
    const titles = ['Configure your merchant workspace', 'Connect Shopify, read only', 'Publish company policies', 'Install your support widget'];
    const descriptions = [
      'Inspect existing workspace profile and authorized roles.',
      'Verify each granted capability before requesting private store records.',
      'Review, validate, index and publish policy releases through the server.',
      'Preview the local customer support widget. Real storefront installation is not connected.',
    ];
    return <>
      <PageHeading title="Merchant onboarding" subtitle="A guided setup for a safe first launch." actions={button('Preview widget', 'widget-preview')} />
      <Unavailable>Local setup guide only. Shopify authorization and storefront activation cannot be completed using the uploaded API client.</Unavailable>
      <div className="steps" role="group" aria-label="Merchant onboarding steps">
        {steps.map((label, index) => <button
          key={label}
          className={`step ${index === step ? 'active' : ''}`}
          type="button"
          aria-current={index === step ? 'step' : undefined}
          aria-controls="onboarding-step-content"
          onClick={() => setStep(index)}
        ><span className="num">{index + 1}</span><b>{label}</b></button>)}
      </div>
      <div className="grid g64">
        <Panel title={titles[step]} subtitle={`STEP 0${step + 1} / ${steps[step]}`}>
          <div id="onboarding-step-content" aria-live="polite" aria-atomic="true">
            <p className="helper" role="status">Step {step + 1} of {steps.length}</p>
            <div className="step-feature">
              <p className="subtitle">{descriptions[step]}</p>
              {button(['Workspace settings', 'Store integration', 'Open knowledge base', 'Preview storefront'][step], destinations[step], true)}
            </div>
          </div>
          <hr className="separator" />
          <div className="actions" style={{ justifyContent: 'space-between' }}>
            <button className="btn" type="button" disabled={step === 0} onClick={() => setStep((current) => current - 1)}>Back</button>
            <button className="btn primary" type="button" disabled={step === steps.length - 1} onClick={() => setStep((current) => current + 1)}>Continue</button>
          </div>
        </Panel>
        <Panel title="Launch checklist" subtitle="Unverified states are not marked complete">
          {steps.map((item) => <div className="checkline" key={item}>
            <div className="checkball wait"><Icon name="clock" /></div>
            <div className="desc"><strong>{item}</strong><span>Review required</span></div>
          </div>)}
        </Panel>
      </div>
    </>;
  }

  if (surface === 'integrations') {
    return <>
      <PageHeading title="Store integration" subtitle="Connection status for the local synthetic pilot. No external store is linked." actions={button('Setup guide', 'onboarding')} />
      <Unavailable><b>Not available in V1.</b> Shopify authorization, scope checks, and live store data access are not implemented.</Unavailable>
      <div className="grid g64">
        <Panel title="Shopify connection" subtitle="Not connected or verified">
          <Facts rows={[["Integration mode", "Unavailable in V1"], ["Store verified", "Not verified"], ["Connection health", "Not checked"], ["Protected customer data", "Not available through a live connector"], ["Order history", "Synthetic local records only"]]} />
        </Panel>
        <Panel title="Potential data capabilities" subtitle="Not implemented or available for a live store in V1">
          {['Orders read', 'Fulfillment read', 'Payment status read', 'Existing refund status read'].map((item) => <div className="cap-row" key={item}>
            <div><b>{item}</b><br /><span>No live provider access</span></div>
            <span className="badge gray">NOT VERIFIED</span>
          </div>)}
        </Panel>
      </div>
    </>;
  }

  if (surface === 'audit') {
    return <>
      <PageHeading title="Audit history" subtitle="Recorded policy lifecycle events." actions={button('Knowledge base', 'knowledge')} />
      <Unavailable>Policy audit only. The current backend does not expose a unified conversation, refund and integration audit stream.</Unavailable>
      {alert}
      <Panel title="Policy activity log" subtitle="Latest 100 persisted events · merchant admin only" busy={loadingAction === 'audit'}>
        {!session
          ? <button className="btn primary" type="button" onClick={startSession} disabled={starting}>{starting ? 'Starting workspace session…' : 'Start Demo Workspace session'}</button>
          : <button className="btn" type="button" onClick={() => void loadAudit()} disabled={loading}>
            {loadingAction === 'audit' ? 'Loading…' : 'Refresh audit history'}
          </button>}
        <div className="tablewrap" style={{ marginTop: 18 }}>
          <table className="table">
            <thead><tr>{['Time', 'Event', 'Actor', 'Document', 'Version'].map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
            <tbody>{audits?.map((event) => <tr key={event.event_id}>
              <td>{event.created_at}</td><td>{event.action}</td><td>{event.actor_id}</td><td>{event.document_id}</td><td>{event.document_version}</td>
            </tr>)}</tbody>
          </table>
        </div>
        {session && loadingAction === 'audit' && <p className="helper" role="status" aria-live="polite">Loading policy audit events…</p>}
        {session && !loading && !error && audits === null && <p className="helper">Refresh audit history to load persisted policy events.</p>}
        {session && !loading && audits?.length === 0 && <p className="helper" role="status" aria-live="polite">No policy audit events were returned.</p>}
      </Panel>
    </>;
  }

  return null;
}
