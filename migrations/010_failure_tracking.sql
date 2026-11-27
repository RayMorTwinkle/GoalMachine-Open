-- 010_failure_tracking.sql — 提醒重试计数 + LLM 调用成败留痕
-- 事实来源：docs/spec/spec1.md F8、docs/data-model.md（改结构请先改文档）
BEGIN;

-- 提醒发送失败重试：status='failed' 且 retry_count<3 的会在后续 tick 重发
ALTER TABLE reminder ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0;

-- LLM 调用成败：之前只有成功路径落库，失败也要留痕（熔断统计用）
ALTER TABLE llm_call ADD COLUMN status TEXT NOT NULL DEFAULT 'ok';   -- ok/error
ALTER TABLE llm_call ADD COLUMN error TEXT;
CREATE INDEX ix_llm_call_status ON llm_call(purpose, status, id);

COMMIT;
