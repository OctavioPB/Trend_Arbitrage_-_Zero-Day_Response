import React, { useCallback, useEffect, useState } from 'react';

const CHOICES = [
  { key: 'opportunity', label: 'Opportunity', help: 'Demand, complaints about competitors, people looking to switch' },
  { key: 'threat', label: 'Threat', help: 'Something that could hurt us or our market' },
  { key: 'noise', label: 'Noise', help: 'Nothing to act on' },
];

export default function ReviewPage({ authFetch }) {
  const [queue, setQueue] = useState(null);
  const [labeled, setLabeled] = useState(0);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  const load = useCallback(async () => {
    const res = await authFetch('/review?limit=20');
    if (!res?.ok) { setQueue([]); setMessage('The review queue could not be loaded.'); return; }
    const data = await res.json();
    setQueue(data.items);
    setLabeled(data.labeled_total);
  }, [authFetch]);

  useEffect(() => { load(); }, [load]);

  const item = queue?.[0];

  async function save(category) {
    setSaving(true);
    const res = await authFetch(`/review/${item.event_id}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category }),
    });
    setSaving(false);
    if (!res || (!res.ok && res.status !== 404)) {
      setMessage('Your answer was not saved. Please try again.');
      return;
    }
    if (res.ok) {
      const result = await res.json();
      setLabeled((n) => n + 1);
      setMessage(result.agreed ? 'Saved. The model agreed with you.' : `Saved. The model had said ${result.suggested_category}.`);
    } else {
      setMessage('That signal was already labeled.');
    }
    if (queue.length > 1) setQueue(queue.slice(1));
    else load();
  }

  return (
    <main style={p.page}>
      <h1 style={p.title}>Review <em style={{ color: 'var(--gold)' }}>signals</em></h1>
      <p style={p.text}>
        Your answers measure how accurate the model is. {labeled} labeled so far; results become usable at 100, and 300 is the target.
      </p>
      <p role="status" style={{ ...p.text, minHeight: '20px', color: 'var(--dark)' }}>{message}</p>

      {queue === null && <p style={p.text}>Loading…</p>}
      {queue?.length === 0 && <p style={p.text}>Nothing to review right now.</p>}
      {item && (
        <section style={p.card}>
          <p style={p.meta}>{item.source} · {new Date(item.collected_at).toLocaleString()}</p>
          <blockquote style={p.quote}>{item.raw_text}</blockquote>
          <p style={p.meta}>
            {item.blind
              ? 'The model’s answer is hidden until you decide.'
              : `The model said ${item.suggested_category} and was not confident.`}
          </p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '12px' }}>
            {CHOICES.map(({ key, label, help }) => (
              <button key={key} disabled={saving} onClick={() => save(key)} style={{ ...p.button, opacity: saving ? 0.5 : 1 }}>
                <strong style={{ display: 'block', marginBottom: '4px' }}>{label}</strong>
                <span style={{ fontSize: '12px', color: 'var(--mid)' }}>{help}</span>
              </button>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}

const p = {
  page: { maxWidth: '760px', margin: '0 auto', padding: '40px 24px 64px', minHeight: '70vh' },
  title: { fontFamily: 'var(--fd)', fontWeight: 300, fontSize: '32px', margin: '0 0 8px' },
  text: { fontFamily: 'var(--fb)', fontSize: '14px', color: 'var(--mid)', lineHeight: 1.6, margin: '0 0 12px' },
  card: { backgroundColor: 'var(--white)', borderRadius: '12px', padding: '28px', boxShadow: '0 1px 4px rgba(0,51,102,0.08)' },
  meta: { fontFamily: 'var(--fb)', fontSize: '12px', color: 'var(--mid)', margin: '0 0 14px' },
  quote: { fontFamily: 'var(--fb)', fontSize: '16px', lineHeight: 1.6, margin: '0 0 20px', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' },
  button: {
    display: 'flex', flexDirection: 'column', justifyContent: 'flex-start',
    textAlign: 'left', padding: '14px 16px', borderRadius: '8px', cursor: 'pointer', color: 'var(--dark)',
    border: '1px solid var(--primary-30)', backgroundColor: 'var(--white)', fontFamily: 'var(--fb)', fontSize: '14px',
  },
};
