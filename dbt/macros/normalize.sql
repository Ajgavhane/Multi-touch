{# Lower-case, strip scheme, 'www.' and any path: 'https://www.Acme.com/x' -> 'acme.com'. #}
{% macro normalize_domain(expr) -%}
    nullif(split_part(regexp_replace(lower(trim({{ expr }})), '^(https?://)?(www\.)?', ''), '/', 1), '')
{%- endmacro %}

{% macro normalize_email(expr) -%}
    nullif(lower(trim({{ expr }})), '')
{%- endmacro %}

{% macro email_domain(expr) -%}
    nullif(split_part({{ expr }}, '@', 2), '')
{%- endmacro %}
