-- Explicitly authorize sanitized tracked-order performance for regular readers.
-- No account or trading configuration is modified. Refuse ambiguous ownership.
BEGIN;
SET LOCAL lock_timeout='2s';
SET LOCAL statement_timeout='10s';
DO $$
BEGIN
    IF (SELECT count(*) FROM rankfolio.broker_connection) <> 1 THEN
        RAISE EXCEPTION 'Exactly one existing broker connection required';
    END IF;
    IF EXISTS (SELECT 1 FROM rankfolio_members.share_config c
        WHERE c.owner_id NOT IN (SELECT owner_id FROM rankfolio.broker_connection)) THEN
        RAISE EXCEPTION 'Existing share owner differs; explicit review required';
    END IF;
END $$;
INSERT INTO rankfolio_members.share_config(slot, owner_id, enabled)
SELECT 1, owner_id, true FROM rankfolio.broker_connection
ON CONFLICT(slot) DO UPDATE SET enabled=true
WHERE rankfolio_members.share_config.owner_id=excluded.owner_id;
COMMIT;
