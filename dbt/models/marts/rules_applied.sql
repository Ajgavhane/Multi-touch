-- One row: the validated rules this build ran with (config/attribution_rules.yml, via the
-- `rules` var) and the data-quality warn levels (macros/dq.sql), so reports show the real
-- parameters next to rules_version instead of hard-coding them.
select
    '{{ var("rules_version") }}' as rules_version,
    '{{ var("source_system") }}' as source_system,
    cast('{{ tojson(var("rules")) | replace("'", "''") }}' as json) as rules_json,
    cast('{{ tojson(dq_warn_thresholds()) }}' as json) as dq_warn_thresholds_json
