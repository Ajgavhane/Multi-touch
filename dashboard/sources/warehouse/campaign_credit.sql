select
    campaign_id,
    campaign_name,
    channel,
    model,
    credit_usd,
    deals_touched,
    pipeline_usd,
    cost_usd,
    roi
from marts.agg_campaign_credit
