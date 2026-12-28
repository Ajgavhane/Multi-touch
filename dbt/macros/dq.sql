{#
  Warn levels for dq_attribution_health (spec: docs/PLAN.md, dq_thresholds). The dq_thresholds
  test and marts.rules_applied (which the dashboard reads) both use this one definition.
#}
{% macro dq_warn_thresholds() %}
    {{ return({
        'pct_credit_account_fallback': 0.40,
        'pct_touches_unmapped_channel': 0.05,
        'pct_opps_zero_touch': 0.10,
    }) }}
{% endmacro %}
