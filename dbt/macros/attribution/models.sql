{#
  Rule-based attribution models (docs/PLAN.md, "Attribution models"). Each macro returns a SQL
  expression for the share of one touch, evaluated over int_milestones rows; window functions
  partition by opp_id, and shares sum to 1 per opportunity before account-fallback scaling.
#}

{% macro attribution_model_names() -%}
    {{ return(['first_touch', 'last_touch', 'linear', 'time_decay', 'u_shaped', 'w_shaped']) }}
{%- endmacro %}

{% macro credit_first_touch() -%}
    case when is_first_touch then 1.0 else 0.0 end
{%- endmacro %}

{# Last touch (pre-opp): the opportunity-creation touch, with R5's fallback. #}
{% macro credit_last_touch() -%}
    case when is_opp_creation_touch then 1.0 else 0.0 end
{%- endmacro %}

{% macro credit_linear() -%}
    1.0 / n_touches
{%- endmacro %}

{# s_i = 2^(-d_i / h) / sum_j 2^(-d_j / h); d = days from touch to opp close. #}
{% macro credit_time_decay(half_life_days) -%}
    pow(2.0, -days_to_close / {{ half_life_days }})
    / sum(pow(2.0, -days_to_close / {{ half_life_days }})) over (partition by opp_id)
{%- endmacro %}

{% macro credit_u_shaped(weights) -%}
    {{ milestone_shares(weights['first'], weights['opp_creation'], weights['middle']) }}
{%- endmacro %}

{% macro credit_w_shaped(weights) -%}
    {{ milestone_shares(
        weights['first'], weights['opp_creation'], weights['middle'], weights['lead_creation']
    ) }}
{%- endmacro %}

{#
  Milestone models (U and W). In order:
  1. An unknown LC (W only) gives half its weight to FT and half to OC.
  2. A touch that is several milestones gets the sum of their weights.
  3. Middle touches (no milestone) share the middle weight equally; with no middle touches,
     milestone weights are rescaled pro rata to sum to 1.
  Account-fallback scaling happens afterwards, in int_attribution_shares.
#}
{% macro milestone_shares(first, opp_creation, middle, lead_creation=none) -%}
    {%- if lead_creation is none -%}
        {%- set milestone_weight -%}
            (case when is_first_touch then {{ first }} else 0.0 end
             + case when is_opp_creation_touch then {{ opp_creation }} else 0.0 end)
        {%- endset -%}
        {%- set is_middle = "not (is_first_touch or is_opp_creation_touch)" -%}
    {%- else -%}
        {%- set milestone_weight -%}
            (case when is_first_touch
                  then {{ first }} + case when lc_known then 0.0 else {{ lead_creation }} / 2.0 end
                  else 0.0 end
             + case when is_opp_creation_touch
                  then {{ opp_creation }} + case when lc_known then 0.0 else {{ lead_creation }} / 2.0 end
                  else 0.0 end
             + case when is_lead_creation_touch then {{ lead_creation }} else 0.0 end)
        {%- endset -%}
        {%- set is_middle = "not (is_first_touch or is_opp_creation_touch or is_lead_creation_touch)" -%}
    {%- endif -%}
    case
        when sum(case when {{ is_middle }} then 1 else 0 end) over (partition by opp_id) > 0 then
            case
                when {{ is_middle }}
                    then {{ middle }} / sum(case when {{ is_middle }} then 1 else 0 end) over (partition by opp_id)
                else {{ milestone_weight }}
            end
        else {{ milestone_weight }} / sum({{ milestone_weight }}) over (partition by opp_id)
    end
{%- endmacro %}
