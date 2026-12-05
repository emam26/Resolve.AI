import { useState } from 'react';
import { getWorkspaceActivity, type WorkspaceActivityEvent } from './api';

export default function ActivityHistory({ sessionId }: { sessionId: string }) {
  const [events, setEvents] = useState<WorkspaceActivityEvent[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function refresh() {
    setLoading(true);
    setError('');
    setEvents(null);
    try {
      setEvents((await getWorkspaceActivity(sessionId)).events);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Activity history unavailable.');
    } finally {
      setLoading(false);
    }
  }

  return <div aria-busy={loading}>
    <button className="btn" type="button" onClick={() => void refresh()} disabled={loading}>{loading ? 'Loading…' : 'Refresh audit history'}</button>
    {loading && <p className="helper" role="status">Loading activity history…</p>}
    {error && <p className="flag warning" role="alert">{error}</p>}
    {!loading && !error && events === null && <p className="helper">Refresh audit history to load recorded events.</p>}
    {!loading && events?.length === 0 && <p className="helper" role="status">No activity events were returned.</p>}
    {!!events?.length && <div className="tablewrap" style={{ marginTop: 18 }}><table className="table">
      <thead><tr>{['Time', 'Event', 'Actor', 'Subject', 'Conversation', 'Order'].map(heading => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
      <tbody>{events.map(event => <tr key={`${event.subject_type}:${event.event_id}`}>
        <td>{event.created_at}</td><td>{event.action}</td><td>{event.actor_id} ({event.actor_role})</td>
        <td>{event.subject_type}: {event.subject_id}</td><td>{event.conversation_id ?? '—'}</td><td>{event.order_id ?? '—'}</td>
      </tr>)}</tbody>
    </table></div>}
  </div>;
}
