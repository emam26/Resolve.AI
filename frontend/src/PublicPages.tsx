import { useState } from "react";
import type { ReactNode } from "react";
import { productionMode } from "./api";
import "./public-pages.css";

const root = import.meta.env.BASE_URL;
export const publicPath = (path = "") => root + path;
export function currentPublicRoute() {
  const pathname = window.location.pathname;
  const relative = pathname.startsWith(root) ? pathname.slice(root.length) : pathname;
  return relative.replace(/^\/+|\/+$/g, "");
}
export const demoPath = publicPath("?surface=overview");

function Brand() {
  return <a className="pub-brand" href={publicPath()} aria-label="ResolveAI home"><img src={publicPath("branding/resolveai-mark.png")} alt="" /><span>Resolve<span>AI</span></span></a>;
}
function Arrow() { return <span aria-hidden="true">→</span>; }

const features = [
  { mark: "01", title: "One connected inbox", description: "Follow conversations from the first question to a human resolution. Keep the customer thread, order context and staff notes together." },
  { mark: "02", title: "Answers with evidence", description: "Retrieve relevant published policies and cite the source. When evidence is insufficient, recommend human review." },
  { mark: "03", title: "Context that stays scoped", description: "Connect authorized order information and customer context without crossing account boundaries." },
  { mark: "04", title: "Humans stay in control", description: "Pause AI replies when a person takes over. Route refund decisions to a separate approver; approval never executes a payment." },
];
const steps = [
  { title: "Understand the request", description: "Start with the customer conversation and establish the authorized session." },
  { title: "Connect the evidence", description: "Look up permitted order facts and retrieve relevant, active policy sections." },
  { title: "Respond with context", description: "Give a grounded response with citations, or recommend human review when evidence is insufficient." },
  { title: "Resolve together", description: "Let staff claim the case and make accountable decisions. Refund review and payment remain separate." },
];
const views = ["Overview", "Conversations", "Knowledge base", "AI evaluations"] as const;
type View = typeof views[number];
const questions = [
  ["What is ResolveAI?", "A customer-operations workspace that connects customer conversations, permitted order context, published knowledge, and human support."],
  ["Can I explore the product without connecting a store?", "The public product preview uses illustrative records. The local demo is a synthetic workspace, not a connected merchant."],
  ["How does ResolveAI handle uncertain answers?", "It recommends human review when there is insufficient evidence. Staff can take over and AI replies are paused."],
  ["Does approval issue a refund?", "No. Refund approval records that a separate external action is required; it does not execute payment."],
  ["Can I create my own workspace?", "This version uses administrator-provisioned accounts. Self-service registration and Google sign-in are not available yet."],
] as const;

