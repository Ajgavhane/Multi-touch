-- One row per opportunity x touch x model. Won deals only unless scope.include_lost.
select
    opp_id || '|' || touch_id || '|' || model as attribution_id,
    opp_id,
    touch_id,
    model,
    credit_share,
    credit_share * amount_usd as credit_usd,
    channel,
    campaign_id,
    contact_id,
    match_method,
    phase,
    touch_event,
    touch_at,
    touch_seq,
    is_first_touch,
    is_lead_creation_touch,
    is_opp_creation_touch,
    oc_fallback,
    unattributed_reason,
    amount_usd,
    is_won,
    opp_type,
    opp_created_at,
    opp_closed_at,
    '{{ var("rules_version") }}' as rules_version
from {{ ref('int_attribution_shares') }}
{%- if not rule('scope.include_lost') %}
where is_won
{%- endif %}
