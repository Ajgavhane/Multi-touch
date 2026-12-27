-- Campaign x model: credit on won deals and the same shares applied to every closed in-scope
-- deal (won and lost) as pipeline. Touches without a campaign (organic) are not listed.
with shares as (
    select * from {{ ref('int_attribution_shares') }} where campaign_id is not null
),

won as (
    select campaign_id, model, sum(credit_share * amount_usd) as credit_usd,
           count(distinct case when credit_share > 0 then opp_id end) as deals_touched
    from shares
    where is_won
    group by campaign_id, model
),

pipeline as (
    select campaign_id, model, sum(credit_share * amount_usd) as pipeline_usd
    from shares
    group by campaign_id, model
),

campaigns as (
    select * from {{ ref('canon_campaigns') }}
),

model_names as (
    select unnest([{{ sql_list(attribution_model_names()) }}]) as model
)

select
    c.campaign_id,
    c.name as campaign_name,
    c.channel,
    m.model,
    coalesce(w.credit_usd, 0) as credit_usd,
    coalesce(w.deals_touched, 0) as deals_touched,
    coalesce(p.pipeline_usd, 0) as pipeline_usd,
    c.cost_usd,
    coalesce(w.credit_usd, 0) / nullif(c.cost_usd, 0) as roi
from campaigns as c
cross join model_names as m
left join won as w on w.campaign_id = c.campaign_id and w.model = m.model
left join pipeline as p on p.campaign_id = c.campaign_id and p.model = m.model
