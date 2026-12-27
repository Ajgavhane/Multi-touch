-- No share below 0 or above 1 (with float tolerance).
select attribution_id, credit_share
from {{ ref('fct_attribution') }}
where credit_share < -1e-12 or credit_share > 1 + 1e-12 or credit_share is null
