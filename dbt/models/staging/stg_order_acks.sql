-- The supplier's answer to an order: ORI^O24 (v2.8) or ORR^O02 (v2.5.1).
-- ack_code is ORC-1 from HL7 table 0119: OK accepted, UA unable to accept.
select
  placer_order_number, filler_order_number, ack_code,
  try_cast(ack_datetime as timestamp) as ack_datetime, msa_code, acknowledged_control_id
from {{ source('warehouse', 'order_acks') }}
