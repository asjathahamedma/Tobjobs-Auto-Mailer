'use client';
import AppShell from '@/components/AppShell';
import { apiFetch } from '@/lib/api';
import { useRef, useState } from 'react';

export default function Resume() {
  const input = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState('Upload a PDF or DOCX to infer seniority and target titles.');

  async function upload(file: File) {
    setMessage('Uploading...');
    try {
      const form = new FormData();
      form.append('file', file);
      await apiFetch('/resume/upload', { method: 'POST', body: form });
      setMessage('Resume uploaded and set as active');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Upload failed');
    }
  }

  return <AppShell><h1>Resume</h1><section className="surface" style={{padding:16}}>
    <input ref={input} hidden type="file" accept=".pdf,.doc,.docx" onChange={(event) => event.target.files?.[0] && upload(event.target.files[0])}/>
    <button className="btn primary" onClick={() => input.current?.click()}>Upload resume</button>
    <h3>Parsed profile</h3><div className="muted">{message}</div>
    <h3 style={{marginTop:24}}>Tailored versions</h3><div className="muted">No tailored resumes yet.</div>
  </section></AppShell>;
}
