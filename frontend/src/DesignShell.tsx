import { useEffect, useRef, useState, type ReactNode } from "react";
import { icons } from "./icons";
export const groups = [
  ["Operations", [["overview","Overview","grid"],["support","Conversations","inbox"],["tickets","Support tickets","receipt"],["refunds","Refund approvals","shield"],["orders","Orders","bag"]]],
  ["AI & Knowledge", [["knowledge","Knowledge base","book"],["playground","Retrieval playground","flask"],["evaluations","AI evaluations","check"],["ai-gateway","AI Gateway","activity"]]],
  ["Setup & Governance", [["onboarding","Merchant onboarding","store"],["integrations","Store integration","plug"],["widget-preview","Customer widget","chat"],["team","Team & access","users"],["audit","Audit history","history"],["settings","Workspace settings","settings"]]],
] as const;
export type Surface = typeof groups[number][1][number][0];
export const isSurface = (value: string | null): value is Surface => groups.some(([,items])=>items.some(([id])=>id===value));
export function Icon({name,size=17}:{name:string;size?:number}) {return <span className="ico"><svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{__html:icons[name] || icons.grid}} /></span>}
export function PageHeading({title,subtitle,actions}:{title:string;subtitle:string;actions?:ReactNode}) {return <div className="head-row"><div><div className="eyebrow">RESOLVEAI / MERCHANT OPERATIONS</div><h1 className="heading">{title}</h1><p className="subtitle" style={{margin:0}}>{subtitle}</p></div><div className="actions">{actions}</div></div>}
export function roleLabel(role:string, production=false):string {
  if (!production) return role;
  return ({
    customer: "Customer",
    support_agent: "Support agent",
    refund_approver: "Refund approver",
    merchant_admin: "Merchant admin",
  } as Record<string,string>)[role] ?? role.replaceAll("_", " ");
}
export function conversationStateLabel(state:string, production=false):string {
  if (!production) return state;
  return ({
    AI_ACTIVE: "AI support active",
    HANDOFF_QUEUED: "Waiting for support",
    HUMAN_ACTIVE: "Support handling",
    RESOLVED: "Resolved",
  } as Record<string,string>)[state] ?? state.replaceAll("_", " ");
}
export function refundStateLabel(state:string, production=false):string {
  if (!production) return state;
  return ({
    PENDING_REVIEW: "Pending review",
    APPROVED_EXTERNAL_ACTION_REQUIRED: "Approved — action required",
    REJECTED: "Declined",
  } as Record<string,string>)[state] ?? state.replaceAll("_", " ");
}
export function policyStatusLabel(status:string, production=false):string {
  if (!production) return status;
  return ({
    draft: "Draft",
    indexing: "Preparing",
    testable: "Ready to test",
    published: "Published",
    failed: "Needs attention",
  } as Record<string,string>)[status] ?? status.replaceAll("_", " ");
}
export function messageAuthorLabel(authorType:string, production=false):string {
  if (!production) return authorType;
  return ({customer: "You", assistant: "ResolveAI", staff: "Support"} as Record<string,string>)[authorType] ?? authorType;
}
export function DesignShell({surface,navigate,children,actor,handoffs,pending,allowed,production,showGateway=false}:{surface:Surface;navigate:(s:Surface)=>void;children:ReactNode;actor?:string;handoffs?:number;pending?:number;allowed?:Surface[];production?:boolean;showGateway?:boolean}) {
  const [mobile, setMobile] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const main = useRef<HTMLElement>(null);
  const title = groups.flatMap(([, items]) => [...items]).find(([id]) => id === surface)?.[1] ?? "Overview";

  useEffect(() => {
    if (!mobile) return;
    closeButton.current?.focus();
    const screen = window.matchMedia("(max-width: 700px)");
    const onResize = () => { if (!screen.matches) setMobile(false); };
    screen.addEventListener("change", onResize);
    return () => screen.removeEventListener("change", onResize);
  }, [mobile]);

  function closeMobileMenu(focusDestination = false) {
    setMobile(false);
    requestAnimationFrame(() => {
      const heading = focusDestination ? main.current?.querySelector<HTMLElement>(".content h1, .content h2") : null;
      if (heading) {
        heading.tabIndex = -1;
        heading.focus();
      } else {
        menuButton.current?.focus();
      }
    });
  }

  return (
    <div className={`app-shell ${production ? "production" : "demo"}`}>
      {mobile && <button className="overlay-mobile show" aria-label="Dismiss navigation" tabIndex={-1} onClick={() => closeMobileMenu()} />}
      <aside id="workspace-navigation" className={`sidebar ${mobile ? "open" : ""}`} onKeyDown={(event) => {
        if (mobile && event.key === "Escape") {
          event.preventDefault();
          closeMobileMenu();
        }
      }}>
        <button ref={closeButton} className="btn mobile-nav-close" type="button" onClick={() => closeMobileMenu()}>Close navigation</button>
        <div className="brand"><span className="brand-mark-frame shell-brand-frame" aria-hidden="true"><img className="shell-brand brand-mark-image" src={`${import.meta.env.BASE_URL}branding/resolveai-mark.png`} alt=""/></span><div className="brand-copy"><strong>ResolveAI</strong><span className="brandsub">Customer operations</span></div></div>
        <div className="workspace-pill" aria-label="Current workspace">
          <div className="ws-icon" aria-hidden="true"><Icon name="store" size={17} /></div>
          <div className="ws-meta"><b>ShopEase Workspace</b><span>{production ? "Merchant workspace" : "Fictional merchant"}</span></div>
        </div>
        <nav aria-label="Application surfaces">
          {groups.map(([group, items]) => {
            const visible = items.filter(([id]) => (!allowed || allowed.includes(id)) && (id !== "ai-gateway" || showGateway));
            return visible.length > 0 && <div key={group}>
              <div className="navlabel">{group}</div>
              {visible.map(([id, label, icon]) => {
                const count = id === "support" ? handoffs : id === "refunds" ? pending : undefined;
                return <button key={id} className={`navbtn ${surface === id ? "current" : ""}`} aria-current={surface === id ? "page" : undefined} aria-label={label} title={label} type="button" onClick={() => {
                  navigate(id);
                  if (mobile) closeMobileMenu(true);
                }}>
                  <Icon name={icon} size={18} /><span className="navtext">{label}</span>
                  {count !== undefined && count > 0 && <span className="count" aria-hidden="true">{count}</span>}
                </button>;
              })}
            </div>;
          })}
        </nav>
        <div className="sidebar-bottom"><div className="mini">Refund approvals are recorded for external action.</div></div>
      </aside>
      <main ref={main} className="main" inert={mobile}>
        <div className="topbar">
          <div className="crumb">
            <button ref={menuButton} className="btn sm square mobile-menu-btn" type="button" aria-label="Open navigation" aria-expanded={mobile} aria-controls="workspace-navigation" onClick={() => setMobile(true)}><Icon name="menu" /></button>
            <span className="project-label">ResolveAI</span>
            <Icon name="chevron" size={12} />
            <b>{title}</b>
          </div>
          <div className="top-right">
            <span className="demo-chip">{production ? "SIGNED IN" : "LOCAL SYNTHETIC DEMO"}</span>
            <span className="session-role">{actor ?? "Not signed in"}</span>
            {(!allowed || allowed.includes("widget-preview")) && <button className="btn sm square" type="button" title="Preview customer widget" aria-label="Preview customer widget" onClick={() => navigate("widget-preview")}><Icon name="chat" /></button>}
            <div className="avatar" aria-label={actor ?? "No session"}>{actor?.slice(0, 2).toUpperCase() ?? "RA"}</div>
          </div>
        </div>
        <div className="content">{children}</div>
      </main>
    </div>
  );
}
