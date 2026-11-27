export type Task = {
  id: number; title: string; goal_id: number | null; priority: number;
  occurrence_id: number | null; at: string | null; recurring: number;
};
export type Reminder = { id: number; title: string; fire_at: string; kind: string };
export type Snapshot = {
  demo: boolean; day: string; goals: { id: number; title: string }[]; tasks: Task[];
  timeline: { id: number; at: string; title: string; status: string }[];
  collision: { at: string; before: Reminder[]; items: Reminder[]; folded: number } | null;
  inbox: { id: number; content: string; created_at: string }[];
};
export type Proposal = {
  title: string; goal_title: string | null; priority: number; planned_at: string | null;
  due_at: string | null; recurrence: { freq: string; time: string; byday: string[] | null } | null;
  clarify: string | null;
};
export type RequestDesk = <T>(path: string, body?: unknown) => Promise<T>;

export const level = (priority: number) => priority >= 2 ? '优先' : priority > 0 ? '常规' : '稍后';
export const stages: Record<string, string> = {
  planned: '计划预告', minus5: '提前 5 分钟', at_time: '计划到点',
  due_soon: '截止预告', due_imminent: '临近截止', at_due: '截止到点',
};
const zone = 'Asia/Shanghai';
const day = new Intl.DateTimeFormat('sv-SE', { timeZone: zone });
const clock = new Intl.DateTimeFormat('en-GB', { timeZone: zone, hour: '2-digit', minute: '2-digit' });
export const localDay = (iso: string) => day.format(new Date(iso));
export const localTime = (iso: string) => clock.format(new Date(iso));
export const when = (iso: string) => localDay(iso).slice(5) + ' ' + localTime(iso);
