-- R2 identity: contacts per in-scope opportunity, by the first method in
-- identity.precedence that yields at least one contact. Internal contacts never link.
{%- set precedence = rule('identity.precedence') %}

with opps as (
    {{ scoped_opportunities() }}
),

accounts as (
    select account_id, domain from {{ ref('canon_accounts') }}
),

contacts as (
    select * from {{ ref('int_contacts_resolved') }} where not is_internal
),

touches as (
    select contact_id, touch_at from {{ ref('int_touches_clean') }}
),

contact_role_links as (
    select oc.opp_id, oc.contact_id, oc.is_primary
    from {{ ref('canon_opp_contacts') }} as oc
    inner join opps as o on o.opp_id = oc.opp_id
    inner join contacts as c on c.contact_id = oc.contact_id
),

association_links as (
    select distinct o.opp_id, c.contact_id, false as is_primary
    from opps as o
    inner join accounts as a on a.account_id = o.account_id
    inner join contacts as c on c.email_domain = a.domain
    inner join touches as t
        on t.contact_id = c.contact_id
        and {{ in_attribution_window('t.touch_at', 'o.created_at', 'o.closed_at') }}
),

account_fallback_links as (
    select o.opp_id, c.contact_id, false as is_primary
    from opps as o
    inner join contacts as c on c.account_id = o.account_id
),

candidates as (
    {%- for method in precedence %}
    select opp_id, contact_id, is_primary, '{{ method }}' as match_method, {{ loop.index }} as method_rank
    from {{ method }}_links
    {% if not loop.last %}union all{% endif %}
    {%- endfor %}
),

chosen as (
    select opp_id, min(method_rank) as method_rank from candidates group by opp_id
)

select
    c.opp_id,
    c.contact_id,
    c.match_method,
    bool_or(c.is_primary) as is_primary
from candidates as c
inner join chosen as ch on ch.opp_id = c.opp_id and ch.method_rank = c.method_rank
group by c.opp_id, c.contact_id, c.match_method
