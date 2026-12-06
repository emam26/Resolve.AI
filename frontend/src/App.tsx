import { FormEvent, useState, useEffect, useRef } from "react";
import {
  ApiError,
  AppendMessageResponse,
  appendSupportMessage,
  appendCustomerMessage,
  approveRefund,
  claimSupportConversation,
  createRefund,
  createWidgetConversation,
  ConversationResponse,
  DemoLoginResponse,
  getRefunds,
  getOrderSummary,
  getCaseOrder, loginProduction, productionMode, forgetProductionCsrf, setProductionSessionExpiredHandler,
  getSupportInbox,
  handoffCustomerConversation,
  loginDemoRefundApprover,
  loginDemoMerchantAdmin,
  loginDemoSupport,
  loginDemoCustomer,
  logoutSession,
  rejectRefund,
  resolveSupportConversation,
  RefundSummary,
  OrderSummary,
  SupportConversationSummary,
} from "./api";
import WorkspaceSurface, { WorkspaceSurfaceName } from "./WorkspaceSurface";
import "./styles.css";
import "./reference.css";
import "./redesign.css";
import "./customer-experience.css";
import "./product-refinement.css";
import {
  DesignShell,
  Icon,
  PageHeading,
  conversationStateLabel,
  isSurface,
  messageAuthorLabel,
  roleLabel,
  refundStateLabel,
  type Surface,
} from "./DesignShell";
import ExtraSurface from "./ExtraSurface";
import { SupportKnowledgeGaps, SupportNotes } from "./SupportNotes";
import { AccessLayout, ContactPage, DemoAccessPage, GoogleAccessOption, LandingPage, currentPublicRoute, publicPath } from "./PublicPages";

type NoticeKind = "error" | "denial";

interface Notice {
  kind: NoticeKind;
  message: string;
  code?: string;
}

type AppSurface = Surface;

function noticeFromError(error: unknown): Notice {
  if (error instanceof ApiError) {
    return {
      kind: error.status === 401 || error.status === 403 || error.status === 404 ? "denial" : "error",
      message: error.message,
      code: error.code,
    };
  }
  return { kind: "error", message: productionMode ? "Something went wrong while contacting ResolveAI." : "Something went wrong while contacting the local API." };
}

