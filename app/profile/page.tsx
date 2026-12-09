'use client';
import AppShell from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import { useEffect, useState } from 'react';

const fields = [
  ['full_name', 'Full name', 'text'],
  ['email', 'Email', 'email'],
  ['phone', 'Phone', 'tel'],
  ['location', 'Location', 'text'],
  ['work_authorization', 'Work authorization', 'text'],
  ['notice_period', 'Notice period', 'text'],
] as const;

export default function Profile() {
  const [values, setValues] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');

  useEffect(() => {
    apiFetch('/profile').then((profile) => setValues(profile || {})).catch((error) => setMessage(error.message));
  }, []);

  async function save() {
    setMessage('Saving...');
    try {
      await apiFetch('/profile', { method: 'PUT', body: JSON.stringify(values) });
      setMessage('Profile saved');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to save profile');
    }
  }

  return <AppShell><h1>Profile</h1><section className="surface" style={{padding:16,maxWidth:760}}>
    {fields.map(([key, label, type]) => <label style={{display:'block',marginBottom:14}} key={key}>{label}
      <input type={type} value={values[key] || ''} onChange={(event) => setValues((current) => ({...current, [key]: event.target.value}))} style={{display:'block',width:'100%',padding:9,marginTop:6,border:'1px solid var(--line)',borderRadius:6,background:'var(--surface)',color:'var(--text)'}}/>
    </label>)}
    <button className="btn primary" onClick={save}>Save profile</button>
    {message && <p className="muted" role="status">{message}</p>}
  </section></AppShell>;
}