function PreviewPanel({ view, setView }: { view: View; setView: (view: View) => void }) {
  const rows: Record<View, readonly (readonly [string, string, string])[]> = {
    Overview: [["Sarah A.", "Delayed delivery", "Waiting for support"], ["Daniel K.", "Return question", "AI active"], ["Maya R.", "Order status", "Human active"]],
    Conversations: [["Sarah A.", "Shipment investigation", "Human active"], ["Daniel K.", "Policy question", "AI active"], ["Maya R.", "Missing parcel", "Waiting for support"]],
    "Knowledge base": [["Shipping policy", "v1 · Public", "Published"], ["Returns policy", "v1 · Public", "Published"], ["Delivery review", "Draft · Staff", "Draft"]],
    "AI evaluations": [["Supported answers", "21 / 28 · historical synthetic suite", "Gate open"], ["Citation validity", "31 / 38 · historical synthetic suite", "Gate open"], ["Unsupported safety", "10 / 10 · historical synthetic suite", "Synthetic"]],
  };
  const metrics = [["Active conversations", "4", "Example workload"], ["Waiting for support", "2", "Human review"], ["Refund reviews", "1", "Separate approval"], ["Public policy versions", "3", "Published knowledge"]];
  return <div className="pub-preview">
    <aside className="pub-preview-nav" aria-label="Preview surfaces">
      <Brand /><div className="pub-workspace"><span>S</span><div><b>ShopEase</b><small>Synthetic workspace</small></div></div>
      <small className="pub-preview-label">WORKSPACE</small>
      {views.map((name, i) => <button key={name} type="button" aria-pressed={view === name} onClick={() => setView(name)}><span aria-hidden="true">{["▦", "◉", "▤", "⌁"][i]}</span>{name}</button>)}
    </aside>
    <div className="pub-preview-main">
      <div className="pub-preview-bar"><span>Workspace <span aria-hidden="true">/</span> {view}</span><span>ILLUSTRATIVE PREVIEW</span></div>
      <div className="pub-preview-body">
        <div className="pub-preview-label">MERCHANT OPERATIONS</div>
        <h2>{view === "Overview" ? "Welcome back." : view}</h2>
        <p>{view === "Overview" ? "Here’s what needs your attention today." : "Explore this illustrative product surface."}</p>
        {view === "Overview" && <div className="pub-metrics">{metrics.map(([name, number, caption]) => <div key={name}><small>{name}</small><strong>{number}</strong><small>{caption}</small></div>)}</div>}
        <div className="pub-preview-grid">
          <div className="pub-preview-card"><h3>{view === "Overview" ? "Needs attention" : view}</h3>{rows[view].map(([name, context, state]) => <div className="pub-preview-row" key={name}><b>{name}</b><span>{context}</span><span className="pub-state">{state}</span></div>)}</div>
          <div className="pub-preview-card"><h3>Recent activity</h3>{["Conversation claimed", "Refund review created", "Policy source retrieved"].map((title, i) => <div className="pub-activity" key={title}><span aria-hidden="true">{["◉", "◇", "▤"][i]}</span><div><b>{title}</b><small>Illustrative event</small></div></div>)}</div>
        </div>
      </div>
    </div>
  </div>;
}

export function LandingPage() {
  const [menu, setMenu] = useState(false);
  const [view, setView] = useState<View>("Overview");
  const [step, setStep] = useState(0);
  const primaryHref = productionMode ? "#product" : demoPath;
  const primaryLabel = productionMode ? "Explore the product" : "Explore the demo";
  return <div className="public-page">
    <a className="pub-skip" href="#landing-main">Skip to content</a>
    <header className="pub-header"><div className="pub-header-inner">
      <Brand />
      <button className="pub-menu" type="button" aria-expanded={menu} aria-controls="public-nav" onClick={() => setMenu(!menu)}>{menu ? "Close menu" : "Menu"}</button>
      <nav id="public-nav" aria-label="Public navigation" className={menu ? "pub-nav pub-nav-open" : "pub-nav"}>
        <div className="pub-nav-links">{[["Features", "#features"], ["How it works", "#workflow"], ["Product", "#product"], ["FAQ", "#faq"]].map(([label, href]) => <a key={href} href={href} onClick={() => setMenu(false)}>{label}</a>)}</div>
        <div className="pub-nav-actions"><a className="pub-link" href={publicPath("login")}>Log in</a><a className="pub-button pub-primary" href={publicPath("signup")}>Sign up <Arrow /></a></div>
      </nav>
    </div></header>
    <main id="landing-main">
      <section className="pub-hero">
        <div className="pub-hero-copy"><span className="pub-kicker">✧ &nbsp; AI-powered customer operations</span>
          <h1>Support that understands.<br /><em>AI that</em> <span>remembers.</span></h1>
          <p>Connect conversations, customer context and company knowledge. Give your team grounded answers and the confidence to resolve issues together.</p>
          <div className="pub-actions"><a className="pub-button pub-primary" href={primaryHref}>{primaryLabel} <Arrow /></a><a className="pub-button pub-text" href="#workflow">See how it works <span aria-hidden="true">▷</span></a></div>
          <small>Interactive preview &nbsp;·&nbsp; Synthetic data &nbsp;·&nbsp; No live AI calls</small>
        </div>
        <div className="pub-preview-wrap"><PreviewPanel view={view} setView={setView} /></div>
      </section>
      <section className="pub-section" id="features">
        <div className="pub-section-head"><span className="pub-eyebrow">BUILT FOR SUPPORT TEAMS</span><h2>Everything you need to<br /> <em>resolve with confidence.</em></h2><p>One workspace, grounded assistance, and clear boundaries between automation and human decisions.</p></div>
        <div className="pub-feature-grid">{features.map(f => <article key={f.mark} className="pub-feature"><span className="pub-feature-mark">{f.mark}</span><div><h3>{f.title}</h3><p>{f.description}</p></div></article>)}</div>
      </section>
      <section className="pub-workflow" id="workflow"><div className="pub-section">
        <div className="pub-section-head"><span className="pub-eyebrow">FROM QUESTION TO RESOLUTION</span><h2>Intelligence, with intention.</h2><p>Every step connects evidence to a responsible outcome.</p></div>
        <div className="pub-step-grid">{steps.map((s, i) => <button key={s.title} type="button" aria-pressed={step === i} onClick={() => setStep(i)}><span>0{i + 1}</span>{s.title}</button>)}</div>
        <div className="pub-step-detail" aria-live="polite"><div><small>STEP {step + 1} OF {steps.length}</small><h3>{steps[step].title}</h3><p>{steps[step].description}</p></div><button className="pub-button pub-primary" type="button" onClick={() => setStep((step + 1) % steps.length)}>{step === steps.length - 1 ? "Start again" : "Next step"} <Arrow /></button></div>
      </div></section>
      <section className="pub-section" id="product"><div className="pub-section-head"><span className="pub-eyebrow">THE WORKSPACE</span><h2>Designed around real support work.</h2><p>Switch between illustrative views. No customer data or live AI requests are used.</p></div>
        <div className="pub-view-buttons" aria-label="Product preview">{views.map(name => <button type="button" key={name} aria-pressed={view === name} onClick={() => setView(name)}>{name}</button>)}</div>
        <PreviewPanel view={view} setView={setView} />
      </section>
      <section className="pub-section pub-faq" id="faq"><div className="pub-section-head"><span className="pub-eyebrow">COMMON QUESTIONS</span><h2>Good to know.</h2></div>{questions.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}</section>
      <section className="pub-final"><div><h2>Make support feel<br /> <em>more human.</em></h2><p>Grounded answers. Connected context. Confident decisions.</p><div className="pub-actions"><a className="pub-button pub-primary" href={publicPath("signup")}>Sign up <Arrow /></a><a className="pub-button pub-text" href={publicPath("login")}>Log in</a></div></div><footer><Brand /><small>ResolveAI · Synthetic product preview</small><a href="#landing-main">Back to top ↑</a></footer></section>
    </main>
  </div>;
}

