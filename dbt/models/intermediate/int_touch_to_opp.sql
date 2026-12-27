-- Qualifying touches per opportunity: R3 window and phase, R4.2 cap per (contact, campaign)
-- (per (contact, channel) for touches without a campaign; earliest kept, ties by touch_id).
{%- set cap = rule('dedupe.max_touches_per_contact_campaign') %}

with opps as (
    {{ scoped_opportunities() }}
),

links as (
    select * from {{ ref('int_opp_contacts') }}
),

touches as (
    select * from {{ ref('int_touches_clean') }}
),

in_window as (
    select
        o.opp_id,
        t.touch_id,
        t.contact_id,
        l.match_method,
        t.campaign_id,
        t.channel,
        t.touch_event,
        t.touch_at,
        case when t.touch_at <= o.created_at then 'pre_opp' else 'post_opp' end as phase,
        o.created_at as opp_created_at,
        o.closed_at as opp_closed_at,
        o.is_won,
        o.amount_usd
    from links as l
    inner join opps as o on o.opp_id = l.opp_id
    inner join touches as t on t.contact_id = l.contact_id
    where {{ in_attribution_window('t.touch_at', 'o.created_at', 'o.closed_at') }}
),

ranked as (
    select
        *,
        row_number() over (
            partition by opp_id, contact_id, coalesce(campaign_id, 'channel:' || channel)
            order by touch_at, touch_id
        ) as contact_campaign_seq
    from in_window
)

select
    opp_id || '|' || touch_id as opp_touch_id,
    opp_id,
    touch_id,
    contact_id,
    match_method,
    campaign_id,
    channel,
    touch_event,
    touch_at,
    phase,
    opp_created_at,
    opp_closed_at,
    is_won,
    amount_usd
from ranked
where contact_campaign_seq <= {{ cap }}
