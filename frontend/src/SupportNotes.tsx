import { FormEvent, useEffect, useState } from "react";
import { ApiError, createInternalNote, getInternalNotes, getKnowledgeGaps, updateKnowledgeGap, type InternalNote, type KnowledgeGap } from "./api";

function message(error: unknown) { return error instanceof ApiError ? error.message : "Unable to load data. Please try again."; }

export function SupportNotes({sessionId, conversationId, active}: {sessionId: string; conversationId: string; active: boolean}) {
  const [notes, setNotes] = useState<InternalNote[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    let current = true;
    setNotes([]); setError(""); setLoading(true);
    getInternalNotes(sessionId, conversationId).then(result => { if (current) setNotes(result.notes); }, err => { if (current) setError(message(err)); }).finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [sessionId, conversationId, generation]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim() || busy) return;
    setBusy(true); setError("");
    try { const note = await createInternalNote(sessionId, conversationId, draft.trim()); setNotes(items => [...items, note]); setDraft(""); }
    catch (err) { setError(message(err)); } finally { setBusy(false); }
  }
  return <section aria-label="Internal notes">
    <h4>Internal notes</h4><p>Visible to support staff only; not sent to the customer.</p>
    {error && <p role="alert">{error} <button type="button" onClick={() => setGeneration(value => value + 1)}>Reload notes</button></p>}
    {notes.map(note => <article key={note.note_id}><strong>{note.author_staff_id}</strong> <time dateTime={note.created_at}>{note.created_at}</time><p>{note.content}</p></article>)}
    {active ? <form onSubmit={submit}><label>Internal note<textarea value={draft} onChange={event => setDraft(event.target.value)} maxLength={2000} /></label><button type="submit" disabled={loading || busy || !draft.trim()}>{busy ? "Saving…" : "Add internal note"}</button></form> : <p>Only the assigned agent can add a note while the conversation is being handled.</p>}
  </section>;
}

export function SupportKnowledgeGaps({sessionId}: {sessionId: string}) {
  const [status, setStatus] = useState<KnowledgeGap["status"]>("OPEN");
  const [gaps, setGaps] = useState<KnowledgeGap[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [generation, setGeneration] = useState(0);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  useEffect(() => {
    let current = true; setGaps([]); setNextCursor(null); setError(""); setBusy(true);
    getKnowledgeGaps(sessionId, status, cursors[cursors.length - 1]).then(result => { if (current) { setGaps(result.gaps); setNextCursor(result.next_cursor); } }, err => { if (current) setError(message(err)); }).finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [sessionId, status, generation, cursors]);
  async function transition(gap: KnowledgeGap, next: "REVIEWING" | "RESOLVED" | "DISMISSED") {
    setBusy(true); setError("");
    try { await updateKnowledgeGap(sessionId, gap, next); setCursors([null]); }
    catch (err) { setError(message(err)); setBusy(false); }
  }
  return <section aria-label="Knowledge gaps"><h3>Knowledge gaps</h3><p>Questions without sufficient published policy evidence.</p>
    <label>Gap status <select value={status} disabled={busy} onChange={event => { setCursors([null]); setStatus(event.target.value as KnowledgeGap["status"]); }}><option value="OPEN">Open</option><option value="REVIEWING">Reviewing</option><option value="RESOLVED">Resolved</option><option value="DISMISSED">Dismissed</option></select></label>{" "}<button type="button" disabled={busy} onClick={() => { setCursors([null]); setGeneration(value => value + 1); }}>Refresh gaps</button>
    <p>Page {cursors.length} · up to 50 gaps per page. {nextCursor ? "More gaps are available." : ""} The queue can change; refresh to see the latest.</p>
    <button type="button" disabled={busy || cursors.length === 1} onClick={() => setCursors(items => items.slice(0, -1))}>Previous gaps</button>{" "}<button type="button" disabled={busy || !nextCursor} onClick={() => { if (nextCursor) setCursors(items => [...items, nextCursor]); }}>Next gaps</button>
    {error && <p role="alert">{error}</p>}{!busy && !error && gaps.length === 0 && <p>No gaps in this status.</p>}
    {gaps.map(gap => <article key={gap.gap_id}><p>{gap.customer_question}</p><small>Conversation: {gap.conversation_id} · {gap.status}</small>{(gap.status === "OPEN" || gap.status === "REVIEWING") && <div>{gap.status === "OPEN" && <button disabled={busy} onClick={() => void transition(gap, "REVIEWING")}>Start review</button>}<button disabled={busy} onClick={() => void transition(gap, "RESOLVED")}>Resolve gap</button><button disabled={busy} onClick={() => void transition(gap, "DISMISSED")}>Dismiss gap</button></div>}</article>)}
  </section>;
}
