-- E15 (a review flag, not an error): the exam code on the claim is not the
-- code on the order (OBR-4), and no changed order (ORC-1 XO) names the billed code.
select e.tc_claim_line_id as record_key, 'E15' as rule
from {{ ref('int_exam_spine') }} e
where e.tc_claim_line_id is not null
  and e.billed_hcpcs <> e.ordered_cpt
  and not exists (
    select 1 from {{ ref('stg_order_changes') }} c
    where c.placer_order_number = e.placer_order_number and c.control = 'XO' and c.cpt = e.billed_hcpcs
  )
