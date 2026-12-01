import { Icon, PageHeading, conversationStateLabel, policyStatusLabel, roleLabel, type Surface } from "./DesignShell";
import { FormEvent, useEffect, useRef, useState } from "react";
import {
  ApiError,
  createKnowledgePolicy,
  DemoLoginResponse,
  getKnowledgePolicies,
  getKnowledgePolicy,
  getKnowledgePolicyAudit,
  getKnowledgePolicyVersions,
  getOpsSummary,
  getWorkspaceSettings,
  getWorkspaceTeam,
  KnowledgePolicyAuditEvent,
  KnowledgePolicyDetail,
  KnowledgePolicyDraftInput,
  KnowledgePolicyMutation,
  KnowledgePolicySummary,
  OpsSummary,
  indexKnowledgePolicy,
  publishKnowledgePolicy,
  rollbackKnowledgePolicy,
  validateKnowledgePolicy,
  updateKnowledgePolicy,
  WorkspaceSettings,
  WorkspaceTeamMember,
} from "./api";

export type WorkspaceSurfaceName = "overview" | "knowledge" | "team" | "settings";

interface WorkspaceSurfaceProps {
  activeSurface: WorkspaceSurfaceName;
  session: DemoLoginResponse | null;
  isStarting: boolean;
  onStartSession: () => void;
  onLogout: () => void;
  isLoggingOut: boolean;
  navigate: (surface: Surface) => void;
  openHandoffs: () => void;
  allowed?: Surface[];
  production: boolean;
}

type ViewError = {
  kind: "denial" | "error";
  message: string;
  code?: string;
  details?: Record<string, unknown>;
};

function errorFrom(error: unknown): ViewError {
  if (error instanceof ApiError) {
    return {
      kind: error.status === 401 || error.status === 403 ? "denial" : "error",
      message: error.message,
      code: error.code,
      details: error.details,
    };
  }
  return { kind: "error", message: "ResolveAI returned an unreadable response." };
}