function noticeTitle(notice: Notice): string {
  if (notice.kind === "denial") return "Request denied";
  return productionMode ? "Service error" : "Local API error";
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function formatCents(value: number): string {
  return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" }).format(value / 100);
}

const rolePages: Record<string, Surface[]> = {
  support_agent: ["overview","support","tickets","orders","knowledge"],
  refund_approver: ["overview","refunds","knowledge"],
  merchant_admin: ["overview","knowledge","playground","evaluations","ai-gateway","onboarding","integrations","team","audit","settings"],
  customer: [],
};
const inboxFilters = ["All", "Handoff", "Human", "AI"] as const;
type InboxFilter = typeof inboxFilters[number];
const inboxStates = { Handoff: "HANDOFF_QUEUED", Human: "HUMAN_ACTIVE", AI: "AI_ACTIVE" };
const customerTopics = [
  { title: "Track an order", icon: "bag", order: "order_1001", text: "What is the status of my order?" },
  { title: "Ask about returns", icon: "book", order: "", text: "What is your return policy?" },
  { title: "Contact support", icon: "chat", order: "", text: "I would like to speak to a person." },
] as const;

function matchesInboxState(state: string, filter: InboxFilter): boolean {
  return filter === "All" || inboxStates[filter] === state;
}

export default function App() {
  const [identity,setIdentity] = useState<DemoLoginResponse|null>(null);
  const [username,setUsername] = useState(""); const [password,setPassword] = useState("");
  const [busy,setBusy] = useState(false); const [error,setError] = useState("");
  const route = currentPublicRoute();
  const hasSurface = new URLSearchParams(window.location.search).has("surface");
  // Preserve previously shared signup URLs without offering account creation.
  if (route === "contact" || route === "signup") return <ContactPage />;
  if (route === "" && !hasSurface) return <LandingPage />;
  if (!productionMode && route === "login" && !hasSurface) return <DemoAccessPage />;
  if (!productionMode) return <Application/>;
  if(identity) return <Application key={identity.actor.actor_id} productionIdentity={identity} onSignedOut={(message)=>{forgetProductionCsrf();setIdentity(null);setError(message??"");}}/>;
  async function signIn(e:FormEvent<HTMLFormElement>) {
    e.preventDefault(); if(busy)return; setBusy(true);setError("");
    try {
      const nextIdentity = await loginProduction(username,password);
      if (route === "login" && !hasSurface) window.history.replaceState({}, "", publicPath("app"));
      setIdentity(nextIdentity);
    }
    catch(e){forgetProductionCsrf();setError(noticeFromError(e).message);}
    finally{setPassword("");setBusy(false);}
  }
  return <AccessLayout title="Welcome back." description="Sign in with your provisioned ResolveAI account.">
    <form className="pub-access-form" onSubmit={signIn}>
      <label>Username<input autoComplete="username" required value={username} onChange={e=>setUsername(e.target.value)}/></label>
      <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/></label>
      <button className="pub-button pub-primary pub-full" disabled={busy}>{busy?"Signing in…":"Sign in"}</button>
      {error&&<div role="alert">{error}</div>}
    </form>
    <GoogleAccessOption />
    <p className="pub-auth-switch">Interested in ResolveAI? <a href={publicPath("contact")}>Contact us</a></p>
  </AccessLayout>;
}
function Application({productionIdentity,onSignedOut}:{productionIdentity?:DemoLoginResponse;onSignedOut?:(message?:string)=>void}) {
  const querySurface = new URLSearchParams(window.location.search).get("surface");
  const widgetOnly = productionIdentity ? productionIdentity.actor.role === "customer" : querySurface === "widget";
  const allowed = productionIdentity ? rolePages[productionIdentity.actor.role] ?? [] : undefined;
  const [inboxSearch, setInboxSearch] = useState("");
  const [inboxFilter, setInboxFilter] = useState<InboxFilter>("All");
  const inboxSearchInput = useRef<HTMLInputElement>(null);
  const staffConversationHeading = useRef<HTMLHeadingElement>(null);
  const backToInboxButton = useRef<HTMLButtonElement>(null);
  const [selectedRefundId, setSelectedRefundId] = useState<string | null>(null);
  const [caseOrder, setCaseOrder] = useState<{caseId:string;order:OrderSummary} | null>(null);
  const [caseOrderLoading, setCaseOrderLoading] = useState(false);
  const [session, setSession] = useState<DemoLoginResponse | null>(productionIdentity?.actor.role === "customer" ? productionIdentity! : null);
  const [activeSurface, setActiveSurface] = useState<AppSurface>(
    isSurface(querySurface) && (!allowed || allowed.includes(querySurface)) ? querySurface : "overview",
  );
  const [conversation, setConversation] = useState<ConversationResponse | null>(null);
  const [latestResolution, setLatestResolution] = useState<AppendMessageResponse | null>(null);
  const [orderId, setOrderId] = useState(productionIdentity ? "" : "order_1001");
  const [orderSummary, setOrderSummary] = useState<OrderSummary | null>(null);
  const [draft, setDraft] = useState("");
  const customerOrder = useRef<HTMLInputElement>(null);
  const customerMessage = useRef<HTMLTextAreaElement>(null);
  const customerTranscript = useRef<HTMLDivElement>(null);
  const customerStatus = useRef<HTMLDivElement>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [isLookingUpOrder, setIsLookingUpOrder] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [isHandingOff, setIsHandingOff] = useState(false);
  const [staffSession, setStaffSession] = useState<DemoLoginResponse | null>(productionIdentity?.actor.role === "support_agent" ? productionIdentity! : null);
  const [supportInbox, setSupportInbox] = useState<SupportConversationSummary[]>([]);
  const supportInboxRequest = useRef(0);
  const [supportInboxLoaded, setSupportInboxLoaded] = useState(false);
  const [selectedSupportConversationId, setSelectedSupportConversationId] = useState<string | null>(null);
  const [staffDraft, setStaffDraft] = useState("");
  const [staffNotice, setStaffNotice] = useState<Notice | null>(null);
  const [inboxLoadError, setInboxLoadError] = useState<Notice | null>(null);
  const [supportRefundAmount, setSupportRefundAmount] = useState("25.00");
  const [supportRefundReason, setSupportRefundReason] = useState("Delivery delay review");
  const [supportRefundNotice, setSupportRefundNotice] = useState<string | null>(null);
  const [supportRefundRequestKey, setSupportRefundRequestKey] = useState<string | null>(null);
  const [isCreatingRefund, setIsCreatingRefund] = useState(false);
  const [isStaffStarting, setIsStaffStarting] = useState(false);
  const [isInboxLoading, setIsInboxLoading] = useState(false);
  const [isClaiming, setIsClaiming] = useState(false);
  const [isStaffSending, setIsStaffSending] = useState(false);
  const [isResolving, setIsResolving] = useState(false);
  const [approverSession, setApproverSession] = useState<DemoLoginResponse | null>(productionIdentity?.actor.role === "refund_approver" ? productionIdentity! : null);
  const [refunds, setRefunds] = useState<RefundSummary[]>([]);
  const [refundLoadError, setRefundLoadError] = useState<Notice | null>(null);
  const [refundFilter, setRefundFilter] = useState<"pending" | "all">("pending");
  const [refundNotice, setRefundNotice] = useState<Notice | null>(null);
  const [isApproverStarting, setIsApproverStarting] = useState(false);
  const [isRefundsLoading, setIsRefundsLoading] = useState(false);
  const [activeRefundActionId, setActiveRefundActionId] = useState<string | null>(null);
  const refundOutcome = useRef<HTMLParagraphElement>(null);
  const [workspaceSession, setWorkspaceSession] = useState<DemoLoginResponse | null>(productionIdentity && productionIdentity.actor.role !== "customer" ? productionIdentity! : null);
  const [isWorkspaceStarting, setIsWorkspaceStarting] = useState(false);
  const [workspaceLoginNotice, setWorkspaceLoginNotice] = useState<Notice | null>(null);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  useEffect(() => {
    if (!productionIdentity) {
      setProductionSessionExpiredHandler(null);
      return;
    }
    setProductionSessionExpiredHandler(() => {
      onSignedOut?.("Your provisioned session expired. Sign in again.");
    });
    return () => setProductionSessionExpiredHandler(null);
  }, [onSignedOut, productionIdentity]);

  useEffect(()=>{if(productionIdentity?.actor.role==='support_agent')void loadSupportInbox("");if(productionIdentity?.actor.role==='refund_approver')void loadRefunds("");},[]);
  useEffect(() => {
    if (conversation?.conversation_id) customerMessage.current?.focus();
    else if (session) customerOrder.current?.focus();
  }, [conversation?.conversation_id, session]);
  useEffect(() => {
    if (customerTranscript.current) customerTranscript.current.scrollTop = customerTranscript.current.scrollHeight;
  }, [conversation?.messages.length]);
  useEffect(() => {
    if (conversation?.state === "HANDOFF_QUEUED") customerStatus.current?.focus();
  }, [conversation?.state]);

  async function startDemoSession() {
    if (productionIdentity || isStarting) return;
    setNotice(null);
    setConversation(null);
    setLatestResolution(null);
    setOrderSummary(null);
    setIsStarting(true);
    try {
      setSession(await loginDemoCustomer());
    } catch (error) {
      setSession(null);
      setNotice(noticeFromError(error));
    } finally {
      setIsStarting(false);
    }
  }

  async function endSession(
    sessionId: string,
    clearLocalSession: () => void,
    showError: (notice: Notice) => void,
  ) {
    if (isLoggingOut) return;
    setIsLoggingOut(true);
    let logoutError: string | undefined;
    try {
      await logoutSession(sessionId);
    } catch (error) {
      logoutError = "Server logout was not confirmed. Sign in again only on a trusted device.";
      showError(noticeFromError(error));
    } finally {
      // Never retain a bearer credential in the browser after a logout attempt,
      // including when the server is temporarily unavailable.
      clearLocalSession();
      setIsLoggingOut(false);
      if(productionIdentity) onSignedOut?.(logoutError);
    }
  }

  async function endCustomerSession() {
    if (!session) return;
    setNotice(null);
    await endSession(
      session.session_id,
      () => {
        setSession(null);
        setDraft("");
        setConversation(null);
        setLatestResolution(null);
        setOrderSummary(null);
      },
      setNotice,
    );
  }

  async function beginConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session || isCreating || isLookingUpOrder || isLoggingOut) return;

    setNotice(null);
    setIsCreating(true);
    try {
      setConversation(await createWidgetConversation(session.session_id, orderId.trim() || null));
      setLatestResolution(null);
    } catch (error) {
      setNotice(noticeFromError(error));
    } finally {
      setIsCreating(false);
    }
  }

  async function lookupOrder() {
    if (!session || isLookingUpOrder || isCreating || isLoggingOut || !orderId.trim()) return;

    setNotice(null);
    setOrderSummary(null);
    setIsLookingUpOrder(true);
    try {
      setOrderSummary(await getOrderSummary(session.session_id, orderId.trim()));
    } catch (error) {
      setNotice(noticeFromError(error));
    } finally {
      setIsLookingUpOrder(false);
    }
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session || !conversation || isSending || isHandingOff || isLoggingOut) return;

    const content = draft.trim();
    if (!content) {
      setNotice({ kind: "error", message: "Enter a message before sending." });
      return;
    }

    setNotice(null);
    setIsSending(true);
    try {
      const response = await appendCustomerMessage(
        session.session_id,
        conversation.conversation_id,
        content,
      );
      setConversation((current) =>
        current
          ? {
              ...current,
              state: response.state,
              messages: [
                ...current.messages,
                response.message,
                ...(response.assistant_reply ? [response.assistant_reply] : []),
              ],
            }
          : current,
      );
      setLatestResolution(response);
      setDraft("");
    } catch (error) {
      setNotice(noticeFromError(error));
    } finally {
      setIsSending(false);
    }
  }

  async function requestHumanSupport() {
    if (!session || !conversation || isHandingOff || isSending || isLoggingOut) return;
    setNotice(null);
    setIsHandingOff(true);
    try {
      setConversation(
        await handoffCustomerConversation(session.session_id, conversation.conversation_id),
      );
    } catch (error) {
      setNotice(noticeFromError(error));
    } finally {
      setIsHandingOff(false);
    }
  }

  async function loadSupportInbox(sessionId: string) {
    const requestId = ++supportInboxRequest.current;
    setIsInboxLoading(true);
    setInboxLoadError(null);
    try {
      const response = await getSupportInbox(sessionId);
      if (requestId !== supportInboxRequest.current) return;
      setSupportInbox(response.conversations);
      setSupportInboxLoaded(true);
      setSelectedSupportConversationId((current) =>
        current && response.conversations.some((item) => item.conversation_id === current)
          ? current
          : response.conversations.find((item) => matchesInboxState(item.state, inboxFilter))?.conversation_id ?? null,
      );
    } catch (error) {
      if (requestId !== supportInboxRequest.current) return;
      setInboxLoadError(noticeFromError(error));
    } finally {
      if (requestId === supportInboxRequest.current) setIsInboxLoading(false);
    }
  }

  async function startStaffSession() {
    if(productionIdentity) return;
    setStaffNotice(null);
    setSupportInboxLoaded(false);
    setIsStaffStarting(true);
    try {
      const nextSession = await loginDemoSupport();
      setStaffSession(nextSession);
      await loadSupportInbox(nextSession.session_id);
    } catch (error) {
      setStaffSession(null);
      setStaffNotice(noticeFromError(error));
    } finally {
      setIsStaffStarting(false);
    }
  }

  async function endStaffSession() {
    if (!staffSession || isLoggingOut) return;
    // A response authorized under this session must not repopulate the queue
    // after logout clears the local staff identity.
    supportInboxRequest.current += 1;
    setStaffNotice(null);
    await endSession(
      staffSession.session_id,
      () => {
        // Invalidate again at the local-session boundary in case another
        // inbox entry point ran while the server logout request was pending.
        supportInboxRequest.current += 1;
        setStaffSession(null);
        setSupportInbox([]);
        setSupportInboxLoaded(false);
        setIsInboxLoading(false);
        setInboxLoadError(null);
        setCaseOrder(null);
        setSelectedSupportConversationId(null);
        setStaffDraft("");
        setSupportRefundNotice(null);
        setSupportRefundRequestKey(null);
      },
      setStaffNotice,
    );
  }

  async function startWorkspaceSession() {
    if(productionIdentity) return;
    setWorkspaceLoginNotice(null);
    setIsWorkspaceStarting(true);
    try {
      setWorkspaceSession(await loginDemoMerchantAdmin());
    } catch (error) {
      setWorkspaceSession(null);
      setWorkspaceLoginNotice(noticeFromError(error));
    } finally {
      setIsWorkspaceStarting(false);
    }
  }

  async function endWorkspaceSession() {
    if (!workspaceSession) return;
    setWorkspaceLoginNotice(null);
    await endSession(
      workspaceSession.session_id,
      () => setWorkspaceSession(null),
      setWorkspaceLoginNotice,
    );
  }

  function navigateSurface(surface: AppSurface) {
    if(allowed && !allowed.includes(surface)) return;
    setActiveSurface(surface);
    const nextQuery = `?surface=${surface}`;
    window.history.replaceState({}, "", `${window.location.pathname}${nextQuery}`);
  }

  function openHandoffs() {
    setInboxSearch("");
    setInboxFilter("Handoff");
    setSelectedSupportConversationId(supportInbox.find((item) => item.state === "HANDOFF_QUEUED")?.conversation_id ?? null);
    navigateSurface("support");
  }

  async function refreshStaffInbox() {
    if (!staffSession || isInboxLoading || isLoggingOut) return;
    setStaffNotice(null);
    await loadSupportInbox(staffSession.session_id);
  }

  function replaceSupportConversation(updated: SupportConversationSummary) {
    setSupportInbox((current) => {
      const existing = current.some((item) => item.conversation_id === updated.conversation_id);
      return existing
        ? current.map((item) => item.conversation_id === updated.conversation_id ? updated : item)
        : [updated, ...current];
    });
    setSelectedSupportConversationId(updated.conversation_id);
  }

  async function claimSelectedConversation() {
    const selected = supportInbox.find((item) => item.conversation_id === selectedSupportConversationId);
    if (!staffSession || !selected || isClaiming) return;

    setStaffNotice(null);
    setIsClaiming(true);
    try {
      replaceSupportConversation(
        await claimSupportConversation(staffSession.session_id, selected.conversation_id),
      );
    } catch (error) {
      setStaffNotice(noticeFromError(error));
    } finally {
      setIsClaiming(false);
    }
  }

  async function sendStaffMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const selected = supportInbox.find((item) => item.conversation_id === selectedSupportConversationId);
    const content = staffDraft.trim();
    if (!staffSession || !selected || isStaffSending) return;
    if (selected.state !== "HUMAN_ACTIVE") {
      setStaffNotice({ kind: "denial", message: "Claim the conversation before replying." });
      return;
    }
    if (!content) {
      setStaffNotice({ kind: "error", message: "Enter a reply before sending." });
      return;
    }

    setStaffNotice(null);
    setIsStaffSending(true);
    try {
      const response = await appendSupportMessage(
        staffSession.session_id,
        selected.conversation_id,
        content,
      );
      setSupportInbox((current) => current.map((item) => item.conversation_id === selected.conversation_id
        ? { ...item, state: response.state, messages: [...item.messages, response.message] }
        : item));
      setStaffDraft("");
    } catch (error) {
      setStaffNotice(noticeFromError(error));
    } finally {
      setIsStaffSending(false);
    }
  }

  async function resolveSelectedConversation() {
    const selected = supportInbox.find((item) => item.conversation_id === selectedSupportConversationId);
    if (!staffSession || !selected || isResolving) return;

    setStaffNotice(null);
    setIsResolving(true);
    try {
      replaceSupportConversation(
        await resolveSupportConversation(staffSession.session_id, selected.conversation_id),
      );
    } catch (error) {
      setStaffNotice(noticeFromError(error));
    } finally {
      setIsResolving(false);
    }
  }

  async function submitRefundRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const selected = supportInbox.find((item) => item.conversation_id === selectedSupportConversationId);
    if (!staffSession || !selected || selected.state !== "HUMAN_ACTIVE" || isCreatingRefund) return;

    const amountDollars = Number.parseFloat(supportRefundAmount);
    const reason = supportRefundReason.trim();
    if (!Number.isFinite(amountDollars) || amountDollars <= 0 || amountDollars > 50 || !reason) {
      setStaffNotice({ kind: "error", message: "Enter a refund amount from $0.01 to $50.00 and a reason." });
      return;
    }

    setStaffNotice(null);
    setSupportRefundNotice(null);
    setIsCreatingRefund(true);
    const idempotencyKey = supportRefundRequestKey ?? `support-ui-${selected.conversation_id}-${Date.now()}`;
    if (supportRefundRequestKey === null) {
      setSupportRefundRequestKey(idempotencyKey);
    }
    try {
      const created = await createRefund(
        staffSession.session_id,
        selected.conversation_id,
        {
          amount_cents: Math.round(amountDollars * 100),
          reason,
          idempotency_key: idempotencyKey,
        },
      );
      setSupportRefundNotice(`${created.refund_id} is pending separate approver review.`);
      if (approverSession) await loadRefunds(approverSession.session_id);
      setSupportRefundAmount("25.00");
      setSupportRefundReason("Delivery delay review");
      setSupportRefundRequestKey(null);
    } catch (error) {
      setStaffNotice(noticeFromError(error));
    } finally {
      setIsCreatingRefund(false);
    }
  }

  async function loadRefunds(sessionId: string) {
    setIsRefundsLoading(true);
    try {
      const response = await getRefunds(sessionId);
      setRefunds(response.refunds);
      setRefundLoadError(null);
    } catch (error) {
      setRefundLoadError(noticeFromError(error));
    } finally {
      setIsRefundsLoading(false);
    }
  }

  async function startApproverSession() {
    if(productionIdentity) return;
    setRefundNotice(null);
    setIsApproverStarting(true);
    try {
      const nextSession = await loginDemoRefundApprover();
      setApproverSession(nextSession);
      await loadRefunds(nextSession.session_id);
    } catch (error) {
      setApproverSession(null);
      setRefundNotice(noticeFromError(error));
    } finally {
      setIsApproverStarting(false);
    }
  }

  async function endApproverSession() {
    if (!approverSession) return;
    setRefundNotice(null);
    await endSession(
      approverSession.session_id,
      () => {
        setApproverSession(null);
        setRefunds([]);
        setRefundLoadError(null);
        setSelectedRefundId(null);
        setActiveRefundActionId(null);
      },
      setRefundNotice,
    );
  }

  async function refreshRefunds() {
    if (!approverSession || isRefundsLoading) return;
    setRefundNotice(null);
    await loadRefunds(approverSession.session_id);
  }

  async function decideRefund(refundId: string, decision: "approve" | "reject") {
    if (!approverSession || activeRefundActionId || refundLoadError || isRefundsLoading || isLoggingOut) return;

    setRefundNotice(null);
    setActiveRefundActionId(refundId);
    try {
      const updated = decision === "approve"
        ? await approveRefund(approverSession.session_id, refundId)
        : await rejectRefund(approverSession.session_id, refundId);
      setRefunds((current) => current.map((refund) =>
        refund.refund_id === updated.refund_id ? updated : refund,
      ));
      setRefundFilter("all");
      setSelectedRefundId(updated.refund_id);
      requestAnimationFrame(() => refundOutcome.current?.focus());
    } catch (error) {
      setRefundNotice(noticeFromError(error));
    } finally {
      setActiveRefundActionId(null);
    }
  }

  const selectedSupportConversation = supportInbox.find(
    (item) => item.conversation_id === selectedSupportConversationId,
  ) ?? null;
  const visibleRefunds = refundFilter === "pending"
    ? refunds.filter((refund) => refund.state === "PENDING_REVIEW")
    : refunds;

  const selectedRefund = visibleRefunds.find(r=>r.refund_id===selectedRefundId)??visibleRefunds[0];
  const searchTerm = inboxSearch.trim().toLowerCase();
  const filteredInbox = supportInbox.filter((item) => matchesInboxState(item.state, inboxFilter) &&
    `${item.customer_id ?? ""} ${item.conversation_id} ${item.order_id ?? ""} ${item.messages.at(-1)?.content ?? ""}`.toLowerCase().includes(searchTerm));
  const selectedOutsideResults = selectedSupportConversation && !filteredInbox.includes(selectedSupportConversation);
  async function lookupCaseOrder(){if(!staffSession||!selectedSupportConversation?.order_id)return;setCaseOrderLoading(true);setCaseOrder(null);setStaffNotice(null);try{setCaseOrder({caseId:selectedSupportConversation.conversation_id,order:await getCaseOrder(staffSession.session_id,selectedSupportConversation.conversation_id)});}catch(error){setStaffNotice(noticeFromError(error));}finally{setCaseOrderLoading(false);}}
  const ChatHeading = widgetOnly ? "h1" : "h2";
  const orderUnavailable = notice?.code === "order_not_found";
  const orderBusy = isCreating || isLookingUpOrder || isLoggingOut;
  const chatBusy = isSending || isHandingOff || isLoggingOut;
  const widgetNotice = notice && <div className={`notice ${notice.kind} widget-error`} id="widget-error" role="alert">
    <strong>{orderUnavailable ? "Check the order ID" : noticeTitle(notice)}</strong>
    <span>{notice.message}</span>
  </div>;
  const customerView = <section className="customer-preview customer-experience" aria-labelledby="widget-title">
          <span className="sr-only" id="widget-title">Customer support</span>
          <section className="chat-card widget-frame" aria-labelledby="chat-title">
            <div className="chat-header widget-head">
              <span className="brand-mark-frame chat-avatar-frame" aria-hidden="true">
                <img className="chat-avatar brand-mark-image" src={`${import.meta.env.BASE_URL}branding/resolveai-mark.png`} alt="" />
              </span>
              <div>
                <ChatHeading id="chat-title">ShopEase support</ChatHeading>
                <p>Powered by ResolveAI</p>
              </div>
            </div>

            {session && <div className="widget-session"><span>{session.actor.display_name}</span><button className="btn sm" type="button" onClick={()=>void endCustomerSession()} disabled={orderBusy || chatBusy}>End session</button></div>}
            {!session ? (
              <div className="widget-start">
                <h3>What can we help with?</h3>
                <p className="widget-muted">Choose a starting point. You’ll review your message before sending it.</p>
                <div className="widget-topics" role="group" aria-label="Conversation topics">
                  {customerTopics.map((topic) => <button className="btn" key={topic.title} type="button" disabled={isStarting || isLoggingOut} onClick={() => {
                    setOrderId(topic.order);
                    setDraft(topic.text);
                    void startDemoSession();
                  }}><Icon name={topic.icon} />{topic.title}</button>)}
                </div>
                {widgetNotice}
                <div className="widget-start-footer">
                  <p className="widget-muted"><strong>Demo only.</strong> Use fictional order information.</p>
                  <button className="primary-button" type="button" onClick={startDemoSession} disabled={isStarting || isLoggingOut}>{isStarting ? "Starting demo session…" : "Start Demo Customer session"}</button>
                </div>
              </div>
            ) : !conversation ? (
              <form className="conversation-start" onSubmit={beginConversation}>
                <div>
                  <h3>Start a conversation</h3>
                  <p className="widget-muted" id="order-hint">Add an order ID for order help, or leave it blank to ask about store policies.</p>
                </div>
                <label htmlFor="order-id">Order ID <span>(optional)</span></label>
                <input
                  ref={customerOrder}
                  id="order-id"
                  value={orderId}
                  onChange={(event) => {
                    setOrderId(event.target.value);
                    setOrderSummary(null);
                    setNotice(null);
                  }}
                  placeholder={productionIdentity ? undefined : "order_1001"}
                  autoComplete="off"
                  disabled={orderBusy}
                  aria-invalid={orderUnavailable || undefined}
                  aria-describedby={orderUnavailable ? "order-hint widget-error" : "order-hint"}
                />
                {widgetNotice}
                {draft && <p className="widget-draft-preview"><strong>Starting message</strong><span>{draft}</span></p>}
                <div className="conversation-actions">
                  <button
                    className="secondary-button"
                    type="button"
                    onClick={() => void lookupOrder()}
                    disabled={orderBusy || !orderId.trim()}
                  >
                    {isLookingUpOrder ? "Checking order" : "Check order status"}
                  </button>
                  <button className="primary-button" type="submit" disabled={orderBusy}>
                  {isCreating ? "Opening conversation…" : "Open widget conversation"}
                  </button>
                </div>
                {orderSummary && (
                  <section className="order-summary" aria-labelledby="order-lookup-title" aria-live="polite">
                    <div className="order-summary-heading">
                      <div>
                        <span className="section-label">Authorized order lookup</span>
                        <h4 id="order-lookup-title">{orderSummary.order_id}</h4>
                      </div>
                      <span className="state-badge">{orderSummary.status}</span>
                    </div>
                    <dl className="order-facts">
                      <div><dt>Payment</dt><dd>{orderSummary.payment_status}</dd></div>
                      <div><dt>Shipment</dt><dd>{orderSummary.shipment_status}</dd></div>
                      <div><dt>Estimated delivery</dt><dd>{orderSummary.estimated_delivery_date ?? "Not provided"}</dd></div>
                    </dl>
                  </section>
                )}
              </form>
            ) : (
              <>
                <div className="conversation-meta">
                  <span>Conversation {conversation.conversation_id}</span>
                  <span className="state-badge">{conversationStateLabel(conversation.state, true)}</span>
                </div>
                <div ref={customerTranscript} className="transcript" role="log" aria-label="Conversation messages" tabIndex={0}>
                  {conversation.messages.length === 0 ? (
                    <div className="empty-transcript">
                      <Icon name="chat" size={22} />
                      <p>No messages yet.</p>
                      <span>Send an order or policy question to begin.</span>
                    </div>
                  ) : (
                    conversation.messages.map((message) => (
                      <article className={`message ${message.author_type === "customer" ? "customer-message" : "other-message"}`} key={message.message_id}>
                        <div className="message-author">
                          <span>{messageAuthorLabel(message.author_type, true)}</span>
                          <time dateTime={message.created_at}>{formatTimestamp(message.created_at)}</time>
                        </div>
                        <p>{message.content}</p>
                      </article>
                    ))
                  )}
                </div>

                {latestResolution && (
                  <div className="resolution-panel" role="status">
                    <div className="resolution-heading">
                      <div>
                        <strong>{latestResolution.handoff_reason ? "Human review recommended" : "Grounded answer"}</strong>
                      </div>
                      <span className="state-badge">
                        {productionIdentity
                          ? (latestResolution.handoff_reason ? "Needs human review" : latestResolution.evidence.length > 0 ? "Published policy" : "Order information")
                          : `${latestResolution.retrieval_mode} · ${latestResolution.generation_mode}`}
                      </span>
                    </div>
                    {latestResolution.evidence.length > 0 ? (
                      <details className="policy-disclosure" key={latestResolution.message.message_id}>
                        <summary>View {latestResolution.evidence.length} policy {latestResolution.evidence.length === 1 ? "source" : "sources"}</summary>
                        <div className="citation-list">
                        {latestResolution.evidence.map((evidence) => (
                          <div className="citation" key={`${evidence.document_id}-${evidence.document_version}-${evidence.section}`}>
                            <strong>{evidence.document_id} · {evidence.document_version}</strong>
                            <span>{evidence.section} · {evidence.release_id}</span>
                          </div>
                        ))}
                        </div>
                      </details>
                    ) : (
                      <p className="resolution-copy">
                        {latestResolution.handoff_reason
                          ? "No sufficient published customer policy evidence was found. Request human support for help."
                          : "No policy evidence was needed for this response."}
                      </p>
                    )}
                  </div>
                )}

                <div ref={customerStatus} className="m1-state" role="status" tabIndex={-1}>
                  <div>
                    <strong>{conversation.state === "HANDOFF_QUEUED"
                      ? "Human support requested"
                      : conversation.state === "HUMAN_ACTIVE"
                        ? "Human support active"
                        : conversation.state === "RESOLVED"
                          ? "Conversation resolved"
                          : "AI support active"}</strong>
                    <p>{conversation.state === "HANDOFF_QUEUED"
                      ? productionIdentity ? "Your conversation is queued for support." : "Your conversation is queued for the local demo support inbox."
                      : conversation.state === "HUMAN_ACTIVE"
                        ? "A support agent is handling this conversation."
                        : conversation.state === "RESOLVED"
                          ? productionIdentity ? "This conversation is closed." : "This conversation is closed in the local demo."
                        : null}</p>
                  </div>
                  {conversation.state === "AI_ACTIVE" && (
                    <button className="secondary-button compact-button" type="button" onClick={requestHumanSupport} disabled={chatBusy}>
                      {isHandingOff ? "Requesting…" : "Request human support"}
                    </button>
                  )}
                </div>

                {widgetNotice}
                {conversation.state === "AI_ACTIVE" && <form className="message-composer" onSubmit={sendMessage}>
                  <label htmlFor="message">Your message</label>
                  <textarea
                    ref={customerMessage}
                    id="message"
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    placeholder="Type your question…"
                    rows={2}
                    disabled={chatBusy}
                    aria-describedby={notice ? "widget-error" : undefined}
                  />
                  <button className="send-button" type="submit" disabled={chatBusy || !draft.trim()}>
                    {isSending ? "Sending…" : "Send message"}
                  </button>
                </form>}
              </>
            )}
          </section>
        </section>;
  if(widgetOnly)return <main className="standalone-widget">{customerView}</main>;
  return <DesignShell allowed={allowed} showGateway={workspaceSession?.actor.role === "merchant_admin"} production={!!productionIdentity} surface={activeSurface} navigate={navigateSurface} actor={activeSurface==='support'?staffSession?.actor.display_name:activeSurface==='refunds'?approverSession?.actor.display_name:activeSurface==='widget-preview'?session?.actor.display_name:workspaceSession?.actor.display_name} handoffs={staffSession?supportInbox.filter(c=>c.state==='HANDOFF_QUEUED').length:undefined} pending={approverSession?refunds.filter(r=>r.state==='PENDING_REVIEW').length:undefined}>
    {activeSurface === "widget-preview" && <section className="widget-preview-page" aria-labelledby="widget-preview-title">
      <header className="operations-heading">
        <h1 className="heading" id="widget-preview-title">Customer widget preview</h1>
        <a className="btn" href="?surface=widget" target="_blank" rel="noopener">Open standalone widget</a>
      </header>
      <div className="widget-preview-layout">
        {customerView}
        <aside className="widget-preview-guide" aria-labelledby="widget-guide-title">
          <h2 id="widget-guide-title">Try a customer journey</h2>
          <p>This preview uses fictional customer and order data.</p>
          <dl>
            <div><dt>Check a delivery</dt><dd>Look up <code>order_1001</code> to see an example shipment.</dd></div>
            <div><dt>Read the policy sources</dt><dd>Ask whether delivery dates are guaranteed, then open the sources below the answer.</dd></div>
            <div><dt>Request human support</dt><dd>Open a conversation and request support. A staff agent can pick it up from the inbox.</dd></div>
          </dl>
        </aside>
      </div>
    </section>}
    {activeSurface==='support'&&<section className="staff-panel conversation-workspace" aria-labelledby="staff-title">
          <header className="staff-header">
            <div>
              <h1 id="staff-title" className="heading">Conversations</h1>
              <p>Review customer messages and pick up handoffs.</p>
            </div>
          </header>

          {!staffSession ? (
            <div className="staff-login-card">
              <div>
                <h2>Open the support inbox</h2>
                <p className="muted">Use a demo support account to work with fictional customer conversations.</p>
              </div>
              <button className="primary-button" type="button" onClick={startStaffSession} disabled={isStaffStarting}>
                {isStaffStarting ? "Opening staff inbox..." : "Start Demo Support session"}
              </button>
            </div>
          ) : (
            <>
              <div className="staff-toolbar">
                <div className="staff-identity">
                  <span className="avatar">SA</span>
                  <div>
                    <strong>{staffSession.actor.display_name}</strong>
                    <span>{productionIdentity ? roleLabel(staffSession.actor.role, true) : `${staffSession.actor.actor_id} · ${staffSession.actor.role}`}</span>
                  </div>
                </div>
                <button className="secondary-button" type="button" onClick={refreshStaffInbox} disabled={isInboxLoading || isLoggingOut}>
                  {isInboxLoading ? "Refreshing..." : "Refresh inbox"}
                </button>
                <button className="secondary-button" type="button" onClick={() => void endStaffSession()} disabled={isLoggingOut}>
                  {isLoggingOut ? "Ending..." : "End session"}
                </button>
              </div>

              {inboxLoadError && <div className="notice error inbox-load-error" role="alert">
                <strong>Inbox unavailable</strong>
                <span>{inboxLoadError.message} {supportInbox.length > 0 && "Showing the last loaded conversations. "}Use Refresh inbox to try again.</span>
              </div>}

              <SupportKnowledgeGaps sessionId={staffSession.session_id} />

              <div className="staff-workspace card inbox">
                <aside className="inbox-list-panel col-left" aria-label="Support conversation queue" aria-busy={isInboxLoading}>
                  <div className="inbox-list-heading">
                    <div>
                      <h2>Team inbox</h2>
                    </div>
                    {!inboxLoadError && !isInboxLoading && <span className="queue-count" aria-label={`${filteredInbox.length} matching conversations`}>{filteredInbox.length}</span>}
                  </div>
                  <div className="inbox-controls">
                    <div className="search"><Icon name="search"/><input ref={inboxSearchInput} className="input" type="search" aria-label="Search conversations" placeholder="Search the inbox" value={inboxSearch} onChange={e=>setInboxSearch(e.target.value)}/></div>
                    <div className="filters" role="group" aria-label="Conversation status">
                      {inboxFilters.map((filter) => <button key={filter} type="button" className={`filter ${inboxFilter === filter ? "on" : ""}`} aria-pressed={inboxFilter === filter} onClick={() => setInboxFilter(filter)}>{filter}</button>)}
                    </div>
                  </div>
                  {isInboxLoading && supportInbox.length === 0 ? (
                    <div className="staff-empty-state" role="status">
                      <strong>Loading conversations…</strong>
                    </div>
                  ) : supportInbox.length === 0 ? (
                    !inboxLoadError && <div className="staff-empty-state" role="status">
                      <strong>No queued conversations</strong>
                      <span>New handoffs will appear here.</span>
                    </div>
                  ) : filteredInbox.length === 0 ? (
                    <div className="staff-empty-state">
                      <strong role="status">No matching conversations</strong>
                      <button className="btn" type="button" onClick={() => { setInboxSearch(""); setInboxFilter("All"); }}>Clear filters</button>
                    </div>
                  ) : (
                    <div className="inbox-items">
                      {filteredInbox.map((item) => {
                        const latestMessage = item.messages[item.messages.length - 1];
                        return (
                          <button
                            className={`inbox-item ${item.conversation_id === selectedSupportConversationId ? "selected" : ""}`}
                            key={item.conversation_id}
                            type="button"
                            aria-pressed={item.conversation_id === selectedSupportConversationId}
                            onClick={() => {
                              setSelectedSupportConversationId(item.conversation_id);
                              setCaseOrder(null);
                              setStaffDraft("");
                              setSupportRefundRequestKey(null);
                              setSupportRefundNotice(null);
                              requestAnimationFrame(() => {
                                if (backToInboxButton.current?.getClientRects().length) staffConversationHeading.current?.focus();
                              });
                            }}
                          >
                            <span className="case-content"><span className="inbox-item-top">
                              <strong>{item.customer_id??"Unknown customer"}</strong>
                              <small>{item.conversation_id}</small>
                            </span>
                            <span className="inbox-item-meta">{item.order_id ?? "No order attached"}</span>
                            <span className="inbox-item-preview">{latestMessage?.content ?? "No messages yet."}</span><span className={`state-badge ${item.state}`}>{conversationStateLabel(item.state, true)}</span></span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </aside>

                <section className="staff-conversation col-mid message-panel" aria-labelledby="staff-conversation-title">
                  {!selectedSupportConversation ? (
                    <div className="staff-empty-state large">
                      <strong id="staff-conversation-title">Select a conversation</strong>
                      <span>Open a case from the inbox to see its messages.</span>
                    </div>
                  ) : (
                    <>
                      <div className="staff-conversation-header">
                        <div>
                          <h3 ref={staffConversationHeading} tabIndex={-1} id="staff-conversation-title">{selectedSupportConversation.customer_id ?? "Customer"}</h3>
                          <span className="staff-conversation-meta">{selectedSupportConversation.customer_id ?? "Unknown customer"} · {selectedSupportConversation.order_id ?? "No order attached"}</span>
                          {selectedOutsideResults && <p className="operations-note">Open conversation is outside the current filters.</p>}
                          <button ref={backToInboxButton} className="btn back-to-inbox" type="button" onClick={() => inboxSearchInput.current?.focus()}>Back to inbox</button>
                        </div>
                        <div className="staff-actions">
                          <span className={`state-badge ${selectedSupportConversation.state}`}>{conversationStateLabel(selectedSupportConversation.state, true)}</span>
                          {selectedSupportConversation.state === "HUMAN_ACTIVE" && (
                            <button className="secondary-button compact-button" type="button" onClick={resolveSelectedConversation} disabled={isResolving}>
                              {isResolving ? "Resolving..." : "Resolve"}
                            </button>
                          )}
                        </div>
                      </div>

                      {selectedSupportConversation.state === "HANDOFF_QUEUED" && <div className="ownership amber"><div><strong>Human handoff queued</strong><br/>An authorized agent must claim this conversation.</div>                          {selectedSupportConversation.state === "HANDOFF_QUEUED" && (
                            <button className="primary-button compact-button" type="button" onClick={claimSelectedConversation} disabled={isClaiming}>
                              {isClaiming ? "Claiming..." : "Claim conversation"}
                            </button>
                          )}
</div>}
                      <div className="staff-transcript" aria-live="polite">
                        {selectedSupportConversation.messages.length === 0 ? (
                          <div className="staff-empty-state"><strong>No messages yet</strong><span>The conversation has no transcript.</span></div>
                        ) : (
                          selectedSupportConversation.messages.map((message) => (
                            <article className={`message ${message.author_type === "staff" ? "staff-message" : message.author_type === "customer" ? "customer-message" : "other-message"}`} key={message.message_id}>
                              <div className="message-author">
                                <span>{message.author_type === "staff" ? "You (support)" : messageAuthorLabel(message.author_type, Boolean(productionIdentity))}</span>
                                <time dateTime={message.created_at}>{formatTimestamp(message.created_at)}</time>
                              </div>
                              <p>{message.content}</p>
                            </article>
                          ))
                        )}
                      </div>

                      <SupportNotes key={`${staffSession.session_id}:${selectedSupportConversation.conversation_id}`} sessionId={staffSession.session_id} conversationId={selectedSupportConversation.conversation_id} active={selectedSupportConversation.state === "HUMAN_ACTIVE" && selectedSupportConversation.assigned_staff_id === staffSession.actor.actor_id} />

                      {selectedSupportConversation.state === "HUMAN_ACTIVE" ? (
                        <>
                        <form className="message-composer" onSubmit={sendStaffMessage}>
                          <label className="sr-only" htmlFor="staff-message">Staff reply</label>
                          <textarea
                            id="staff-message"
                            value={staffDraft}
                            onChange={(event) => setStaffDraft(event.target.value)}
                            placeholder="Write a support reply..."
                            rows={2}
                            disabled={isStaffSending}
                          />
                          <button className="send-button" type="submit" disabled={isStaffSending || !staffDraft.trim()} aria-label="Send staff reply">
                            {isStaffSending ? "..." : "Send"}
                          </button>
                        </form>
                        {selectedSupportConversation.order_id && (
                          <form className="refund-request-form" onSubmit={submitRefundRequest}>
                            <div className="refund-request-heading">
                              <div>
                                <span className="section-label">Refund review request</span>
                                <strong>{productionIdentity ? "Prepare a review request" : "Prepare a synthetic review"}</strong>
                              </div>
                              <span className="muted">Maximum $50.00</span>
                            </div>
                            <div className="refund-request-fields">
                              <label htmlFor="support-refund-amount">Amount (USD)
                                <input
                                  id="support-refund-amount"
                                  type="number"
                                  min="0.01"
                                  max="50"
                                  step="0.01"
                                  value={supportRefundAmount}
                                    onChange={(event) => {
                                      setSupportRefundAmount(event.target.value);
                                      setSupportRefundRequestKey(null);
                                    }}
                                  disabled={isCreatingRefund}
                                />
                              </label>
                              <label htmlFor="support-refund-reason">Reason
                                <input
                                  id="support-refund-reason"
                                  value={supportRefundReason}
                                    onChange={(event) => {
                                      setSupportRefundReason(event.target.value);
                                      setSupportRefundRequestKey(null);
                                    }}
                                  maxLength={500}
                                  disabled={isCreatingRefund}
                                />
                              </label>
                              <button className="secondary-button" type="submit" disabled={isCreatingRefund}>
                                {isCreatingRefund ? "Creating review…" : "Create review request"}
                              </button>
                            </div>
                            {supportRefundNotice && (
                              <div className="refund-request-success" role="status">{supportRefundNotice}</div>
                            )}
                          </form>
                        )}
                        </>
                      ) : (
                        <div className="staff-state" role="status">
                          <strong>{selectedSupportConversation.state === "RESOLVED" ? "Conversation resolved" : "Claim required"}</strong>
                          <span>{selectedSupportConversation.state === "RESOLVED" ? (productionIdentity ? "This conversation is closed." : "This local demo conversation is closed.") : "Claim the conversation to enable a staff reply. AI replies remain off during human handling."}</span>
                        </div>
                      )}
                    </>
                  )}
                </section>
                <aside className="col-right panel-detail" aria-label="Case evidence"><div className="section-title">Case evidence</div><div className="section-sub">{selectedSupportConversation?.conversation_id??'Select a conversation'}</div>{selectedSupportConversation && <><div className="context-block"><div className="context-title">Customer & order</div>{[['Customer',selectedSupportConversation.customer_id],['Order',selectedSupportConversation.order_id],['Ownership',selectedSupportConversation.state.replaceAll('_',' ')],['Assigned agent',selectedSupportConversation.assigned_staff_id]].map(([k,v])=><div className="kv" key={k}><span className="key">{k}</span><span className="val">{v??'Not provided'}</span></div>)}{selectedSupportConversation.order_id&&<button className="btn sm" disabled={caseOrderLoading} onClick={()=>void lookupCaseOrder()}>{caseOrderLoading?'Checking…':'Check linked order'}</button>}{caseOrder && caseOrder.caseId===selectedSupportConversation.conversation_id&&<>{[['Shipment',caseOrder.order.shipment_status],['Payment',caseOrder.order.payment_status],['Delivery',caseOrder.order.estimated_delivery_date]].map(([k,v])=><div className="kv" key={k}><span className="key">{k}</span><span className="val">{v??'Not provided'}</span></div>)}</>}</div><div className="context-block"><div className="context-title">Applicable policy</div><div className="source">The inbox response does not include policy citations. No source is asserted for this case.</div></div><div className="context-block"><div className="context-title">Conversation timeline</div><div className="timeline">{selectedSupportConversation.messages.slice(-5).map(m=><div className="time-item" key={m.message_id}><b>{m.author_type} message</b>{formatTimestamp(m.created_at)}</div>)}</div></div></>}</aside>
              </div>
            </>
          )}

          {staffNotice && (
            <div className={`notice ${staffNotice.kind} staff-notice`} role="alert">
              <strong>{noticeTitle(staffNotice)}</strong>
              <span>{staffNotice.message}</span>
            </div>
          )}
        </section>}
    {activeSurface==='refunds'&&<section className="staff-panel refund-panel review-experience" aria-labelledby="refund-title">
          <header className="staff-header">
            <div>
              <h1 className="heading" id="refund-title">Refund approvals</h1>
              <p>Review refund requests from customer support.</p>
            </div>
          </header>

          {!approverSession ? (
            <div className="staff-login-card refund-login-card">
              <div>
                <h2>Open the review queue</h2>
                <p className="widget-muted">Use a separate demo approver account to review fictional refund requests.</p>
              </div>
              <button className="primary-button" type="button" onClick={startApproverSession} disabled={isApproverStarting}>
                {isApproverStarting ? "Opening review queue…" : "Start Demo Approver session"}
              </button>
            </div>
          ) : (
            <>
              <div className="staff-toolbar refund-toolbar">
                <div className="staff-identity">
                  <span className="avatar">RA</span>
                  <div>
                    <strong>{approverSession.actor.display_name}</strong>
                    <span>{productionIdentity ? roleLabel(approverSession.actor.role) : `${approverSession.actor.actor_id} · ${approverSession.actor.role}`}</span>
                  </div>
                </div>
                <div className="refund-toolbar-actions">
                  <div className="refund-filter" role="group" aria-label="Refund list filter">
                    <button
                      className={`refund-filter-button ${refundFilter === "pending" ? "selected" : ""}`}
                      type="button"
                      aria-pressed={refundFilter === "pending"}
                      onClick={() => setRefundFilter("pending")}
                    >
                      Pending review
                    </button>
                    <button
                      className={`refund-filter-button ${refundFilter === "all" ? "selected" : ""}`}
                      type="button"
                      aria-pressed={refundFilter === "all"}
                      onClick={() => setRefundFilter("all")}
                    >
                      All decisions
                    </button>
                  </div>
                  <button className="secondary-button" type="button" onClick={refreshRefunds} disabled={isRefundsLoading || activeRefundActionId !== null || isLoggingOut}>
                    {isRefundsLoading ? "Refreshing…" : "Refresh reviews"}
                  </button>
                  <button className="secondary-button" type="button" onClick={() => void endApproverSession()} disabled={isLoggingOut || isRefundsLoading || activeRefundActionId !== null}>
                    {isLoggingOut ? "Ending..." : "End session"}
                  </button>
                </div>
              </div>

              <div className="refund-policy-note" role="note">
                <strong>Review only.</strong>
                <span>Approval requires an external action and does not move money.</span>
              </div>

              {refundLoadError && <div className="notice error" role="alert">
                <strong>Reviews unavailable</strong>
                <span>{refundLoadError.message} Refresh reviews before making a decision.</span>
              </div>}
              {isRefundsLoading && refunds.length === 0 ? (
                <div className="staff-empty-state refund-empty-state" role="status">
                  <strong>Loading refund reviews…</strong>
                    <span>{productionIdentity ? "Checking the approval queue." : "Checking the local approval queue."}</span>
                </div>
              ) : visibleRefunds.length === 0 ? (
                !refundLoadError && <div className="staff-empty-state refund-empty-state" role="status">
                  <strong>{refundFilter === "pending" ? "No pending reviews" : "No refund decisions yet"}</strong>
                  <span>{refundFilter === "pending" ? (productionIdentity ? "New requests will appear here." : "New synthetic requests will appear here.") : (productionIdentity ? "No review records were returned." : "The local API has not returned any review records.")}</span>
                </div>
              ) : (
                <div className="refund-grid"><section className="card refund-queue" aria-labelledby="review-queue-title">
                  <h2 id="review-queue-title">Review queue</h2>
                  {visibleRefunds.map((item) => <button type="button" key={item.refund_id} onClick={() => setSelectedRefundId(item.refund_id)} aria-pressed={selectedRefund?.refund_id === item.refund_id} className={`refund-item ${selectedRefund?.refund_id === item.refund_id ? "selected" : ""}`}>
                    <span className="review-queue-row"><strong>Order {item.order_id}</strong><b>{formatCents(item.amount_cents)}</b></span>
                    <span className="review-reference">{item.refund_id}</span>
                    <span className={`state-badge ${item.state}`}>{refundStateLabel(item.state, true)}</span>
                    <span className="review-reason">{item.reason}</span>
                  </button>)}
                </section><div className="refund-list">
                  {selectedRefund && [selectedRefund].map((refund) => (
                    <article className="refund-card" key={refund.refund_id}>
                      <div className="refund-card-header">
                        <div>
                          <h2>Order {refund.order_id}</h2>
                          <p className="refund-card-meta"><span>{refund.refund_id}</span> · <span>{refund.conversation_id}</span></p>
                        </div>
                        <span className={`state-badge ${refund.state}`}>{refundStateLabel(refund.state, true)}</span>
                      </div>
                      <div className="refund-amount"><div className="widget-muted">Amount requested</div><div className="refund-total">{formatCents(refund.amount_cents)} <span>USD</span></div></div><dl className="refund-card-details refund-sections">
                        <div>
                          <dt>Reason</dt>
                          <dd>{refund.reason}</dd>
                        </div>
                        <div>
                          <dt>Requested by</dt>
                          <dd>{refund.requested_by}</dd>
                        </div>
                        {refund.decided_by && (
                          <div>
                            <dt>Decided by</dt>
                            <dd>{refund.decided_by}</dd>
                          </div>
                        )}
                      </dl>
                      <p className="widget-muted">Captured payments and prior refunds are unavailable in this view.</p>
                      {refund.decision_note && <p className="refund-decision-note">{refund.decision_note}</p>}
                      {refund.state === "PENDING_REVIEW" ? (
                        <div className="refund-actions">
                          <button
                            className="secondary-button refund-reject-button"
                            type="button"
                            onClick={() => decideRefund(refund.refund_id, "reject")}
                            disabled={activeRefundActionId !== null || Boolean(refundLoadError) || isRefundsLoading || isLoggingOut}
                          >
                            {activeRefundActionId === refund.refund_id ? "Saving…" : "Reject"}
                          </button>
                          <button
                            className="primary-button compact-button"
                            type="button"
                            onClick={() => decideRefund(refund.refund_id, "approve")}
                            disabled={activeRefundActionId !== null || Boolean(refundLoadError) || isRefundsLoading || isLoggingOut}
                          >
                            {activeRefundActionId === refund.refund_id ? "Saving…" : "Approve for external action"}
                          </button>
                        </div>
                      ) : (
                        <p ref={refundOutcome} className="refund-closed-state" role="status" tabIndex={-1}>This review is closed; no payment operation was performed.</p>
                      )}
                    </article>
                  ))}
                </div></div>
              )}
            </>
          )}

          {refundNotice && (
            <div className="notice refund-notice" role="alert">
              <strong>{noticeTitle(refundNotice)}</strong>
              <span>{refundNotice.message}</span>
            </div>
          )}
        </section>}
    {(['overview','knowledge','team','settings'] as string[]).includes(activeSurface)&&<><WorkspaceSurface activeSurface={activeSurface as WorkspaceSurfaceName} session={workspaceSession} isStarting={isWorkspaceStarting} onStartSession={startWorkspaceSession} onLogout={()=>void endWorkspaceSession()} isLoggingOut={isLoggingOut} navigate={navigateSurface} openHandoffs={openHandoffs} allowed={allowed} production={Boolean(productionIdentity)}/>{workspaceLoginNotice&&<div className={`notice ${workspaceLoginNotice.kind}`} role="alert"><strong>{noticeTitle(workspaceLoginNotice)}</strong><span>{workspaceLoginNotice.message}</span></div>}</>}
    {!['overview','knowledge','team','settings','widget-preview','support','refunds'].includes(activeSurface)&&<>{workspaceSession&&<div className="workspace-session-toolbar"><span>Signed in as {workspaceSession.actor.display_name}</span><button className="secondary-button compact-button" onClick={()=>void endWorkspaceSession()} disabled={isLoggingOut}>End session</button></div>}<ExtraSurface supportSession={staffSession} supportInbox={supportInbox} supportQueueLoading={isInboxLoading} supportQueueLoaded={supportInboxLoaded} supportQueueError={inboxLoadError?.message ?? ""} startSupport={startStaffSession} supportStarting={isStaffStarting} endSupport={()=>void endStaffSession()} selectCase={(id)=>{if(!staffSession)return;void loadSupportInbox(staffSession.session_id).then(()=>{setSelectedSupportConversationId(id);navigateSurface("support");});}} key={`${activeSurface}-${workspaceSession?.actor.actor_id??'anonymous'}`} surface={activeSurface} navigate={navigateSurface} session={workspaceSession} startSession={startWorkspaceSession} starting={isWorkspaceStarting} notice={workspaceLoginNotice?.message} production={Boolean(productionIdentity)} /></>}
  </DesignShell>;
}
