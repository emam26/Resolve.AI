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
  return <a className="pub-brand" href={publicPath()} aria-label="ResolveAI home"><span className="pub-brand-mark" aria-hidden="true"><img src={publicPath("branding/resolveai-mark.png")} alt="" /></span><span className="pub-brand-wordmark">Resolve<span>AI</span></span></a>;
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
const questions = [
  ["What is ResolveAI?", "A customer-operations workspace that connects customer conversations, permitted order context, published knowledge, and human support."],
  ["Can I explore ResolveAI before signing in?", "Learn about the product and its approach here. Workspace access requires an authorized account, or an explicitly labeled local synthetic demo."],
  ["How does ResolveAI handle uncertain answers?", "It recommends human review when there is insufficient evidence. Staff can take over and AI replies are paused."],
  ["Does approval issue a refund?", "No. Refund approval records that a separate external action is required; it does not execute payment."],
  ["How can my team get started?", "Contact us to discuss your support needs. Workspace access is provisioned by an administrator; there is no self-service registration."],
] as const;

// Conceptual marketing illustration only: no workspace UI, operational data, or metrics.
function ResolutionIllustration() {
  const stages = [
    { title: "A customer asks", detail: "Every question starts a conversation.", icon: <path d="M4 6h16v11H9l-5 4V6zm4 4h8m-8 3h5" /> },
    { title: "ResolveAI connects", detail: "Relevant knowledge meets context.", icon: <path d="m12 2 2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2z" /> },
    { title: "People resolve", detail: "Your team stays in control.", icon: <path d="M12 3 3.5 6.5v5.2c0 4.8 3.6 8.2 8.5 10.3 4.9-2.1 8.5-5.5 8.5-10.3V6.5L12 3zm-4 9 3 3 5-6" /> },
  ];
  return <figure className="pub-resolution" id="product" aria-label="ResolveAI product concept">
    <div className="pub-resolution-flow">
      {stages.map((stage, i) => <div className={"pub-resolution-stage" + (i === 1 ? " pub-resolution-center" : "")} key={stage.title}>
        <span className="pub-resolution-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{stage.icon}</svg></span>
        <h2>{stage.title}</h2><p>{stage.detail}</p>
      </div>)}
    </div>
    <figcaption>Connected context. Grounded assistance. Human control.</figcaption>
  </figure>;
}

export function LandingPage() {
  const [menu, setMenu] = useState(false);
  const [step, setStep] = useState(0);
  return <div className="public-page">
    <a className="pub-skip" href="#landing-main">Skip to content</a>
    <header className="pub-header"><div className="pub-header-inner">
      <Brand />
      <button className="pub-menu" type="button" aria-expanded={menu} aria-controls="public-nav" onClick={() => setMenu(!menu)}>{menu ? "Close menu" : "Menu"}</button>
      <nav id="public-nav" aria-label="Public navigation" className={menu ? "pub-nav pub-nav-open" : "pub-nav"}>
        <div className="pub-nav-links">{[["Features", "#features"], ["How it works", "#workflow"], ["Product", "#product"], ["FAQ", "#faq"]].map(([label, href]) => <a key={href} href={href} onClick={() => setMenu(false)}>{label}</a>)}</div>
        <div className="pub-nav-actions"><a className="pub-link" href={publicPath("login")}>Log in</a><a className="pub-button pub-primary" href={publicPath("contact")}>Let’s talk <Arrow /></a></div>
      </nav>
    </div></header>
    <main id="landing-main">
      <section className="pub-hero">
        <div className="pub-hero-copy"><span className="pub-kicker">✧ &nbsp; AI-powered customer operations</span>
          <h1>Support that understands.<br /><em>AI that</em> <span>remembers.</span></h1>
          <p>Connect conversations, customer context and company knowledge. Give your team grounded answers and the confidence to resolve issues together.</p>
          <div className="pub-actions"><a className="pub-button pub-primary" href={publicPath("contact")}>Let’s talk <Arrow /></a><a className="pub-button pub-text" href="#workflow">See how it works <span aria-hidden="true">▷</span></a></div>
        </div>
        <ResolutionIllustration />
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
      <section className="pub-section pub-faq" id="faq"><div className="pub-section-head"><span className="pub-eyebrow">COMMON QUESTIONS</span><h2>Good to know.</h2></div>{questions.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}</section>
      <section className="pub-final"><div><h2>Let’s transform your<br /> <em>customer support.</em></h2><p>Tell us about your business and discover how ResolveAI could support your team.</p><div className="pub-actions"><a className="pub-button pub-primary" href={publicPath("contact")}>Let’s talk <Arrow /></a><a className="pub-button pub-text" href={publicPath("login")}>Log in</a></div></div><footer><Brand /><small>ResolveAI · Support that remembers</small><a href="#landing-main">Back to top ↑</a></footer></section>
    </main>
  </div>;
}

