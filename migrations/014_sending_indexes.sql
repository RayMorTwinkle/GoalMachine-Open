-- spec5 可靠性：提醒两阶段投递的认领标记 + 热路径索引
-- sending_at：提醒被认领（status='sending'）的时刻；崩溃留下陈旧 sending 行，
--   下个 tick 按超时回收重试（at-least-once）。
ALTER TABLE reminder ADD COLUMN sending_at TEXT;

-- 热路径索引：_reexpand/occurrence join、每轮的 active_items、event_log 回放、待确认查询
CREATE INDEX ix_reminder_occ ON reminder(occurrence_id);
CREATE INDEX ix_ctx_conv ON context_item(conversation_id, status, seq);
CREATE INDEX ix_event_log_conv ON event_log(conversation_id, seq);
CREATE INDEX ix_pending_op_status ON pending_operation(status, expires_at);
