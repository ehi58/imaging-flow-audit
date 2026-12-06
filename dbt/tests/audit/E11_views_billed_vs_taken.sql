-- E11: the instance count of the study must fall inside the range of views the
-- billed code's descriptor allows (data/vocab/procedures.csv: min_views, max_views).
-- A code that says "minimum of N views" has no upper limit, so extra images on
-- it are not a flag (CMS NCCI Policy Manual, chapter 9).
select e.tc_claim_line_id as record_key, 'E11' as rule
from {{ ref('int_exam_spine') }} e
join {{ ref('stg_vocab') }} v on v.kind = 'procedure' and v.code = e.billed_hcpcs
where e.study_uid is not null and e.tc_claim_line_id is not null
  and (e.instance_count < v.min_views or (v.max_views is not null and e.instance_count > v.max_views))
