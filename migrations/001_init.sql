-- 001_init.sql — 领域 / 对话 / 记忆 / 上下文 全部基础表
-- 事实来源：docs/data-model.md（改结构请先改文档）
BEGIN;

-- ─────────────────────────── 业务域 ───────────────────────────
CREATE TABLE goal (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  motivation TEXT,
  horizon_days INTEGER,
  starts_at TEXT, ends_at TEXT,
  status TEXT NOT NULL DEFAULT 'active',      -- active/paused/archived/done
  progress INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE task (
  id INTEGER PRIMARY KEY,
  goal_id INTEGER REFERENCES goal(id),
  title TEXT NOT NULL,
  note TEXT,
  planned_at TEXT,
  due_at TEXT,
  recurrence_json TEXT,
  mute_until TEXT,
  priority INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',      -- active/archived/deleted
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_task_status ON task(status);

CREATE TABLE occurrence (
  id INTEGER PRIMARY KEY,
  task_id INTEGER NOT NULL REFERENCES task(id),
  planned_at TEXT,
  due_at TEXT,
  status TEXT NOT NULL DEFAULT 'pending',     -- pending/done/skipped/expired
  snooze_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_occ_task ON occurrence(task_id);
CREATE INDEX ix_occ_status ON occurrence(status);

CREATE TABLE reminder (
  id INTEGER PRIMARY KEY,
  occurrence_id INTEGER NOT NULL REFERENCES occurrence(id),
  fire_at TEXT NOT NULL,
  lead_minutes INTEGER,
  kind TEXT NOT NULL,                          -- planned/due_soon/due_imminent/digest
  channel TEXT,
  status TEXT NOT NULL DEFAULT 'pending',      -- pending/sent/failed/suppressed/merged
  idempotency_key TEXT UNIQUE,
  merged_into INTEGER REFERENCES reminder(id),
  sent_at TEXT, error TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX ix_reminder_fire ON reminder(fire_at, status);

CREATE TABLE event (
  id INTEGER PRIMARY KEY,
  entity_type TEXT NOT NULL,
  entity_id INTEGER NOT NULL,
  action TEXT NOT NULL,
  from_status TEXT, to_status TEXT,
  channel TEXT,
  actor TEXT,
  detail_json TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX ix_event_entity ON event(entity_type, entity_id);

CREATE TABLE pending_operation (
  id INTEGER PRIMARY KEY,
  op TEXT NOT NULL, payload_json TEXT NOT NULL,
  reason TEXT, channel TEXT,
  status TEXT NOT NULL DEFAULT 'pending',      -- pending/confirmed/cancelled/expired
  expires_at TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE channel_budget (
  channel TEXT NOT NULL, day TEXT NOT NULL,
  used INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (channel, day)
);

-- ─────────────────────────── 人格 / 日记 / 记忆 ───────────────────────────
CREATE TABLE persona_version (
  id INTEGER PRIMARY KEY,
  content_md TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE memory_fact (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER,
  kind TEXT NOT NULL,                          -- preference/boundary/relationship/identity/motivation/state
  key TEXT NOT NULL, value TEXT NOT NULL,
  confidence REAL NOT NULL DEFAULT 1.0,
  valid_until TEXT,
  source_msg_ids TEXT, source_diary_ids TEXT,
  superseded_by INTEGER REFERENCES memory_fact(id),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_fact_key ON memory_fact(key);

CREATE TABLE attachment_log (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL,
  attachment_type TEXT NOT NULL,
  ref_key TEXT NOT NULL,
  injected_at TEXT NOT NULL,
  UNIQUE(conversation_id, attachment_type, ref_key)
);

CREATE TABLE diary (
  id INTEGER PRIMARY KEY,
  day TEXT NOT NULL,
  content_md TEXT NOT NULL,
  source TEXT NOT NULL,                        -- auto/user
  status TEXT NOT NULL DEFAULT 'approved',     -- draft/approved
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(day)
);

-- ─────────────────────────── 对话 / LLM ───────────────────────────
CREATE TABLE conversation (
  id INTEGER PRIMARY KEY,
  title TEXT,
  compression_enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE message (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL REFERENCES conversation(id),
  role TEXT NOT NULL,
  channel TEXT NOT NULL,                       -- qq/web/system/feishu
  kind TEXT NOT NULL,                          -- chat/reminder/command/tool_result/diary
  content TEXT,
  external_id TEXT,
  reply_to INTEGER REFERENCES message(id),
  relay_of INTEGER REFERENCES message(id),
  tokens INTEGER,
  llm_call_id INTEGER REFERENCES llm_call(id),
  created_at TEXT NOT NULL
);
CREATE INDEX ix_message_conv ON message(conversation_id, id);

CREATE TABLE llm_call (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER,
  purpose TEXT NOT NULL,                       -- parse/reminder/chat/compress/diary/facts
  model TEXT NOT NULL,
  prompt_hash TEXT, request_json TEXT, response_json TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER,
  cached_tokens INTEGER, cache_creation_tokens INTEGER,
  latency_ms INTEGER,
  created_at TEXT NOT NULL
);

-- ─────────────────────────── 上下文与记忆（六层模型） ───────────────────────────
CREATE TABLE event_log (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  type TEXT NOT NULL,
  channel TEXT,
  payload_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(conversation_id, seq)
);

CREATE TABLE context_item (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  kind TEXT NOT NULL,                          -- system/memory/user/assistant/tool_call/tool_result/reminder/compaction
  pinned INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',       -- active/compacted
  ref_event_id INTEGER REFERENCES event_log(id),
  content TEXT, tokens INTEGER,
  created_at TEXT NOT NULL,
  UNIQUE(conversation_id, seq)
);

CREATE TABLE compaction (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL,
  trigger TEXT NOT NULL,                       -- threshold/manual/overflow
  covered_event_from INTEGER, covered_event_to INTEGER,
  covered_item_from INTEGER, covered_item_to INTEGER,
  summary_item_id INTEGER REFERENCES context_item(id),
  facts_json TEXT, open_threads_json TEXT,
  model TEXT, prompt_hash TEXT, request_json TEXT, response_json TEXT,
  tokens_before INTEGER, tokens_after INTEGER,
  created_at TEXT NOT NULL
);
COMMIT;
