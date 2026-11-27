CREATE TABLE capture_receipt (
  source TEXT NOT NULL,
  request_id TEXT NOT NULL,
  digest TEXT NOT NULL,
  task_id INTEGER NOT NULL REFERENCES task(id),
  PRIMARY KEY(source, request_id)
);
