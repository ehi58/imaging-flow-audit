-- E09: no final report, a report before the exam, or a report past the SLA.
-- An order the supplier declined (ORC-1 UA on the order response) was never an
-- exam, so it owes no report; E13 is the rule for it.
select e.accession as record_key, 'E09' as rule
from {{ ref('int_exam_spine') }} e
where (e.report_datetime is null
   or e.report_datetime < e.exam_datetime
   or e.report_datetime > e.exam_datetime + interval '{{ var("sla_hours") }}' hour)
  and not exists (
    select 1 from {{ ref('stg_order_acks') }} a
    where a.placer_order_number = e.placer_order_number and a.ack_code = 'UA'
  )
