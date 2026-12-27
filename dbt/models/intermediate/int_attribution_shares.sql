-- Share of every in-scope closed opportunity (won and lost) per touch and rule-based model.
-- Account-fallback deals (R2) keep account_fallback_weight of each share; the remainder, and all
-- of a zero-touch deal (R6), goes to one synthetic touch in zero_touch_channel.
{%- set fallback_weight = rule('identity.account_fallback_weight') %}
{%- set zero_touch_channel = rule('zero_touch_channel') %}
{%- set models = {
    'first_touch': credit_first_touch(),
    'last_touch': credit_last_touch(),
    'linear': credit_linear(),
    'time_decay': credit_time_decay(rule('models.time_decay_half_life_days')),
    'u_shaped': credit_u_shaped(rule('models.u_shaped')),
    'w_shaped': credit_w_shaped(rule('models.w_shaped')),
} %}
{%- if models.keys() | list != attribution_model_names() %}
    {{ exceptions.raise_compiler_error("int_attribution_shares models differ from attribution_model_names()") }}
{%- endif %}

with milestones as (
    select * from {{ ref('int_milestones') }}
),

opps as (
    {{ scoped_opportunities() }}
),

opp_methods as (
    select opp_id, min(match_method) as match_method
    from milestones
    group by opp_id
),

model_names as (
    select * from (values {% for name in models %}('{{ name }}'){% if not loop.last %}, {% endif %}{% endfor %}) as m (model)
),

raw_shares as (
    {%- for name, expression in models.items() %}
    select opp_id, touch_id, '{{ name }}' as model, {{ expression }} as raw_share
    from milestones
    {% if not loop.last %}union all{% endif %}
    {%- endfor %}
),

touch_rows as (
    select
        m.opp_id,
        m.touch_id,
        s.model,
        s.raw_share * case when m.match_method = 'account_fallback' then {{ fallback_weight }} else 1.0 end
            as credit_share,
        m.channel,
        m.campaign_id,
        m.contact_id,
        m.match_method,
        m.phase,
        m.touch_event,
        m.touch_at,
        m.touch_seq,
        m.is_first_touch,
        m.is_lead_creation_touch,
        m.is_opp_creation_touch,
        m.oc_fallback,
        cast(null as varchar) as unattributed_reason
    from raw_shares as s
    inner join milestones as m on m.opp_id = s.opp_id and m.touch_id = s.touch_id
),

unattributed_rows as (
    select
        o.opp_id,
        'unattributed' as touch_id,
        n.model,
        case when om.opp_id is null then 1.0 else 1.0 - {{ fallback_weight }} end as credit_share,
        '{{ zero_touch_channel }}' as channel,
        cast(null as varchar) as campaign_id,
        cast(null as varchar) as contact_id,
        om.match_method,
        cast(null as varchar) as phase,
        cast(null as varchar) as touch_event,
        cast(null as timestamp) as touch_at,
        cast(null as bigint) as touch_seq,
        false as is_first_touch,
        false as is_lead_creation_touch,
        false as is_opp_creation_touch,
        false as oc_fallback,
        case when om.opp_id is null then 'zero_touch' else 'account_fallback_remainder' end
            as unattributed_reason
    from opps as o
    cross join model_names as n
    left join opp_methods as om on om.opp_id = o.opp_id
    where om.opp_id is null
    {%- if fallback_weight < 1 %}
       or om.match_method = 'account_fallback'
    {%- endif %}
),

all_rows as (
    select * from touch_rows
    union all
    select * from unattributed_rows
)

select
    r.*,
    o.amount_usd,
    o.is_won,
    o.opp_type,
    o.created_at as opp_created_at,
    o.closed_at as opp_closed_at
from all_rows as r
inner join opps as o on o.opp_id = r.opp_id
