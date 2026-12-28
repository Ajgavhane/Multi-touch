-- The rules and data-quality warn levels this build ran with (marts.rules_applied), flattened.
with r as (select * from marts.rules_applied)
select
    rules_version,
    array_to_string(json_extract_string(rules_json, '$.scope.opp_types[*]'), ', ') as opp_types,
    cast(json_extract_string(rules_json, '$.scope.include_lost') as boolean) as include_lost,
    cast(json_extract_string(rules_json, '$.window.lookback_days') as integer) as lookback_days,
    cast(json_extract_string(rules_json, '$.window.include_post_opp_touches') as boolean)
        as include_post_opp_touches,
    array_to_string(json_extract_string(rules_json, '$.identity.precedence[*]'), ' → ')
        as identity_precedence,
    cast(json_extract_string(rules_json, '$.identity.account_fallback_weight') as double)
        as account_fallback_weight,
    array_to_string(json_extract_string(rules_json, '$.touch_events.include[*]'), ', ')
        as included_events,
    array_to_string(json_extract_string(rules_json, '$.touch_events.exclude[*]'), ', ')
        as excluded_events,
    cast(json_extract_string(rules_json, '$.touch_events.scanner_click_seconds') as integer)
        as scanner_click_seconds,
    cast(json_extract_string(rules_json, '$.dedupe.same_campaign_hours') as integer)
        as dedupe_hours,
    cast(json_extract_string(rules_json, '$.dedupe.max_touches_per_contact_campaign') as integer)
        as max_touches_per_contact_campaign,
    cast(json_extract_string(rules_json, '$.models.time_decay_half_life_days') as integer)
        as half_life_days,
    cast(json_extract_string(rules_json, '$.models.u_shaped.first') as double) as u_first,
    cast(json_extract_string(rules_json, '$.models.u_shaped.opp_creation') as double)
        as u_opp_creation,
    cast(json_extract_string(rules_json, '$.models.u_shaped.middle') as double) as u_middle,
    cast(json_extract_string(rules_json, '$.models.w_shaped.first') as double) as w_first,
    cast(json_extract_string(rules_json, '$.models.w_shaped.lead_creation') as double)
        as w_lead_creation,
    cast(json_extract_string(rules_json, '$.models.w_shaped.opp_creation') as double)
        as w_opp_creation,
    cast(json_extract_string(rules_json, '$.models.w_shaped.middle') as double) as w_middle,
    json_extract_string(rules_json, '$.zero_touch_channel') as zero_touch_channel,
    cast(json_extract_string(dq_warn_thresholds_json, '$.pct_credit_account_fallback') as double)
        as warn_credit_account_fallback,
    cast(json_extract_string(dq_warn_thresholds_json, '$.pct_touches_unmapped_channel') as double)
        as warn_touches_unmapped_channel,
    cast(json_extract_string(dq_warn_thresholds_json, '$.pct_opps_zero_touch') as double)
        as warn_opps_zero_touch
from r
