{# Lookup rows from seeds/channel_map.csv for one match_field; a source-specific row beats '*'. #}
{% macro channel_map(match_field) -%}
    select lower(match_value) as match_value, channel
    from {{ ref('channel_map') }}
    where match_field = '{{ match_field }}'
      and source_system in ('*', '{{ var("source_system") }}')
    qualify row_number() over (
        partition by lower(match_value)
        order by case when source_system = '*' then 1 else 0 end
    ) = 1
{%- endmacro %}

{#
  R1 channel of a touch: its campaign's channel; without a campaign, the UTM medium's channel;
  no UTM medium at all is organic. Anything not in the map is 'unmapped'.
#}
{% macro touch_channel(campaign_id, campaign_channel, utm_medium, utm_channel) -%}
    case
        when {{ campaign_id }} is not null then coalesce({{ campaign_channel }}, 'unmapped')
        when {{ utm_medium }} is null then 'organic'
        else coalesce({{ utm_channel }}, 'unmapped')
    end
{%- endmacro %}
