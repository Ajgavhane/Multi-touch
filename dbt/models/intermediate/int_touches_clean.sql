-- Touches that pass R1 (engaged, not a scanner click), R2 (known person), R4.1 (dedupe)
-- and R6 (not internal). Attribution windows are applied per opportunity in int_touch_to_opp.
select
    touch_id,
    contact_id,
    account_id,
    person_resolution,
    campaign_id,
    channel,
    touch_event,
    touch_at,
    sent_at,
    utm_source,
    utm_medium,
    utm_campaign,
    source_system
from {{ ref('int_touches_flagged') }}
where is_eligible and not is_duplicate
