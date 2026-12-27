with source as (
    select * from {{ source('raw_synthetic', 'touches') }}
),

campaigns as (
    select campaign_id, channel from {{ ref('stg_synthetic__campaigns') }}
),

utm_map as (
    {{ channel_map('utm_medium') }}
)

select
    cast(t.touch_id as varchar) as touch_id,
    cast(t.contact_id as varchar) as contact_id,
    cast(t.lead_id as varchar) as lead_id,
    cast(t.campaign_id as varchar) as campaign_id,
    {{ touch_channel('t.campaign_id', 'c.channel', 't.utm_medium', 'u.channel') }} as channel,
    lower(t.touch_event) as touch_event,
    cast(t.touch_at as timestamp) as touch_at,
    cast(t.sent_at as timestamp) as sent_at,
    cast(t.utm_source as varchar) as utm_source,
    lower(t.utm_medium) as utm_medium,
    cast(t.utm_campaign as varchar) as utm_campaign,
    'synthetic' as source_system
from source as t
left join campaigns as c on c.campaign_id = t.campaign_id
left join utm_map as u on u.match_value = lower(t.utm_medium)
