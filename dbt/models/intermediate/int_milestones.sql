-- R5 milestones per qualifying touch of an opportunity.
-- FT: earliest touch. OC: last touch on or before opp creation; if there is none, the last
-- touch before close (oc_fallback = true). LC: last touch on or before the earliest
-- became_lead_at of the deal's contacts; unknown (lc_known = false) when that date is missing
-- or precedes every touch.
with touches as (
    select * from {{ ref('int_touch_to_opp') }}
),

lead_dates as (
    select oc.opp_id, min(c.became_lead_at) as first_became_lead_at
    from {{ ref('int_opp_contacts') }} as oc
    inner join {{ ref('int_contacts_resolved') }} as c on c.contact_id = oc.contact_id
    group by oc.opp_id
),

ordered as (
    select
        t.*,
        row_number() over (partition by t.opp_id order by t.touch_at, t.touch_id) as touch_seq,
        count(*) over (partition by t.opp_id) as n_touches,
        (epoch(t.opp_closed_at) - epoch(t.touch_at)) / 86400.0 as days_to_close,
        l.first_became_lead_at
    from touches as t
    left join lead_dates as l on l.opp_id = t.opp_id
),

anchors as (
    select
        opp_id,
        max(touch_seq) filter (where touch_at <= opp_created_at) as oc_pre_seq,
        max(touch_seq) as last_seq,
        max(touch_seq) filter (
            where first_became_lead_at is not null and touch_at <= first_became_lead_at
        ) as lc_seq
    from ordered
    group by opp_id
)

select
    o.*,
    o.touch_seq = 1 as is_first_touch,
    o.touch_seq = coalesce(a.oc_pre_seq, a.last_seq) as is_opp_creation_touch,
    a.oc_pre_seq is null as oc_fallback,
    a.lc_seq is not null as lc_known,
    coalesce(o.touch_seq = a.lc_seq, false) as is_lead_creation_touch
from ordered as o
inner join anchors as a on a.opp_id = o.opp_id
