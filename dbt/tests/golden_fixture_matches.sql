{{ config(enabled=var('golden_expected', none) is not none) }}
-- Golden fixture (fixtures/golden): fct_attribution shares equal expected.csv, row for row.
-- Runs only when the golden_expected var points at expected.csv (`make golden`).
with expected as (
    select opp_id, touch_id, model, cast(credit_share as double) as credit_share
    from read_csv('{{ var("golden_expected", "") }}', header = true, all_varchar = true)
),

actual as (
    select opp_id, touch_id, model, credit_share from {{ ref('fct_attribution') }}
)

select
    coalesce(e.opp_id, a.opp_id) as opp_id,
    coalesce(e.touch_id, a.touch_id) as touch_id,
    coalesce(e.model, a.model) as model,
    e.credit_share as expected_share,
    a.credit_share as actual_share
from expected as e
full outer join actual as a
    on a.opp_id = e.opp_id and a.touch_id = e.touch_id and a.model = e.model
where e.opp_id is null
   or a.opp_id is null
   or abs(e.credit_share - a.credit_share) > 1e-9
