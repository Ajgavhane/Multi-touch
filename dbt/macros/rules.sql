{#
  Rules come from config/attribution_rules.yml via `mta dbt-vars` (the Makefile passes them as
  the `rules` var). rule('window.lookback_days') returns one value; missing keys fail compilation.
#}
{% macro rule(path) %}
    {%- set rules = var('rules', none) -%}
    {%- if rules is none -%}
        {{ exceptions.raise_compiler_error("var 'rules' is not set: run dbt through make, or pass --vars \"$(uv run mta dbt-vars)\"") }}
    {%- endif -%}
    {%- set ns = namespace(node=rules) -%}
    {%- for key in path.split('.') -%}
        {%- if ns.node is not mapping or key not in ns.node -%}
            {{ exceptions.raise_compiler_error("rules has no key '" ~ path ~ "'") }}
        {%- endif -%}
        {%- set ns.node = ns.node[key] -%}
    {%- endfor -%}
    {{ return(ns.node) }}
{% endmacro %}

{% macro sql_list(values) -%}
    {%- for value in values -%}
        '{{ value | replace("'", "''") }}'{% if not loop.last %}, {% endif %}
    {%- endfor -%}
{%- endmacro %}

{# R3: created_at - lookback_days <= touch_at <= closed_at (or created_at without post-opp touches). #}
{% macro in_attribution_window(touch_at, created_at, closed_at) -%}
    ({{ touch_at }} >= {{ created_at }} - interval {{ rule('window.lookback_days') }} day
     and {{ touch_at }} <= {% if rule('window.include_post_opp_touches') %}{{ closed_at }}{% else %}{{ created_at }}{% endif %})
{%- endmacro %}

{# R6 scope: closed opportunities of the configured types. Won/lost filtering happens in marts. #}
{% macro scoped_opportunities() -%}
    select *
    from {{ ref('canon_opportunities') }}
    where is_closed
      and opp_type in ({{ sql_list(rule('scope.opp_types')) }})
{%- endmacro %}

{% macro safe_ratio(numerator, denominator) -%}
    cast({{ numerator }} as double) / nullif({{ denominator }}, 0)
{%- endmacro %}
