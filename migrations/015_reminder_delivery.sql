BEGIN;
-- Fence obsolete workers after cancellation/reclaim, and keep one inbox entry across retries.
ALTER TABLE reminder ADD COLUMN claim_token TEXT;
ALTER TABLE reminder ADD COLUMN web_message_id INTEGER REFERENCES message(id);
COMMIT;