export function AccessLayout({ title, description, children, eyebrow = "RESOLVEAI WORKSPACE" }: { title: string; description: string; children: ReactNode; eyebrow?: string }) {
  return <main className="public-page pub-access">
    <header className="pub-access-header"><Brand /><a href={publicPath()} className="pub-link">← Back to home</a></header>
    <section className="pub-access-card"><span className="pub-kicker">{eyebrow}</span><h1>{title}</h1><p className="pub-access-description">{description}</p>{children}</section>
    <p className="pub-access-foot">Connected context. Accountable decisions.</p>
  </main>;
}

export function GoogleAccessOption() {
  return <div className="pub-google-area"><div className="pub-divider"><span>or</span></div>
    <button type="button" className="pub-button pub-google" disabled aria-describedby="pub-google-status"><span aria-hidden="true">G</span> Continue with Google</button>
    <p id="pub-google-status" className="pub-hint">Google sign-in is not configured yet.</p>
  </div>;
}

// The address is public build configuration, never a credential or secret.
// Accept one conservative mailbox format; do not allow mailto query injection.
function configuredContactEmail(): string | null {
  const configured = import.meta.env.VITE_PUBLIC_CONTACT_EMAIL;
  if (typeof configured !== "string") return null;
  const email = configured.trim();
  return email.length <= 254 && /^[a-z0-9._+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i.test(email) ? email : null;
}

export function ContactPage() {
  const email = configuredContactEmail();
  const mailto = email ? `mailto:${email}?subject=${encodeURIComponent("ResolveAI service enquiry")}` : null;
  return <AccessLayout eyebrow="LET’S CONNECT" title="Let’s talk about your support." description="Tell us about your business, your support workflow and what you want to improve.">
    <div className="pub-access-note"><strong>Start a conversation with ResolveAI.</strong><p>Discuss your needs, explore the product, and ask about workspace access. Please do not include passwords, customer records or other sensitive information.</p></div>
    {mailto ? <div className="pub-contact-channel">
      <a href={mailto} className="pub-button pub-primary pub-full">Email ResolveAI <Arrow /></a>
      <p className="pub-contact-address">{email}</p>
      <p className="pub-hint">Opens your email application. Nothing is sent automatically.</p>
    </div> : <div className="pub-access-note pub-contact-unavailable" role="status"><strong>Contact details coming soon.</strong><p>Our service enquiry email has not been configured yet. No message or personal data is collected here.</p></div>}
    <p className="pub-auth-switch">Already have an account? <a href={publicPath("login")}>Log in</a></p>
  </AccessLayout>;
}

export function DemoAccessPage() {
  return <AccessLayout title="Welcome back." description="This local version uses synthetic role-based demo sessions.">
    <a className="pub-button pub-primary pub-full" href={demoPath}>Open demo workspace <Arrow /></a>
    <GoogleAccessOption />
    <p className="pub-auth-switch">Interested in ResolveAI? <a href={publicPath("contact")}>Contact us</a></p>
    <p className="pub-hint">Production credential sign-in is available only in the provisioned-account build.</p>
  </AccessLayout>;
}
