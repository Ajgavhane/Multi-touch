{# Canonical models select from the staging adapter of the active source_system var. #}
{% macro canonical_select(entity) -%}
    {%- set supported = ['synthetic'] -%}
    {%- set source_system = var('source_system') -%}
    {%- if source_system not in supported -%}
        {{ exceptions.raise_compiler_error("source_system '" ~ source_system ~ "' has no staging models yet; supported: " ~ supported | join(', ')) }}
    {%- endif -%}
    select * from {{ ref('stg_' ~ source_system ~ '__' ~ entity) }}
{%- endmacro %}
