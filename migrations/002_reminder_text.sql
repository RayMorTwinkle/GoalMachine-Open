-- 002: 提醒渲染结果与合并计数
BEGIN;
ALTER TABLE reminder ADD COLUMN rendered_text TEXT;
ALTER TABLE reminder ADD COLUMN merged_count INTEGER NOT NULL DEFAULT 1;
COMMIT;
