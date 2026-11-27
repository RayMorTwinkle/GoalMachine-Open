-- Cover the scheduler's pending-horizon probe and its all-status date-range lookup.
CREATE INDEX ix_occ_task_planned_status ON occurrence(task_id, planned_at, status);
