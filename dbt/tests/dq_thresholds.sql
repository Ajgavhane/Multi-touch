{{ config(severity='warn') }}
-- Warn when inputs look unhealthy: fallback > 40% of won deals, unmapped touches > 5%,
-- zero-touch won deals > 10%. (Phase 2 switches fallback to its share of credit.)
select *
from {{ ref('dq_attribution_health') }}
where pct_won_opps_account_fallback > 0.40
   or pct_touches_unmapped_channel > 0.05
   or pct_opps_zero_touch > 0.10
