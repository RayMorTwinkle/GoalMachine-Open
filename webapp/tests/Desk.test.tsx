// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import Capture from '../src/desk/Capture';
import Desk from '../src/desk/Desk';
import type { Proposal, RequestDesk, Snapshot } from '../src/desk/model';

afterEach(() => { cleanup(); vi.useRealTimers(); });

const draft: Proposal = {
  title: '读完第三章', goal_title: '阅读', priority: 2, due_at: '2026-11-26T10:00:00Z',
  planned_at: null, recurrence: null, clarify: null,
};

test('an older response cannot replace the current preview and a save retry reuses its receipt', async () => {
  vi.useFakeTimers();
  let oldPreview!: (value: Proposal) => void;
  const delayed = new Promise<Proposal>(resolve => { oldPreview = resolve; });
  const request = vi.fn().mockReturnValueOnce(delayed).mockResolvedValueOnce(draft)
    .mockRejectedValueOnce(new Error('请重试')).mockResolvedValueOnce({ replayed: true });
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(<Capture request={request} refresh={refresh}/>);
  const input = screen.getByLabelText('一句话速记');
  const save = screen.getByRole('button', { name: '记下' }) as HTMLButtonElement;
  fireEvent.change(input, { target: { value: '第一章' } });
  await act(async () => vi.advanceTimersByTimeAsync(250));
  fireEvent.change(input, { target: { value: '第三章' } });
  expect(save.disabled).toBe(true);
  await act(async () => vi.advanceTimersByTimeAsync(250));
  await act(async () => oldPreview({ ...draft, title: '过时的预览' }));
  expect(screen.queryByText('过时的预览')).toBeNull();
  expect(screen.getByText('目标 · 阅读')).toBeTruthy();
  expect(screen.getByText('截止 · 11-26 18:00')).toBeTruthy();
  expect(screen.getByText('优先级 · 优先')).toBeTruthy();
  await act(async () => fireEvent.click(save));
  expect(screen.getByRole('status').textContent).toContain('请重试');
  await act(async () => fireEvent.click(save));
  expect(request.mock.calls[2]).toEqual(['/capture', { request_id: expect.any(String), proposal: draft }]);
  expect(request.mock.calls[3]).toEqual(request.mock.calls[2]);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(screen.getByText('已记下「读完第三章」')).toBeTruthy();
});

test('a clarification is shown and cannot be submitted', async () => {
  vi.useFakeTimers();
  const request = vi.fn().mockResolvedValue({ ...draft, clarify: '请确认截止时间' });
  render(<Capture request={request} refresh={vi.fn()}/>);
  fireEvent.change(screen.getByLabelText('一句话速记'), { target: { value: '下周交稿' } });
  await act(async () => vi.advanceTimersByTimeAsync(250));
  expect(screen.getByText('请确认截止时间')).toBeTruthy();
  expect((screen.getByRole('button', { name: '记下' }) as HTMLButtonElement).disabled).toBe(true);
});

test('goal tree, priority board, local calendar and collision card use the same snapshot', async () => {
  const at = '2026-11-26T16:00:00Z';
  const reminder = { id: 1, title: '练习', fire_at: at, kind: 'at_time' };
  const state: Snapshot = {
    demo: true, day: '2026-11-26', goals: [{ id: 1, title: '学习' }],
    tasks: [{ id: 3, goal_id: 1, occurrence_id: 5, priority: 2, title: '练习', at, recurring: 0 }],
    timeline: [{ id: 5, at, title: '明日的练习', status: 'pending' }], inbox: [],
    collision: { at, before: [reminder, { ...reminder, id: 2, kind: 'at_due' }],
      items: [{ ...reminder, id: 2 }], folded: 1 },
  };
  const request = vi.fn().mockResolvedValue(state);
  render(<Desk request={request as RequestDesk}/>);
  await screen.findByText('学习');
  expect(screen.queryByText('明日的练习')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '本周' }));
  expect(screen.getByText('明日的练习')).toBeTruthy();
  expect(screen.getByLabelText('2 条提醒合并为 1 条通知')).toBeTruthy();
  fireEvent.click(screen.getByText('查看各档提醒'));
  expect(screen.getByText('同一实例折叠了 1 个较早档位')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: '优先级看板' }));
  const bucket = screen.getByRole('heading', { name: '优先' }).parentElement!;
  await act(async () => fireEvent.click(within(bucket).getByRole('button', { name: '完成 练习' })));
  expect(request.mock.calls.slice(-2)).toEqual([['/complete/5', {}], ['']]);
});
