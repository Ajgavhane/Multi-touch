{{ config(severity='warn') }}
-- Warn when inputs look unhealthy: more than 40% of won revenue credited through account
-- fallback, more than 5% of touches in unmapped channels, or more than 10% zero-touch won deals.
-- The levels live in macros/dq.sql.
select *
from {{ ref('dq_attribution_health') }}
where false
{%- for column, level in dq_warn_thresholds().items() %}
   or {{ column }} > {{ level }}
{%- endfor %}
