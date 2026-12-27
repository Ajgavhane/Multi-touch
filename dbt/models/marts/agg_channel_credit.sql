-- Channel x model x close month. Campaign cost is booked to its channel in the campaign's
-- start month, so monthly ROI mixes periods; compare channels on totals across months.
with credit as (
    select
        channel,
        model,
        cast(date_trunc('month', opp_closed_at) as date) as month,
        sum(credit_usd) as credit_usd,
        count(distinct case when credit_share > 0 then opp_id end) as deals_touched
    from {{ ref('fct_attribution') }}
    where is_won
    group by channel, model, cast(date_trunc('month', opp_closed_at) as date)
),

costs as (
    select
        channel,
        cast(date_trunc('month', start_date) as date) as month,
        sum(cost_usd) as cost_usd
    from {{ ref('canon_campaigns') }}
    where start_date is not null and cost_usd is not null
    group by channel, cast(date_trunc('month', start_date) as date)
),

model_names as (
    select distinct model from {{ ref('fct_attribution') }}
),

grid as (
    select channel, model, month from credit
    union
    select c.channel, m.model, c.month from costs as c cross join model_names as m
)

select
    g.channel,
    g.model,
    g.month,
    coalesce(cr.credit_usd, 0) as credit_usd,
    coalesce(cr.deals_touched, 0) as deals_touched,
    co.cost_usd,
    coalesce(cr.credit_usd, 0) / nullif(co.cost_usd, 0) as roi
from grid as g
left join credit as cr on cr.channel = g.channel and cr.model = g.model and cr.month = g.month
left join costs as co on co.channel = g.channel and co.month = g.month
