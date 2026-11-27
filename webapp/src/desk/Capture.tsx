import { useEffect, useState } from 'react';
import { ArrowUpRight, Command, CornerDownLeft } from 'lucide-react';
import { level, when, type Proposal, type RequestDesk } from './model';

export default function Capture({ request, refresh }: { request: RequestDesk; refresh: () => Promise<void> }) {
  const [text, setText] = useState('');
  const [preview, setPreview] = useState<{ text: string; draft: Proposal; key: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const draft = preview?.text === text ? preview.draft : null;
  useEffect(() => {
    let active = true;
    if (!text.trim()) return;
    const timer = setTimeout(async () => {
      try {
        const draft = await request<Proposal>('/preview', { text });
        if (active) setPreview({ text, draft, key: crypto.randomUUID() });
      } catch (e) {
        if (active) setMessage(String(e));
      }
    }, 220);
    return () => { active = false; clearTimeout(timer); };
  }, [request, text]);

  const edit = (value: string) => { setText(value); setMessage(''); setPreview(null); };
  async function save() {
    if (!draft || draft.clarify || !preview || saving) return;
    setSaving(true);
    try {
      await request('/capture', { request_id: preview.key, proposal: draft });
      edit('');
      setMessage('已记下「' + draft.title + '」');
      await refresh();
    } catch (e) { setMessage(String(e)); }
    finally { setSaving(false); }
  }
  const at = draft?.due_at || draft?.planned_at;
  return <section className="desk-capture">
    <label htmlFor="quick-note"><Command size={17} />一句话速记</label>
    <form onSubmit={e => { e.preventDefault(); void save(); }}>
      <input id="quick-note" autoComplete="off" maxLength={1000} disabled={saving}
        value={text} onChange={e => edit(e.target.value)}
        placeholder="明天 18:00 截止 提交作品集 #个人成长 高优先级" />
      <button disabled={!draft || !!draft.clarify || saving}>{saving ? '保存中' : '记下'} <CornerDownLeft size={15} /></button>
    </form>
    <div className="desk-preview" aria-live="polite">{draft ? draft.clarify || <>
      <b>{draft.title}</b><span>目标 · {draft.goal_title || '独立事项'}</span>
      <span>{draft.due_at ? '截止' : '计划'} · {at ? when(at) : draft.recurrence ? (draft.recurrence.freq === 'weekly' ? '每周 ' + draft.recurrence.byday?.join('/') : '每天') + ' ' + draft.recurrence.time : '无固定时间'}</span>
      <span>优先级 · {level(draft.priority)}</span><span>提醒 · {draft.due_at ? '截止预告 / 临近 / 到点' : at || draft.recurrence ? '预告 / 提前 5 分钟 / 到点' : '无定时提醒'}</span>
    </> : message || (text.trim() ? '正在解析…' : <button className="desk-example" onClick={() => edit('明天 18:00 截止 提交作品集 #个人成长 高优先级')}>试填示例 <ArrowUpRight size={14} /></button>)}</div>
    {message && draft && <p role="status">{message}</p>}
  </section>;
}
