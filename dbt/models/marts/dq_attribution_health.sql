-- One row per run: data-quality health of the attribution inputs. Every pct_* is a 0-1 fraction.
-- Credit metrics use the linear model; the share of credit on fallback deals is the same in
-- every rule-based model.
with flagged as (
    select * from {{ ref('int_touches_flagged') }}
),

clean as (
    select * from {{ ref('int_touches_clean') }}
),

won as (
    select * from ({{ scoped_opportunities() }}) as o where is_won
),

won_touch_counts as (
    select w.opp_id, count(t.opp_touch_id) as touches
    from won as w
    left join {{ ref('int_touch_to_opp') }} as t on t.opp_id = w.opp_id
    group by w.opp_id
),

won_methods as (
    select distinct oc.opp_id, oc.match_method
    from {{ ref('int_opp_contacts') }} as oc
    inner join won as w on w.opp_id = oc.opp_id
),

credit as (
    select
        sum(credit_usd) filter (
            where match_method = 'account_fallback' and touch_id <> 'unattributed'
        ) as credit_account_fallback,
        sum(credit_usd) filter (where touch_id = 'unattributed') as credit_unattributed
    from {{ ref('fct_attribution') }}
    where is_won and model = 'linear'
),

leads as (
    select lead_id, bool_or(is_unresolved_person) as is_dropped
    from flagged
    where lead_id is not null
    group by lead_id
),

counts as (
    select
        (select count(*) from won) as won_opps,
        (select coalesce(sum(amount_usd), 0) from won) as won_usd,
        (select count(*) from won_touch_counts where touches = 0) as won_zero_touch,
        (select count(*) from won_methods where match_method = 'account_fallback') as won_fallback,
        (select count(*) from won_methods where match_method = 'association') as won_association,
        (select count(*) from flagged) as touches_raw,
        (select count(*) filter (where is_internal) from flagged) as touches_internal,
        (select count(*) filter (where is_excluded_event) from flagged) as touches_excluded_event,
        (select count(*) filter (where is_scanner_click) from flagged) as touches_scanner_click,
        (select count(*) filter (where is_eligible) from flagged) as touches_eligible,
        (select count(*) filter (where is_duplicate) from flagged) as touches_duplicate,
        (select count(*) from clean) as touches_clean,
        (select count(*) filter (where channel = 'unmapped') from clean) as touches_unmapped,
        (select count(*) from leads) as leads_touched,
        (select count(*) filter (where is_dropped) from leads) as leads_dropped,
        (select coalesce(credit_account_fallback, 0) from credit) as credit_account_fallback,
        (select coalesce(credit_unattributed, 0) from credit) as credit_unattributed
)

select
    '{{ var("rules_version") }}' as rules_version,
    '{{ var("source_system") }}' as source_system,
    current_timestamp as built_at,
    won_opps,
    won_usd,
    touches_raw,
    touches_clean,
    {{ safe_ratio('won_zero_touch', 'won_opps') }} as pct_opps_zero_touch,
    {{ safe_ratio('credit_account_fallback', 'won_usd') }} as pct_credit_account_fallback,
    {{ safe_ratio('credit_unattributed', 'won_usd') }} as pct_credit_unattributed,
    {{ safe_ratio('won_fallback', 'won_opps') }} as pct_won_opps_account_fallback,
    {{ safe_ratio('won_association', 'won_opps') }} as pct_won_opps_association,
    {{ safe_ratio('touches_unmapped', 'touches_clean') }} as pct_touches_unmapped_channel,
    {{ safe_ratio('leads_dropped', 'leads_touched') }} as pct_leads_unconverted,
    {{ safe_ratio('touches_duplicate', 'touches_eligible') }} as pct_touches_duplicate,
    {{ safe_ratio('touches_internal', 'touches_raw') }} as pct_touches_internal,
    {{ safe_ratio('touches_excluded_event', 'touches_raw') }} as pct_touches_excluded_event,
    {{ safe_ratio('touches_scanner_click', 'touches_raw') }} as pct_touches_scanner_click
from counts
