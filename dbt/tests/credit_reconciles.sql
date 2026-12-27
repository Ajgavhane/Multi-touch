-- For every model, credit per opportunity sums to amount_usd within 0.01, and every
-- attributed opportunity has all six models.
with per_opp as (
    select opp_id, model, sum(credit_usd) as credit_usd, max(amount_usd) as amount_usd
    from {{ ref('fct_attribution') }}
    group by opp_id, model
),

expected as (
    select o.opp_id, m.model
    from (select distinct opp_id from {{ ref('fct_attribution') }}) as o
    cross join (select unnest([{{ sql_list(attribution_model_names()) }}]) as model) as m
),

scoped_won as (
    select opp_id from ({{ scoped_opportunities() }}) as o
    where is_won {% if rule('scope.include_lost') %}or true{% endif %}
)

select e.opp_id, e.model, p.credit_usd, p.amount_usd, 'mismatch' as problem
from expected as e
left join per_opp as p on p.opp_id = e.opp_id and p.model = e.model
where p.opp_id is null or abs(p.credit_usd - p.amount_usd) > 0.01
union all
select s.opp_id, null, null, null, 'opportunity missing from fct_attribution'
from scoped_won as s
where s.opp_id not in (select opp_id from {{ ref('fct_attribution') }})
