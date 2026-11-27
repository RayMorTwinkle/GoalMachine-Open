import { useCallback, useEffect, useRef, useState } from 'react';
import { Bell, CalendarDays, Check, CheckCircle2, ChevronRight, Circle, GitMerge, Layers3, ListTree, Radio, Repeat2, Target } from 'lucide-react';
import Capture from './Capture';
import { level, localDay, localTime, stages, when, type RequestDesk, type Snapshot, type Task } from './model';
import './desk.css';

function Collision({ batch }: { batch: Snapshot['collision'] }) {
  return <section className="desk-collision">
    <div className="desk-section-title"><h2><GitMerge />提醒合并</h2><span>计划预演</span></div>
    {batch ? <>
      <p className="desk-slot">{when(batch.at)} <span>同一时刻触发</span></p>
      <div className="desk-diagram" aria-label={batch.before.length + ' 条提醒合并为 1 条通知'}>
        <div><strong>{batch.before.length}</strong><small>原始提醒</small></div>
        <div className="desk-wires" aria-hidden="true">{batch.before.slice(0, 3).map(r => <i key={r.id}/>)}</div>
        <div><strong>1</strong><small>合并通知</small></div>
      </div>
      <div className="desk-summary"><Bell size={18}/><div><b>一条通知，{batch.items.length} 个事项</b>
        <p>{batch.items.map(row => row.title).join('、')}</p></div></div>
      <details><summary>查看各档提醒 <ChevronRight size={14}/></summary>
        {batch.before.map(row => <p key={row.id}>{stages[row.kind] || row.kind} · {row.title}</p>)}
        {batch.folded > 0 && <p>同一实例折叠了 {batch.folded} 个较早档位</p>}
      </details>
    </> : <p className="desk-empty">未来七天没有同一时刻触发的提醒。</p>}
  </section>;
}

function TaskLine({ task, complete, pending }: { task: Task; complete: (id: number) => void; pending: boolean }) {
  return <div className="desk-task">
    <button title={'完成 ' + task.title} aria-label={'完成 ' + task.title} disabled={pending || !task.occurrence_id}
      onClick={() => task.occurrence_id && complete(task.occurrence_id)}>{task.occurrence_id ? <Circle/> : <CheckCircle2/>}</button>
    <div><b>{task.title}</b><small>{task.recurring ? <Repeat2 size={12}/> : null}{task.at ? when(task.at) : task.occurrence_id ? '自由安排' : '已结清'}</small></div>
  </div>;
}

function Plans({ state, complete, busy }: { state: Snapshot; complete: (id: number) => void; busy: boolean }) {
  const [mode, setMode] = useState<'tree' | 'board'>('tree');
  const active = state.tasks.filter(t => t.occurrence_id !== null);
  const buckets = [{ id: 2, label: '优先' }, { id: 1, label: '常规' }, { id: 0, label: '稍后' }];
  const groups = [...state.goals, ...(state.tasks.some(t => !t.goal_id) ? [{ id: null, title: '独立事项' }] : [])];
  return <section className="desk-panel">
    <div className="desk-section-title"><h2><ListTree/>行动计划</h2>
      <div className="desk-switch">{(['tree','board'] as const).map((tab, i) => <button key={tab} aria-pressed={tab === mode} onClick={() => setMode(tab)}>{['目标树','优先级看板'][i]}</button>)}</div>
    </div>
    {mode === 'tree' ? groups.map(g => {
      const tasks = state.tasks.filter(t => t.goal_id === g.id);
      return <details open key={g.id ?? 'loose'} className="desk-branch">
        <summary><ChevronRight/><b>{g.title}</b><small>{tasks.filter(t => !t.occurrence_id).length} / {tasks.length} 已结清</small></summary>
        <div>{tasks.map(t => <TaskLine key={t.id} task={t} complete={complete} pending={busy}/>)}</div>
      </details>;
    }) : <div className="desk-board">{buckets.map(b => <div key={b.id}>
      <h3><i data-level={b.id}/>{b.label}</h3>
      {active.filter(t => level(t.priority) === b.label).map(t => <TaskLine key={t.id} task={t} complete={complete} pending={busy}/>)}
      {!active.some(t => level(t.priority) === b.label) && <small>暂无事项</small>}
    </div>)}</div>}
    {mode === 'tree' && !groups.length && <p className="desk-empty">写下一条速记，开始第一个目标。</p>}
  </section>;
}

function Timeline({ state }: { state: Snapshot }) {
  const [week, setWeek] = useState(false);
  const rows = state.timeline.filter(row => week || localDay(row.at) === state.day);
  return <section className="desk-panel"><div className="desk-section-title"><h2><CalendarDays/>时间轴</h2>
    <div className="desk-switch">{['今日','本周'].map((tab, i) => <button key={tab} aria-pressed={week === !!i} onClick={() => setWeek(!!i)}>{tab}</button>)}</div></div>
    {rows.length ? <ol className="desk-timeline">{rows.map((r,i) => <li key={r.id}>
      {week && (!i || localDay(rows[i-1].at) !== localDay(r.at)) && <h3>{localDay(r.at).slice(5)}</h3>}
      <div><time>{localTime(r.at)}</time><i/><span>{r.title}</span>{r.status === 'done' && <Check size={15}/>}</div>
    </li>)}</ol> : <p className="desk-empty">这个时段还没有安排。</p>}
  </section>;
}

export default function Desk({ request }: { request: RequestDesk }) {
  const [state, setState] = useState<Snapshot | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const refresh = useCallback(async () => {
    const revision = ++seq.current;
    try {
      const data = await request<Snapshot>('');
      if (revision === seq.current) { setState(data); setError(''); }
    } catch (e) { if (revision === seq.current) setError(String(e)); }
  }, [request]);
  const invalidate = useCallback(() => { ++seq.current; }, []);
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => { void refresh(); }, 15000);
    return () => { clearInterval(timer); invalidate(); };
  }, [refresh, invalidate]);
  async function complete(id: number) {
    setBusy(true);
    try { await request('/complete/' + id, {}); await refresh(); }
    catch (e) { setError(String(e)); }
    finally { setBusy(false); }
  }
  return <div className="gm-desk"><div className="desk-wrap">
    <header className="desk-brand"><span><Target/>GoalMachine</span><small><Radio size={14}/> {state?.demo ? '本地演示' : '个人工作台'}</small></header>
    <div className="desk-heading"><div><div className="desk-date">{state?.day.replace(/-/g, ' / ')} · 上海时间</div><h1>目标控制台</h1></div>
    {state && <div className="desk-metrics"><div><b>{state.goals.length}</b><small>进行中目标</small></div><div><b>{state.tasks.filter(t => t.occurrence_id !== null).length}</b><small>待办事项</small></div></div>}</div>
    <Capture request={request} refresh={refresh}/>
    {error && <div className="desk-error" role="alert">{error} <button onClick={() => void refresh()}>重新加载</button></div>}
    {state ? <div className="desk-grid"><div><Plans state={state} complete={complete} busy={busy}/><Timeline state={state}/></div>
      <aside><Collision batch={state.collision}/><section className="desk-panel"><div className="desk-section-title"><h2><Layers3/>提醒收件箱</h2><span>最近 5 条</span></div>
        {state.inbox.length ? state.inbox.map(n => <article className="desk-inbox" key={n.id}><time>{when(n.created_at)}</time><p>{n.content}</p></article>) : <p className="desk-empty">到点后，通知会出现在这里。</p>}</section></aside></div>
      : !error && <p role="status">正在读取计划…</p>}
  </div></div>;
}
