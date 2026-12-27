-- Every canonical touch with the person it resolves to and a flag per touchpoint rule.
-- int_touches_clean keeps the rows with no flag; dq_attribution_health counts the flags.
{%- set include_events = rule('touch_events.include') %}
{%- set exclude_events = rule('touch_events.exclude') %}
{%- set scanner_seconds = rule('touch_events.scanner_click_seconds') %}
{%- set dedupe_seconds = rule('dedupe.same_campaign_hours') * 3600 %}

with touches as (
    select * from {{ ref('canon_touches') }}
),

leads as (
    select * from {{ ref('canon_leads') }}
),

contacts as (
    select * from {{ ref('int_contacts_resolved') }}
),

contact_by_email as (
    select email, min(contact_id) as contact_id
    from contacts
    where email is not null
    group by email
),

-- R2 leads: converted leads move to their contact; unconverted ones match a contact by email.
resolved as (
    select
        t.*,
        case
            when t.contact_id is not null then t.contact_id
            when l.converted_contact_id is not null then l.converted_contact_id
            else e.contact_id
        end as resolved_contact_id,
        case
            when t.contact_id is not null then 'contact'
            when l.converted_contact_id is not null then 'converted_lead'
            when e.contact_id is not null then 'lead_email_match'
            else 'lead_unresolved'
        end as person_resolution
    from touches as t
    left join leads as l on l.lead_id = t.lead_id
    left join contact_by_email as e
        on t.contact_id is null
        and l.converted_contact_id is null
        and e.email = l.email
),

flagged as (
    select
        r.*,
        c.account_id,
        c.contact_id is null as is_unresolved_person,
        coalesce(c.is_internal, false) as is_internal,
        (
            r.touch_event not in ({{ sql_list(include_events) }})
            or r.touch_event in ({{ sql_list(exclude_events) }})
        ) as is_excluded_event,
        coalesce(
            r.touch_event = 'clicked'
            and r.sent_at is not null
            and epoch(r.touch_at) - epoch(r.sent_at) <= {{ scanner_seconds }},
            false
        ) as is_scanner_click
    from resolved as r
    left join contacts as c on c.contact_id = r.resolved_contact_id
),

-- R4.1: same person, channel and campaign (or channel alone without a campaign). Consecutive
-- touches less than same_campaign_hours apart form one cluster; the earliest is kept.
eligible as (
    select
        touch_id,
        lag(touch_at) over (
            partition by resolved_contact_id, channel, coalesce(campaign_id, '')
            order by touch_at, touch_id
        ) as previous_touch_at
    from flagged
    where not (is_unresolved_person or is_internal or is_excluded_event or is_scanner_click)
)

select
    f.touch_id,
    f.contact_id as source_contact_id,
    f.lead_id,
    f.resolved_contact_id as contact_id,
    f.person_resolution,
    f.account_id,
    f.campaign_id,
    f.channel,
    f.touch_event,
    f.touch_at,
    f.sent_at,
    f.utm_source,
    f.utm_medium,
    f.utm_campaign,
    f.source_system,
    f.is_unresolved_person,
    f.is_internal,
    f.is_excluded_event,
    f.is_scanner_click,
    e.touch_id is not null as is_eligible,
    coalesce(epoch(f.touch_at) - epoch(e.previous_touch_at) < {{ dedupe_seconds }}, false)
        as is_duplicate
from flagged as f
left join eligible as e on e.touch_id = f.touch_id
