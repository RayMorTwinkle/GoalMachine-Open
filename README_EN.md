# GoalMachine Open

Capture a deadline in one sentence, review the date, and keep a local record of what actually happened. The browser workspace combines a goal board, a merged reminder inbox, a planning conversation, working notes and an automatic activity diary.

[中文指南](README.md) · [Project exhibit](docs/index.html) · [Watch the demo](docs/media/promo.mp4) · [MIT license](LICENSE)

![GoalMachine-Open running locally with a synthetic deadline](docs/media/workspace.png)

## Quickstart

From the repository root, run `uv run --frozen --no-dev python -m app.desk` for the new goal console. It uses uv, Python 3.11+, Node.js 24 and npm. The first launch installs dependencies and builds the UI. Open <http://127.0.0.1:8766>. Demo data lives in `data/desk/` and requires no API key.

Download the source, enter the repository directory, and run one command with Python 3.9 or later. The runtime uses Python's standard library and the included web UI.

```bash
python3 -m goalmachine
```

Pick and confirm a local passphrase of at least ten characters in your terminal. Open <http://127.0.0.1:8765>, sign in, and enter **Send the outline tomorrow at 16:00**. Select **Preview goal**, review the editable title and local deadline, then **Save goal**. To see a reminder immediately, choose the current minute as the deadline. The server checks every five seconds and the desk refreshes its inbox every ten seconds.

The database lives at `~/.local/share/goalmachine-open/workspace.sqlite3`. Specify `--data-dir PATH` for a separate workspace or `--port PORT` for a different port. The server binds to loopback and retains data across restarts. Keep one process running per workspace. Sessions expire after 12 hours and are invalidated on restart.

## Working with the desk

- **Desk** accepts ISO local dates, today/tomorrow, 今天/明天, and 24-hour times. Date-only drafts suggest 17:00 for review. Unrecognized dates can stay unscheduled. Edit, snooze, pause, resume, skip or complete a goal. Daily and weekly goals advance when completed or skipped.
- **Inbox** combines newly eligible reminders scheduled for the same minute in one sweep. Stages are ten minutes before a deadline, at the deadline, and fifteen minutes overdue. Following downtime, a goal emits only its latest eligible stage.
- **Agent** sends an explicitly requested chat to the configured model. Inspect its six layers first. Their contents share an 8,000 UTF-8 byte ceiling; message envelopes, the active question and the reply are additional. This is a byte bound, not a tokenizer benchmark.
- **Memory** holds an editable whiteboard and a diary generated from local events, grouped by day. The diary displays the most recent 200 events.
- **Settings** pauses reminders and displays model call inputs, outputs, timings, results and any token counts returned by the provider.

```mermaid
flowchart LR
  Browser -->|local session| API[Python HTTP service]
  API --> Draft[Preview and confirm]
  Draft --> SQLite[(SQLite)]
  SQLite --> Context[Six bounded context layers]
  Context -->|explicit chat| Model[Optional compatible model]
  Model --> API
  Worker[Scheduler] --> SQLite
  SQLite --> Inbox[Durable inbox]
  Inbox --> Adapter[Optional delivery adapter]
```

## Bring a model

Set both model variables in the terminal before starting the app. For a service requiring authentication, supply its API key through `GOALMACHINE_API_KEY` in your environment. Remote endpoints require HTTPS. HTTP is supported for local models.

```bash
GOALMACHINE_BASE_URL=http://127.0.0.1:1234/v1 \
GOALMACHINE_MODEL=your-local-model \
python3 -m goalmachine
```

The runtime posts to `BASE_URL/chat/completions`. Model capture sends the sentence and local clock. Chat sends the displayed context and question. Each call records the messages and answer locally, so protect and back up the workspace directory accordingly. Authentication headers are excluded from logs. The model can suggest a draft. Only an explicit save commits it.

## Add a notification adapter

Create `my_notifications.py` alongside the package in your checkout. The example prints the same reminder that already exists in your local inbox.

```python
class ConsoleAdapter:
    def deliver(self, delivery_id, text):
        print(f"[{delivery_id}] {text}", flush=True)
```

```bash
python3 -m goalmachine --adapter my_notifications:ConsoleAdapter
```

Adapters are trusted local Python code. An exception schedules a retry with backoff. For external delivery, use the stable `delivery_id` as an idempotency key. A process can stop after the recipient receives a message and before local acknowledgment. Closing your browser leaves the worker running; machine sleep and process exit suspend it.

## Reproduce the checks

[Private-core report and raw JSON](docs/evals/refactor-1126-report.md)

```bash
uv run --frozen pytest
npm --prefix webapp ci && npm --prefix webapp test
```

The suite initializes temporary workspaces and an in-process HTTP model fixture. It exercises login, preview/confirm, goal lifecycle, unavailable or ambiguous dates, oversized Unicode context, scheduling collisions, adapter retry, model calls and invalid model drafts. It uses synthetic content throughout.

The following paired measurements come from the related **private scheduling core**. They use identical offline SQLite fixtures on the protected baseline and refactor branch. The public implementation is a separate runtime. The table gives no estimate of provider latency or production engagement.

| Private-core deterministic check | backup1126 | refactor/1126 |
| --- | ---: | ---: |
| SELECTs to revisit 128 already-covered templates | 129 | 1 |
| Rows fetched for four visible items with 512 future fixtures | 517 | 4 |
| Date-window expectations met | 3 / 7 | 7 / 7 |
| Collision scenarios matched | 4 / 4 | 4 / 4 |

## Scope and roadmap

The public workspace targets one person on one computer. Its browser UI and database run independently of the production service. Private messaging connectors, personal prompts and deployment configuration belong to the separately maintained server. Potential follow-up work includes a broader public date-expression corpus and measuring diary retrieval on long synthetic histories.

The original code in this repository is released under the [MIT license](LICENSE).
