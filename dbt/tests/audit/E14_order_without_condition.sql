-- E14: the order carries no statement of the patient's condition (OBR-31 blank).
-- 42 CFR 486.106(a)(2) requires one on a portable x-ray order.
select accession as record_key, 'E14' as rule
from {{ ref('stg_orders') }}
where control = 'NW' and trim(coalesce(reason, '')) = ''