export function AccessLayout({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return <main className="public-page pub-access">
    <header className="pub-access-header"><Brand /><a href={publicPath()} className="pub-link">← Back to home</a></header>
    <section className="pub-access-card"><span className="pub-kicker">RESOLVEAI WORKSPACE</span><h1>{title}</h1><p className="pub-access-description">{description}</p>{children}</section>
    <p className="pub-access-foot">Connected context. Accountable decisions.</p>
  </main>;
}

export function GoogleAccessOption() {
  return <div className="pub-google-area"><div className="pub-divider"><span>or</span></div>
    <button type="button" className="pub-button pub-google" disabled aria-describedby="pub-google-status"><span aria-hidden="true">G</span> Continue with Google</button>
    <p id="pub-google-status" className="pub-hint">Google sign-in is not configured yet.</p>
  </div>;
}

export function SignupPage() {
  return <AccessLayout title="Create your account." description="Get started with ResolveAI.">
    <div className="pub-access-note"><strong>Registration is invitation-only in this version.</strong><p>Ask your workspace administrator to provision an account. Self-service account creation is not available; no form data is collected.</p></div>
    <button type="button" disabled className="pub-button pub-primary pub-full">Create account</button>
    <GoogleAccessOption />
    {!productionMode && <a className="pub-button pub-outline pub-full" href={demoPath}>Explore the synthetic demo <Arrow /></a>}
    <p className="pub-auth-switch">Already have an account? <a href={publicPath("login")}>Log in</a></p>
  </AccessLayout>;
}

export function DemoAccessPage() {
  return <AccessLayout title="Welcome back." description="This local version uses synthetic role-based demo sessions.">
    <a className="pub-button pub-primary pub-full" href={demoPath}>Open demo workspace <Arrow /></a>
    <GoogleAccessOption />
    <p className="pub-auth-switch">New to ResolveAI? <a href={publicPath("signup")}>Sign up</a></p>
    <p className="pub-hint">Production credential sign-in is available only in the provisioned-account build.</p>
  </AccessLayout>;
}