function formatDate(value: string | null): string {
  if (!value) return "Not provided";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function formatTime(value: Date): string {
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(value);
}

function WorkspaceLogin({ isStarting, onStartSession, production }: Pick<WorkspaceSurfaceProps, "isStarting" | "onStartSession" | "production">) {
  return (
    <section className="workspace-login" aria-labelledby="workspace-login-title">
      <div className="workspace-icon" aria-hidden="true">W</div>
      <div>
        <p className="section-label">Authorized workspace session</p>
        <h2 id="workspace-login-title">Open the merchant workspace</h2>
        <p className="muted">{production ? "Your authorized merchant workspace is not available yet." : "The local API will establish the synthetic merchant-admin identity. No browser-supplied role is trusted."}</p>
      </div>
      {!production && <button className="primary-button" type="button" onClick={onStartSession} disabled={isStarting}>
        {isStarting ? "Opening workspace…" : "Start Demo Workspace session"}
      </button>}
    </section>
  );
}

function ViewNotice({ error }: { error: ViewError }) {
  const isConflict = error.code === "revision_conflict" || error.message.toLowerCase().includes("revision");
  return (
    <div className={`notice ${error.kind}`} role="alert">
      <strong>{error.kind === "denial" ? "Access denied" : isConflict ? "Conflict" : "Workspace error"}</strong>
      <span>{error.message}</span>
      {error.code && <small className="notice-code">Code: {error.code}</small>}
      {error.details && Object.keys(error.details).length > 0 && (
        <small className="notice-details">{JSON.stringify(error.details)}</small>
      )}
    </div>
  );
}

function OverviewMetric({
  label,
  value,
  detail,
  icon,
  tone,
  onSelect,
}: {
  label: string;
  value: number | null;
  detail: string;
  icon: string;
  tone: "teal" | "amber" | "indigo" | "navy";
  onSelect?: () => void;
}) {
  const content = <>
    <span className={`overview-metric-icon ${tone}`} aria-hidden="true"><Icon name={icon} size={18} /></span>
    <span className="overview-metric-label">{label}</span>
    <strong className="overview-metric-value">{value ?? "—"}</strong>
    <span className="overview-metric-detail">{detail}</span>
  </>;

  return onSelect
    ? <button className="overview-metric" type="button" onClick={onSelect}>{content}</button>
    : <article className="overview-metric">{content}</article>;
}

function OverviewView({ sessionId, actorName, navigate, openHandoffs, allowed }: {
  sessionId: string;
  actorName: string;
} & Pick<WorkspaceSurfaceProps, "navigate" | "openHandoffs" | "allowed">) {
  const [summary, setSummary] = useState<OpsSummary | null>(null);
  const [error, setError] = useState<ViewError | null>(null);
  const [publishedPolicyCount, setPublishedPolicyCount] = useState<number | null>(null);
  const [policyLoadFailed, setPolicyLoadFailed] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [loading, setLoading] = useState(true);

  const canOpen = (surface: Surface) => !allowed || allowed.includes(surface);

  async function load() {
    setLoading(true);
    setError(null);
    setPolicyLoadFailed(false);

    const [summaryResult, policyResult] = await Promise.allSettled([
      getOpsSummary(sessionId),
      canOpen("knowledge")
        ? getKnowledgePolicies(sessionId, { status: "published" })
        : Promise.resolve(null),
    ] as const);

    if (summaryResult.status === "fulfilled") {
      setSummary(summaryResult.value);
      setLastUpdated(new Date());
    } else {
      setError(errorFrom(summaryResult.reason));
    }

    if (policyResult.status === "fulfilled") {
      setPublishedPolicyCount(policyResult.value?.policies.filter((policy) =>
        policy.status === "published" && policy.visibility === "public",
      ).length ?? null);
    } else {
      setPublishedPolicyCount(null);
      setPolicyLoadFailed(true);
    }

    setLoading(false);
  }

  useEffect(() => { void load(); }, [sessionId]);

  return (
    <section className="workspace-view operations-overview" aria-labelledby="operations-title">
      <header className="operations-heading">
        <div>
          <p className="eyebrow accent">OPERATIONS OVERVIEW</p>
          <h1 className="heading" id="operations-title">Welcome, {actorName}.</h1>
          <p className="operations-note">Current support workload, customer handoffs, refund reviews, and published policy coverage.</p>
        </div>
        <div className="overview-header-actions">
          {lastUpdated && <p className="overview-updated" role="status">Operations summary updated <time dateTime={lastUpdated.toISOString()}>{formatTime(lastUpdated)}</time></p>}
          <button className="btn" type="button" onClick={() => void load()} disabled={loading}>
            <Icon name="refresh" size={15} />{loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </header>

      {error && <div className="notice error overview-error" role="alert">
        <strong>{summary ? "Refresh failed" : "Overview unavailable"}</strong>
        <span>{summary ? `Showing the last successful operations summary. ${error.message}` : error.message}</span>
      </div>}

      <section className="overview-dashboard" aria-busy={loading}>
        {summary ? (
          <>
            <section className="overview-metrics" aria-label="Current operations">
              <OverviewMetric
                label="Active conversations"
                value={summary.active_conversations}
                detail="Open in the team inbox"
                icon="inbox"
                tone="teal"
                onSelect={canOpen("support") ? () => navigate("support") : undefined}
              />
              <OverviewMetric
                label="Waiting for support"
                value={summary.waiting_for_human}
                detail="Customer handoffs"
                icon="users"
                tone="amber"
                onSelect={canOpen("support") ? openHandoffs : undefined}
              />
              <OverviewMetric
                label="Refunds awaiting review"
                value={summary.pending_refund_reviews}
                detail="Human decision required"
                icon="shield"
                tone="indigo"
                onSelect={canOpen("refunds") ? () => navigate("refunds") : undefined}
              />
              {canOpen("knowledge") && <OverviewMetric
                label="Published public policy versions"
                value={publishedPolicyCount}
                detail={policyLoadFailed ? "Policy catalog unavailable" : "Public published versions"}
                icon="book"
                tone="navy"
                onSelect={() => navigate("knowledge")}
              />}
            </section>

            <section className="pilot-banner overview-pilot-banner" aria-labelledby="overview-pilot-title">
              <div>
                <div className="eyebrow" style={{ color: "#64dfc4" }}>MERCHANT PILOT</div>
                <h2 id="overview-pilot-title">One workspace for support, knowledge, and refund review.</h2>
                <p>Refund approval records a human decision; it does not move money.</p>
              </div>
              {canOpen("onboarding") && <button className="btn primary" type="button" onClick={() => navigate("onboarding")}><Icon name="arrow" /> Review setup</button>}
            </section>

            <div className="overview-main-grid">
              <section className="overview-panel activity-panel" aria-labelledby="activity-title">
                <header className="overview-panel-header">
                  <div>
                    <h2 id="activity-title">Recent activity</h2>
                    <p>Total conversations: {summary.total_conversations}</p>
                  </div>
                  {canOpen("support") && <button className="link" type="button" onClick={() => navigate("support")}>Open conversations <Icon name="arrow" size={13} /></button>}
                </header>
                {!!summary.recent_activity.length ? <div className="tablewrap">
                  <table className="table operations-table">
                    <thead><tr><th scope="col">Conversation</th><th scope="col">Latest activity</th><th scope="col">Updated</th></tr></thead>
                    <tbody>{summary.recent_activity.map((item) => <tr key={item.conversation_id}>
                      <td className="maincell"><span className="activity-case-id">{item.conversation_id}</span><small>{conversationStateLabel(item.state, true)}</small></td>
                      <td>{item.kind === "conversation_created" ? "Conversation opened" : item.kind === "message" ? "New message" : item.kind.replaceAll("_", " ")}</td>
                      <td>{item.occurred_at ? <time dateTime={item.occurred_at}>{formatDate(item.occurred_at)}</time> : "Not available"}</td>
                    </tr>)}</tbody>
                  </table>
                </div> : <div className="overview-empty" role="status">
                  <span className="overview-empty-icon"><Icon name="inbox" size={20} /></span>
                  <strong>No recent activity</strong>
                  <span>Customer conversations will appear here when the workspace receives activity.</span>
                </div>}
              </section>

              <aside className="overview-side-column">
                <section className="overview-panel attention-panel" aria-labelledby="attention-title">
                  <header className="overview-panel-header">
                    <div><h2 id="attention-title">Needs attention</h2><p>Queues that may need a human response</p></div>
                  </header>
                  <div className="attention-list">
                    <div className="attention-item">
                      <span className="attention-icon amber"><Icon name="inbox" size={17} /></span>
                      <div><strong>Customer handoffs</strong><small>{summary.waiting_for_human === 0 ? "No customers waiting" : `${summary.waiting_for_human} waiting for support`}</small></div>
                      {canOpen("support") && <button className="btn sm" type="button" onClick={openHandoffs}>Open inbox</button>}
                    </div>
                    <div className="attention-item">
                      <span className="attention-icon indigo"><Icon name="shield" size={17} /></span>
                      <div><strong>Refund reviews</strong><small>{summary.pending_refund_reviews === 0 ? "No decisions pending" : `${summary.pending_refund_reviews} need an approver`}</small></div>
                      {canOpen("refunds") && <button className="btn sm" type="button" onClick={() => navigate("refunds")}>Review</button>}
                    </div>
                  </div>
                </section>
              </aside>
            </div>
          </>
        ) : loading ? (
          <div className="overview-metrics overview-metric-skeletons" role="status" aria-label="Loading operations overview">
            {Array.from({ length: canOpen("knowledge") ? 4 : 3 }, (_, index) => <div className="overview-metric-skeleton" key={index}><span /><b /><i /></div>)}
          </div>
        ) : (
          <section className="overview-panel overview-recovery" role="status">
            <strong>Operations data could not be loaded.</strong>
            <p>Check the connection and try refreshing the overview.</p>
            <button className="btn primary" type="button" onClick={() => void load()}>Try again</button>
          </section>
        )}
      </section>
    </section>
  );

}

type PolicyEditorState = {
  document_id: string;
  title: string;
  document_version: string;
  release_id: string;
  visibility: "public" | "internal";
  sections: KnowledgePolicyDraftInput["sections"];
};

function emptyPolicyEditor(): PolicyEditorState {
  return {
    document_id: "",
    title: "",
    document_version: "",
    release_id: "release_local_v1",
    visibility: "public",
    sections: [{ section: "Policy scope", content: "" }],
  };
}

function editorFromPolicy(policy: KnowledgePolicyDetail): PolicyEditorState {
  return {
    document_id: policy.document_id,
    title: policy.title,
    document_version: policy.document_version,
    release_id: policy.release_id ?? "",
    visibility: policy.visibility === "internal" ? "internal" : "public",
    sections: policy.sections.length > 0 ? policy.sections : [{ section: "Policy scope", content: "" }],
  };
}

function KnowledgeView({ sessionId, canEdit, production }: { sessionId: string; canEdit: boolean; production:boolean }) {
  const [policies, setPolicies] = useState<KnowledgePolicySummary[]>([]);
  const [selected, setSelected] = useState<KnowledgePolicyDetail | null>(null);
  const policyListRequest = useRef(0);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [error, setError] = useState<ViewError | null>(null);
  const [policyListUnavailable, setPolicyListUnavailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [editor, setEditor] = useState<PolicyEditorState>(emptyPolicyEditor);
  const [isCreatingDraft, setIsCreatingDraft] = useState(false);
  const [mutationAction, setMutationAction] = useState<"create" | "save" | "validate" | "index" | "publish" | "rollback" | null>(null);
  const [targetVersion, setTargetVersion] = useState("");
  const [auditEvents, setAuditEvents] = useState<KnowledgePolicyAuditEvent[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [managedVersions, setManagedVersions] = useState<KnowledgePolicyMutation[]>([]);
  const [validation, setValidation] = useState<{ valid: boolean; errors: string[] } | null>(null);
  const [actionStatus, setActionStatus] = useState<string | null>(null);

  async function loadPolicies(nextQuery = query, nextStatus = status) {
    const requestId = ++policyListRequest.current;
    setLoading(true);
    setError(null);
    setPolicyListUnavailable(false);
    try {
      const response = await getKnowledgePolicies(sessionId, { query: nextQuery, status: nextStatus });
      if (requestId !== policyListRequest.current) return;
      setPolicies(response.policies);
      setPolicyListUnavailable(false);
      if (selected && !response.policies.some((policy) => policy.document_id === selected.document_id)) setSelected(null);
    } catch (requestError) {
      if (requestId !== policyListRequest.current) return;
      setPolicies([]);
      setSelected(null);
      setPolicyListUnavailable(true);
      setError(errorFrom(requestError));
    } finally {
      if (requestId === policyListRequest.current) setLoading(false);
    }
  }

  async function openPolicy(policy: KnowledgePolicySummary) {
    setDetailLoading(true);
    setError(null);
    setAuditEvents([]);
    setManagedVersions([]);
    setValidation(null);
    setActionStatus(null);
    try {
      const detail = await getKnowledgePolicy(sessionId, policy.document_id, policy.document_version);
      setSelected(detail);
      setEditor(editorFromPolicy(detail));
      const versions = canEdit ? await getKnowledgePolicyVersions(sessionId, policy.document_id) : [];
      setManagedVersions(versions);
      const managed = versions.find((item) => item.document_version === policy.document_version);
      if (managed && managed.version_id) {
        setSelected(managed);
        setAuditEvents((await getKnowledgePolicyAudit(sessionId, managed.version_id)).events);
      }
      const alternative = versions.find((item) => item.document_version !== policy.document_version) ?? policies.find((item) => item.document_id === policy.document_id && item.document_version !== policy.document_version);
      setTargetVersion(alternative?.document_version ?? "");
      setIsCreatingDraft(false);
    } catch (requestError) {
      setError(errorFrom(requestError));
    } finally {
      setDetailLoading(false);
    }
  }

  useEffect(() => { void loadPolicies("", "all"); }, [sessionId]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void loadPolicies();
  }

  function startDraft() {
    setSelected(null);
    setEditor(emptyPolicyEditor());
    setTargetVersion("");
    setAuditEvents([]);
    setManagedVersions([]);
    setValidation(null);
    setActionStatus(null);
    setIsCreatingDraft(true);
    setError(null);
  }

  function updateEditor<K extends keyof PolicyEditorState>(key: K, value: PolicyEditorState[K]) {
    setEditor((current) => ({ ...current, [key]: value }));
  }

  function updateSection(index: number, key: "section" | "content", value: string) {
    setEditor((current) => ({
      ...current,
      sections: current.sections.map((section, sectionIndex) => sectionIndex === index ? { ...section, [key]: value } : section),
    }));
  }

  function addSection() {
    setEditor((current) => ({ ...current, sections: [...current.sections, { section: "New section", content: "" }] }));
  }

  function removeSection(index: number) {
    setEditor((current) => ({
      ...current,
      sections: current.sections.length <= 1 ? current.sections : current.sections.filter((_, sectionIndex) => sectionIndex !== index),
    }));
  }

  function validateEditor(): string | null {
    if (!editor.document_id.trim() || !editor.title.trim()) return "Document ID and title are required.";
    if (editor.sections.some((section) => !section.section.trim() || !section.content.trim())) return "Every policy section needs a heading and content.";
    return null;
  }

  async function applyMutation(action: "create" | "save" | "validate" | "index" | "publish" | "rollback") {
    const validationError = action === "publish" || action === "rollback" || action === "validate" || action === "index" ? null : validateEditor();
    if (validationError) {
      setError({ kind: "error", message: validationError, code: "invalid_policy_form" });
      return;
    }
    if (action !== "create" && !selected?.version_id) return;
    if (action === "rollback" && !targetVersion) {
      setError({ kind: "error", message: "Choose a target version before rolling back.", code: "target_version_required" });
      return;
    }

    setMutationAction(action);
    setError(null);
    setValidation(null);
    setActionStatus(null);
    try {
      let result: KnowledgePolicyMutation;
      if (action === "create") {
        result = await createKnowledgePolicy(sessionId, editor);
      } else if (action === "save") {
        result = await updateKnowledgePolicy(sessionId, selected!.version_id!, {
          expected_revision: selected!.revision ?? 0,
          release_id: editor.release_id,
          visibility: editor.visibility,
          sections: editor.sections,
        });
      } else if (action === "validate") {
        const response = await validateKnowledgePolicy(sessionId, selected!.version_id!);
        setValidation({ valid: response.valid, errors: response.errors });
        setActionStatus(response.valid ? "Validation passed." : "Validation found issues.");
        return;
      } else if (action === "index") {
        result = await indexKnowledgePolicy(sessionId, selected!.version_id!);
      } else if (action === "publish") {
        result = await publishKnowledgePolicy(sessionId, selected!.version_id!, selected!.revision ?? 0);
      } else {
        result = await rollbackKnowledgePolicy(sessionId, selected!.document_id, targetVersion, selected!.revision ?? 0);
      }
      setSelected(result);
      setEditor(editorFromPolicy(result));
      setIsCreatingDraft(false);
      setAuditEvents([]);
      const indexUnavailable = action === "index" && (result.status === "failed" || result.index_state === "UNAVAILABLE");
      setActionStatus(indexUnavailable ? "Index unavailable; publication remains blocked." : action === "create" ? "Draft created." : action === "save" ? "Draft saved." : action === "index" ? "Index refreshed." : action === "publish" ? "Policy published." : "Policy rolled back and published.");
      await loadPolicies();
      if (canEdit) setManagedVersions(await getKnowledgePolicyVersions(sessionId, result.document_id));
      if (result.version_id) setAuditEvents((await getKnowledgePolicyAudit(sessionId, result.version_id)).events);
      if (action === "rollback") setTargetVersion("");
    } catch (requestError) {
      setError(errorFrom(requestError));
    } finally {
      setMutationAction(null);
    }
  }

  async function loadAudit() {
    if (!selected) return;
    setAuditLoading(true);
    setError(null);
    try {
      if (!selected.version_id) return;
      if (selected.version_id) setAuditEvents((await getKnowledgePolicyAudit(sessionId, selected.version_id)).events);
    } catch (requestError) {
      setError(errorFrom(requestError));
    } finally {
      setAuditLoading(false);
    }
  }

  const selectedVersions = managedVersions.filter((policy) => policy.document_version !== selected?.document_version);
  const isDraft = selected ? ["draft", "indexing", "testable", "ready_for_test"].includes(selected.status) : false;
  const hasRevision = Boolean(selected?.version_id && selected?.revision !== null && selected?.revision !== undefined);

  return (
    <section className="workspace-view" aria-labelledby="knowledge-title">
      <div className="workspace-view-heading">
        <div><p className="eyebrow accent">Knowledge management</p><h2 id="knowledge-title">Knowledge base</h2><p className="muted">Drafts are versioned and server-authorized. Publishing and rollback carry the revision observed by this session.</p></div>
        {canEdit && <button className="primary-button" type="button" onClick={startDraft}>Create draft</button>}
      </div>
      {error && <ViewNotice error={error} />}
      <form className="knowledge-toolbar" onSubmit={submitSearch}>
        <label htmlFor="policy-search">Search policies<input id="policy-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search title or policy ID" /></label>
        <label htmlFor="policy-status">Status<select id="policy-status" value={status} onChange={(event) => { setStatus(event.target.value); void loadPolicies(query, event.target.value); }}><option value="all">All statuses</option><option value="published">Published</option><option value="draft">Draft</option><option value="unpublished">Unpublished</option></select></label>
        <button className="primary-button" type="submit" disabled={loading}>{loading ? "Searching…" : "Search catalog"}</button>
      </form>
      <div className="grid g3 knowledge-metrics">{[["Published sources",policies.filter(p=>p.status==='published').length],["Draft / review",policies.filter(p=>['draft','indexing','testable'].includes(p.status)).length],["Other versions",policies.filter(p=>!['published','draft','indexing','testable'].includes(p.status)).length]].map(([label,value])=><div className="card metric" key={label}><div className="metric-name">{label}</div><div className="metric-value">{loading||error?'—':value}</div><div className="metric-foot">Current filtered catalog</div></div>)}</div><div className="knowledge-layout">
        <div className="policy-list card pad" aria-label="Policy catalog"><div className="section-title">Policy documents</div><div className="section-sub">Published releases and isolated drafts</div>
          {loading && policies.length === 0 ? <div className="workspace-empty-state"><strong>Loading policies…</strong><span>Reading the authorized knowledge catalog.</span></div> : policyListUnavailable && policies.length === 0 ? <div className="workspace-empty-state" role="status"><strong>Policy catalog unavailable</strong><span>Retry the catalog search to check again.</span></div> : policies.length === 0 ? <div className="workspace-empty-state"><strong>No policies found</strong><span>Try a different search or status filter.</span></div> : policies.map((policy) => <button className={`policy-list-item ${selected?.document_id === policy.document_id && selected.document_version === policy.document_version ? "selected" : ""}`} type="button" key={`${policy.document_id}-${policy.document_version}`} onClick={() => void openPolicy(policy)}><span><strong>{policy.title}</strong><small>{policy.document_id} · {policy.document_version}</small></span><span className="policy-meta"><b>{policy.status}</b><small>{policy.section_count} sections</small></span></button>)}
        </div>
        <article className="policy-detail card pad" aria-live="polite">
          {detailLoading ? <div className="workspace-empty-state"><strong>Loading policy detail…</strong><span>Checking the selected version.</span></div> : selected ? <>
            <div className="policy-detail-heading"><div><p className="section-label">{selected.document_id} · {selected.document_version}</p><h3>{selected.title}</h3></div><span className="state-badge">{selected.status}</span></div>
            <dl className="policy-facts"><div><dt>Visibility</dt><dd>{selected.visibility}</dd></div><div><dt>Release</dt><dd>{selected.release_id ?? "Not provided"}</dd></div><div><dt>Revision</dt><dd>{selected.revision ?? "Unknown"}</dd></div><div><dt>Index</dt><dd>{selected.index_state ?? "Not provided"}</dd></div></dl>
            {canEdit && hasRevision && <div className="policy-action-bar">{isDraft && <button className="secondary-button" type="button" onClick={() => setIsCreatingDraft(false)}>Edit current version</button>}<button className="secondary-button" type="button" onClick={() => void applyMutation("validate")} disabled={mutationAction !== null}>{mutationAction === "validate" ? "Validating…" : "Validate"}</button><button className="secondary-button" type="button" onClick={() => void applyMutation("index")} disabled={mutationAction !== null}>{mutationAction === "index" ? "Indexing…" : "Refresh index"}</button><button className="secondary-button" type="button" onClick={() => void loadAudit()} disabled={auditLoading}>{auditLoading ? "Loading audit…" : "View audit"}</button>{isDraft && <button className="primary-button" type="button" onClick={() => void applyMutation("publish")} disabled={mutationAction !== null}>{mutationAction === "publish" ? "Publishing…" : "Publish version"}</button>}</div>}
            {validation && <div className={`policy-validation ${validation.valid ? "valid" : "invalid"}`} role="status"><strong>{validation.valid ? "Validation passed" : "Validation failed"}</strong>{validation.errors.length > 0 && <ul>{validation.errors.map((item) => <li key={item}>{item}</li>)}</ul>}</div>}
            {actionStatus && <p className="policy-action-status" role="status">{actionStatus}</p>}
            <div className="policy-sections">{selected.sections.map((section) => <section key={section.section}><h4>{section.section}</h4><p>{section.content}</p></section>)}</div>
            {canEdit && hasRevision && selectedVersions.length > 0 && <div className="policy-rollback-bar"><label htmlFor="rollback-version">Rollback target<select id="rollback-version" value={targetVersion} onChange={(event) => setTargetVersion(event.target.value)}><option value="">Choose a version</option>{selectedVersions.map((version) => <option key={version.document_version} value={version.document_version}>{version.document_version} · {version.status}</option>)}</select></label><button className="secondary-button" type="button" onClick={() => void applyMutation("rollback")} disabled={mutationAction !== null || !targetVersion}>{mutationAction === "rollback" ? "Rolling back…" : "Rollback"}</button></div>}
            {auditEvents.length > 0 && <section className="policy-audit" aria-labelledby="policy-audit-title"><div className="workspace-section-heading"><div><p className="section-label">Audit trail</p><h4 id="policy-audit-title">Version events</h4></div></div><ol>{auditEvents.map((event) => <li key={event.event_id}><strong>{event.action}</strong><span>{event.actor_id} · revision {event.revision}</span><time dateTime={event.created_at}>{formatDate(event.created_at)}</time></li>)}</ol></section>}
          </> : <div className="workspace-empty-state"><strong>Select a policy</strong><span>Choose a catalog entry to inspect its version, edit permissions, and audit history.</span></div>}
        </article>
      </div>
      {canEdit && (isCreatingDraft || selected) && (isCreatingDraft || selected?.status !== "published") && (
        <form className="policy-editor-card" onSubmit={(event) => { event.preventDefault(); void applyMutation(isCreatingDraft ? "create" : "save"); }}>
          <div className="workspace-section-heading"><div><p className="section-label">{isCreatingDraft ? "New draft" : "Draft editor"}</p><h3>{isCreatingDraft ? "Create a versioned policy draft" : "Edit draft content"}</h3><p className="muted">The server rechecks role, revision, validation, and publication state.</p></div><span className="staff-demo-pill">Admin action</span></div>
          <div className="policy-editor-meta"><label>Document ID<input value={editor.document_id} onChange={(event) => updateEditor("document_id", event.target.value)} disabled={!isCreatingDraft} required /></label><label>Title<input value={editor.title} onChange={(event) => updateEditor("title", event.target.value)} required /></label><label>Version <span>(optional)</span><input value={editor.document_version} onChange={(event) => updateEditor("document_version", event.target.value)} disabled={!isCreatingDraft} placeholder="v1" /></label><label>Release ID<input value={editor.release_id} onChange={(event) => updateEditor("release_id", event.target.value)} required /></label><label>Visibility<select value={editor.visibility} onChange={(event) => updateEditor("visibility", event.target.value as PolicyEditorState["visibility"])}><option value="public">Public customer evidence</option><option value="internal">Internal staff evidence</option></select></label></div>
          <div className="policy-editor-sections"><div className="workspace-section-heading"><h4>Sections</h4><button className="secondary-button compact-button" type="button" onClick={addSection}>Add section</button></div>{editor.sections.map((section, index) => <fieldset key={index}><legend>Section {index + 1}</legend><label>Heading<input value={section.section} onChange={(event) => updateSection(index, "section", event.target.value)} required /></label><label>Content<textarea value={section.content} onChange={(event) => updateSection(index, "content", event.target.value)} rows={4} required /></label>{editor.sections.length > 1 && <button className="text-button" type="button" onClick={() => removeSection(index)}>Remove section</button>}</fieldset>)}</div>
          <div className="policy-editor-actions"><button className="secondary-button" type="button" onClick={() => { setIsCreatingDraft(false); if (selected) setEditor(editorFromPolicy(selected)); }}>Cancel</button><button className="primary-button" type="submit" disabled={mutationAction !== null}>{mutationAction === "create" ? "Creating draft…" : mutationAction === "save" ? "Saving draft…" : isCreatingDraft ? "Create draft" : "Save changes"}</button></div>
        </form>
      )}
    </section>
  );
}

function TeamView({ sessionId, surface, production }: { sessionId: string; surface: "team"|"settings"; production:boolean }) {
  const [members, setMembers] = useState<WorkspaceTeamMember[]>([]);
  const [settings, setSettings] = useState<WorkspaceSettings | null>(null);
  const [error, setError] = useState<ViewError | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [team, workspace] = await Promise.all([getWorkspaceTeam(sessionId), getWorkspaceSettings(sessionId)]);
      setMembers(team.members);
      setSettings(workspace.settings);
    } catch (requestError) {
      setMembers([]);
      setSettings(null);
      setError(errorFrom(requestError));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, [sessionId]);

  return (
    <section className="workspace-view" aria-labelledby="team-title">
      <div className="workspace-view-heading"><div><p className="eyebrow accent">Team and settings</p><h2 id="team-title">{surface==='team'?'Team & access':'Workspace settings'}</h2><p className="muted">Role grants and workspace settings are displayed from the authorized API. This view does not offer unsupported mutations.</p></div><button className="secondary-button" type="button" onClick={() => void load()} disabled={loading}>{loading ? "Refreshing…" : "Refresh workspace"}</button></div>
      {error && <ViewNotice error={error} />}
      {loading && !settings ? <div className="workspace-empty-state" role="status"><strong>Loading workspace…</strong><span>Checking team grants and settings.</span></div> : settings ? surface==='team'?<section className="card pad"><div className="section-head"><div><div className="section-title">Staff role model</div><div className="section-sub">Actual grants from the authorized workspace API</div></div><span className="badge blue">LOCAL DEMO</span></div><div className="tablewrap"><table className="table"><thead><tr><th>Member</th><th>Actor ID</th><th>Role</th><th>Permissions</th></tr></thead><tbody>{members.map(member=><tr key={member.actor_id}><td className="maincell">{member.display_name}</td><td>{member.actor_id}</td><td>{member.role}</td><td style={{whiteSpace:'normal'}}>{member.permissions.join(' · ')||'None returned'}</td></tr>)}</tbody></table></div>{members.length===0&&<p className="helper">No team members returned.</p>}<div className="flag soft" style={{marginTop:18}}><Icon name="lock"/> Roles are server-controlled. No user provisioning or permission changes are available here.</div></section>:<div className="grid g64"><section className="card pad"><div className="section-title">Workspace profile</div><div className="section-sub">Read-only configuration from the server</div><div className="grid g2" style={{marginTop:18}}>{[['Workspace',settings.merchant_name],['Environment',settings.environment],['Retrieval',settings.retrieval_mode],['Generation',settings.generation_mode],['Data mode',settings.synthetic_data?'Synthetic local records':'Not marked synthetic']].map(([label,value])=><label className="field" key={label}>{label}<input className="input" value={value} readOnly/></label>)}</div></section><section className="card pad"><div className="section-title">Non-configurable security boundaries</div><div className="section-sub">Required backend safeguards, not user toggles</div>{['Customer and staff authorization','Order ownership checks','Separate human refund approval','No autonomous refund writes','Internal policy isolation'].map(label=><div className="kv" key={label}><span className="key">{label}</span><span className="badge gray">REQUIRED</span></div>)}<div className="notice-inline"><Icon name="lock"/> These are release requirements, not fresh security test results.</div></section></div>:null}
    </section>
  );
}

export default function WorkspaceSurface(props: WorkspaceSurfaceProps) {
  if (!props.session) return <><PageHeading title={{overview:"Overview",knowledge:"Knowledge base",team:"Team & access",settings:"Workspace settings"}[props.activeSurface]} subtitle={props.production ? "Your authorized workspace is unavailable." : "Establish a local demo session to view authorized workspace records."}/><WorkspaceLogin isStarting={props.isStarting} onStartSession={props.onStartSession} production={props.production} /></>;
  const sessionId = props.session.session_id;
  return (
    <>
      {props.production && <div className="flag warning production-capability-note"><Icon name="info"/><span><b>Store connection not configured.</b> Live store and payment connections are unavailable for this workspace.</span></div>}
      <div className="workspace-session-toolbar">
        <span>Signed in as {props.session.actor.display_name}</span>
        <button className="secondary-button compact-button" type="button" onClick={props.onLogout} disabled={props.isLoggingOut}>
          {props.isLoggingOut ? "Ending..." : "End session"}
        </button>
      </div>
      {props.activeSurface === "overview" && <OverviewView sessionId={sessionId} actorName={props.session.actor.display_name} navigate={props.navigate} openHandoffs={props.openHandoffs} allowed={props.allowed} />}
      {props.activeSurface === "knowledge" && <KnowledgeView sessionId={sessionId} canEdit={props.session.actor.role === "merchant_admin"} production={props.production} />}
      {(props.activeSurface === "team" || props.activeSurface === "settings") && <TeamView sessionId={sessionId} surface={props.activeSurface} production={props.production} />}
    </>
  );
}
