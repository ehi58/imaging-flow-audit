-- A changed order on file: an order message with ORC-1 = XO for the same placer order number.
select
  placer_order_number, accession, control, cpt,
  try_cast(change_datetime as timestamp) as change_datetime
from {{ source('warehouse', 'order_changes') }}
