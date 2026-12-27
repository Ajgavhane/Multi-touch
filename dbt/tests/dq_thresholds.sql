{{ config(severity='warn') }}
-- Warn when inputs look unhealthy: more than 40% of won revenue credited through account
-- fallback, more than 5% of touches in unmapped channels, or more than 10% zero-touch won deals.
select *
from {{ ref('dq_attribution_health') }}
where pct_credit_account_fallback > 0.40
   or pct_touches_unmapped_channel > 0.05
   or pct_opps_zero_touch > 0.10
