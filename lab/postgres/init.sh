#!/bin/sh
# Runs once, on an empty data folder. Creates the lab databases and roles.
# Passwords come from the environment (lab/.env). None is written here.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
  -v oie_pw="$OIE_DB_PASSWORD" -v ris_pw="$RIS_RW_PASSWORD" \
  -v mrw_pw="$MONITOR_RW_PASSWORD" -v mro_pw="$MONITOR_RO_PASSWORD" <<'SQL'
CREATE ROLE oie LOGIN PASSWORD :'oie_pw';
CREATE ROLE ris_rw LOGIN PASSWORD :'ris_pw';
CREATE ROLE monitor_rw LOGIN PASSWORD :'mrw_pw';
CREATE ROLE monitor_ro LOGIN PASSWORD :'mro_pw';
CREATE DATABASE oie OWNER oie;
CREATE DATABASE ris;
CREATE DATABASE monitor;
REVOKE ALL ON DATABASE ris, monitor, oie FROM PUBLIC;
GRANT CONNECT ON DATABASE ris TO ris_rw;
GRANT CONNECT ON DATABASE monitor TO monitor_rw, monitor_ro;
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
  ordered_at timestamptz,
  status text NOT NULL DEFAULT 'ordered',
  control_id text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE ON orders TO ris_rw;
SQL
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d monitor <<'SQL'
-- One row per message the monitor accepted. T1: three times, in UTC, with the source's offset.
CREATE TABLE messages (
  id bigserial PRIMARY KEY,
  control_id text NOT NULL UNIQUE,
  kind text NOT NULL,                 -- order, result, ack, other
  message_type text NOT NULL,
  sending_app text,
  sending_facility text,
  event_time_utc timestamptz,         -- when it happened, from the message
  sent_time_utc timestamptz,          -- when the source sent it (MSH-7)
  source_offset text,                 -- the source's UTC offset, like +0000
  offset_assumed boolean NOT NULL,    -- true when the message gave no offset and the configured one was used
  received_lab_utc timestamptz NOT NULL,   -- when we received it, on the lab clock
  received_real_utc timestamptz NOT NULL,  -- when we received it, on the host clock
  ack_code text,                      -- for a forwarded ACK: AA, AE or AR
  ack_of text,                        -- for a forwarded ACK: the control ID it answers
  raw text NOT NULL
);
CREATE INDEX messages_ack_of ON messages (ack_of);
CREATE TABLE duplicates (
  id bigserial PRIMARY KEY,
  control_id text NOT NULL,
  received_real_utc timestamptz NOT NULL
);
CREATE VIEW message_gaps AS
  SELECT control_id, kind,
         extract(epoch FROM sent_time_utc - event_time_utc) AS event_to_sent_s,
         extract(epoch FROM received_lab_utc - sent_time_utc) AS sent_to_received_s
  FROM messages;
GRANT SELECT, INSERT, UPDATE ON messages, duplicates TO monitor_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO monitor_rw;
GRANT SELECT ON messages, duplicates, message_gaps TO monitor_rw, monitor_ro;
SQL
