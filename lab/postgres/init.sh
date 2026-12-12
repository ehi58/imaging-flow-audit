#!/bin/sh
# Runs once, on an empty data folder. Creates the lab databases and roles.
# Passwords come from the environment (lab/.env). None is written here.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
  -v oie_pw="$OIE_DB_PASSWORD" -v ris_pw="$RIS_RW_PASSWORD" \
  -v mrw_pw="$MONITOR_RW_PASSWORD" -v mro_pw="$MONITOR_RO_PASSWORD" \
  -v ca_pw="$CLIENT_A_RO_PASSWORD" -v cb_pw="$CLIENT_B_RO_PASSWORD" <<'SQL'
CREATE ROLE oie LOGIN PASSWORD :'oie_pw';
CREATE ROLE ris_rw LOGIN PASSWORD :'ris_pw';
CREATE ROLE monitor_rw LOGIN PASSWORD :'mrw_pw';
CREATE ROLE monitor_ro LOGIN PASSWORD :'mro_pw';
-- One read-only role per client. Each sees its own client's rows only.
CREATE ROLE client_a_ro LOGIN PASSWORD :'ca_pw';
CREATE ROLE client_b_ro LOGIN PASSWORD :'cb_pw';
-- One engine database per engine version, so the version test never mixes their tables.
CREATE DATABASE oie47 OWNER oie;
CREATE DATABASE oie452 OWNER oie;
CREATE DATABASE mirth312 OWNER oie;
CREATE DATABASE ris;
CREATE DATABASE monitor;
REVOKE ALL ON DATABASE ris, monitor, oie47, oie452, mirth312 FROM PUBLIC;
GRANT CONNECT ON DATABASE ris TO ris_rw;
GRANT CONNECT ON DATABASE monitor TO monitor_rw, monitor_ro, client_a_ro, client_b_ro;
SQL
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d ris <<'SQL'
CREATE TABLE orders (
  accession text PRIMARY KEY,
  placer_order_number text,
  filler_order_number text,
  mrn text,
  facility_id text,
  procedure_code text,
  order_control text,
  priority text,                      -- S or R as the order carried it; empty when it carried none
  ordered_at timestamptz,
  status text NOT NULL DEFAULT 'ordered',
  control_id text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE ON orders TO ris_rw;
SQL
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d monitor <<'SQL'
-- Which client a read-only role belongs to.
CREATE TABLE client_readers (
  role_name name PRIMARY KEY,
  client_id text NOT NULL
);
INSERT INTO client_readers VALUES ('client_a_ro', 'CL-A'), ('client_b_ro', 'CL-B');
CREATE FUNCTION reader_client() RETURNS text
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
  AS $$ SELECT client_id FROM client_readers WHERE role_name = session_user $$;

-- One row per message the monitor accepted. T1: three times, in UTC, with the source's offset.
CREATE TABLE messages (
  id bigserial PRIMARY KEY,
  client_id text NOT NULL,            -- from the sender's certificate, never from the message
  control_id text NOT NULL,
  kind text NOT NULL,                 -- order, result, ack, other
  message_type text NOT NULL,
  hl7_version text,                   -- MSH-12
  sending_app text,
  sending_facility text,
  event_time_utc timestamptz,         -- when it happened, from the message
  sent_time_utc timestamptz,          -- when the source sent it (MSH-7)
  source_offset text,                 -- the UTC offset the times were read with, like -0500
  offset_assumed boolean NOT NULL,    -- true when the message gave no offset and the facility's time zone supplied it
  assumed_time_zone text,             -- the time zone name used when the offset was assumed, like America/New_York
  received_lab_utc timestamptz NOT NULL,   -- when we received it, on the lab clock
  received_real_utc timestamptz NOT NULL,  -- when we received it, on the host clock
  stored_real_utc timestamptz NOT NULL DEFAULT clock_timestamp(),  -- when the row was written, on the database's clock
  ack_code text,                      -- for a forwarded ACK: AA, AE or AR
  ack_of text,                        -- for a forwarded ACK: the control ID it answers
  priority text,                      -- for an order: STAT or ROUTINE
  priority_field text,                -- where it was read (TQ1-9, ORC-7.6, OBR-27.6), or 'missing'
  raw text NOT NULL,
  UNIQUE (client_id, control_id)
);
CREATE INDEX messages_ack_of ON messages (client_id, ack_of);
CREATE TABLE duplicates (
  id bigserial PRIMARY KEY,
  client_id text NOT NULL,
  control_id text NOT NULL,
  received_real_utc timestamptz NOT NULL
);
-- Things the monitor noted about a message, like "priority missing".
CREATE TABLE notes (
  id bigserial PRIMARY KEY,
  client_id text NOT NULL,
  control_id text NOT NULL,
  note text NOT NULL,
  noted_real_utc timestamptz NOT NULL
);
-- What the engine's stats channel pushed: one row per connector per push. The times are real times.
CREATE TABLE engine_stats (
  id bigserial PRIMARY KEY,
  client_id text NOT NULL,
  control_id text NOT NULL,           -- the stats message's control ID
  sent_real_utc timestamptz,          -- when the engine wrote it (MSH-7)
  received_real_utc timestamptz NOT NULL,
  channel_id text NOT NULL,
  channel_name text,
  connector_id integer NOT NULL,      -- 0 is the channel's source
  connector_name text,
  state text,
  received bigint, filtered bigint, queued bigint, sent bigint, errored bigint,
  UNIQUE (client_id, control_id, channel_id, connector_id)
);
-- security_invoker: the view obeys the row rules of whoever reads it.
CREATE VIEW message_gaps WITH (security_invoker = true) AS
  SELECT client_id, control_id, kind,
         extract(epoch FROM sent_time_utc - event_time_utc) AS event_to_sent_s,
         extract(epoch FROM received_lab_utc - sent_time_utc) AS sent_to_received_s
  FROM messages;

GRANT SELECT, INSERT ON messages, duplicates, notes, engine_stats TO monitor_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO monitor_rw;
GRANT SELECT ON message_gaps TO monitor_rw;
GRANT SELECT ON messages, duplicates, notes, engine_stats, message_gaps TO monitor_ro, client_a_ro, client_b_ro;
REVOKE ALL ON client_readers FROM PUBLIC;
REVOKE ALL ON FUNCTION reader_client() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reader_client() TO client_a_ro, client_b_ro;

-- Row-level security. Every table that holds client rows has the same three rules:
--   monitor_rw   reads and writes only the client named in the setting monitor.client_id.
--                The listener sets it from the sender's certificate, inside each transaction.
--                With no setting it sees and writes nothing.
--   monitor_ro   reads every client (the lab status page and the read-only test).
--   client_*_ro  reads its own client only.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['messages', 'duplicates', 'notes', 'engine_stats'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY writer ON %I FOR ALL TO monitor_rw
                      USING (client_id = current_setting('monitor.client_id', true))
                      WITH CHECK (client_id = current_setting('monitor.client_id', true))$p$, t);
    EXECUTE format('CREATE POLICY reader_all ON %I FOR SELECT TO monitor_ro USING (true)', t);
    EXECUTE format('CREATE POLICY reader_own ON %I FOR SELECT TO client_a_ro, client_b_ro USING (client_id = reader_client())', t);
  END LOOP;
END $$;
SQL
