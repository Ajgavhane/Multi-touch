with source as (
    select * from {{ source('raw_synthetic', 'campaigns') }}
),

channel_map as (
    {{ channel_map('campaign_type') }}
),

costs as (
    select cast(campaign_id as varchar) as campaign_id, cast(cost_usd as double) as cost_usd
    from {{ ref('campaign_costs') }}
)

select
    cast(s.campaign_id as varchar) as campaign_id,
    cast(s.name as varchar) as name,
    cast(s.source_type as varchar) as source_type,
    coalesce(m.channel, 'unmapped') as channel,
    cast(s.start_date as date) as start_date,
    coalesce(k.cost_usd, cast(s.cost_usd as double)) as cost_usd,
    'synthetic' as source_system
from source as s
left join channel_map as m on lower(s.source_type) = m.match_value
left join costs as k on k.campaign_id = s.campaign_id
