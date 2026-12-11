-- E13: an order the supplier never answered, or answered UA (unable to accept)
-- with no accepted order for the same resident and exam inside the service
-- level. An order answered UA and replaced in time is the negative control.
with orders as (select * from {{ ref('stg_orders') }} where control = 'NW'),
answered as (
  select o.accession, o.mrn, o.cpt, o.order_datetime, a.ack_code
  from orders o left join {{ ref('stg_order_acks') }} a on a.placer_order_number = o.placer_order_number
)
select x.accession as record_key, 'E13' as rule
from answered x
where x.ack_code is null
   or (
     x.ack_code <> 'OK'
     and not exists (
       select 1 from answered y
       where y.mrn = x.mrn and y.cpt = x.cpt and y.accession <> x.accession and y.ack_code = 'OK'
         and y.order_datetime >= x.order_datetime
         and y.order_datetime <= x.order_datetime + interval '{{ var("order_service_level_hours") }}' hour
     )
   )
