import { createRoot } from 'react-dom/client';
import Desk from './Desk';
import type { RequestDesk } from './model';

const request: RequestDesk = async (path, body) => {
  const res = await fetch('/v1/desk' + path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    const error = await res.json();
    throw new Error(typeof error.detail === 'string' ? error.detail : '输入格式有误，请检查后重试');
  }
  return res.json();
};

createRoot(document.getElementById('root')!).render(<Desk request={request} />);
