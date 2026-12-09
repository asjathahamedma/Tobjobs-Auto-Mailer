'use client';
import AppShell from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import { createClient } from '@/lib/supabase';
import { useEffect, useState } from 'react';

type Job = { id: string; title: string; company_id?: string; apply_type?: string; fit_score?: number; is_open?: boolean };

export default function Jobs() {
  const [q, setQ] = useState('');
  const [rows, setRows] = useState<Job[]>([]);
  const [message, setMessage] = useState('');

  async function load() {
    const supabase = createClient();
    const { data, error } = await supabase.from('jobs').select('*').order('discovered_at', {ascending:false}).limit(100);
    if (error) throw error;
    setRows((data || []) as Job[]);
  }

  useEffect(() => { load().catch((error) => setMessage(error.message)); }, []);

  async function discover() {
    setMessage('Discovering jobs...');
    try {
      const result = await apiFetch('/jobs/discover', { method: 'POST', body: '{}' });
      await load();
      setMessage(`${result.discovered} new jobs discovered`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Discovery failed');
    }
  }

  async function tailor(jobId: string) {
    setMessage('Tailoring resume...');
    try {
      await apiFetch(`/jobs/${jobId}/tailor`, { method: 'POST', body: '{}' });
      setMessage('Tailored resume created');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Tailoring failed');
    }
  }

  return <AppShell><div style={{display:'flex',justifyContent:'space-between',alignItems:'center'}}><h1>Jobs Found</h1><button className="btn primary" onClick={discover}>Discover jobs</button></div>
    <div style={{display:'flex',gap:8,margin:'12px 0'}}><input value={q} onChange={e=>setQ(e.target.value)} placeholder="Search title or company" style={{padding:'8px',width:260,border:'1px solid var(--line)',borderRadius:6,background:'var(--surface)',color:'var(--text)'}}/></div>
    {message && <p className="muted" role="status">{message}</p>}
    <section className="surface table-wrap"><table className="data-table"><thead><tr><th>Title</th><th>Company</th><th>Apply</th><th>Fit</th><th>Status</th><th></th></tr></thead>
      <tbody>{rows.filter(r=>r.title.toLowerCase().includes(q.toLowerCase())).map(r=><tr key={r.id}><td><b>{r.title}</b></td><td>{r.company_id || 'Unknown'}</td><td>{r.apply_type || 'manual'}</td><td>{r.fit_score ?? '-'}</td><td>{r.is_open ? 'Open' : 'Closed'}</td><td><button className="btn" onClick={() => tailor(r.id)}>Tailor</button></td></tr>)}</tbody>
    </table></section></AppShell>;
}
