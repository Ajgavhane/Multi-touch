-- One row per contact: account resolved by email domain when the source has none (R2),
-- and flagged when the email domain is internal (R6).
with contacts as (
    select * from {{ ref('canon_contacts') }}
),

accounts_by_domain as (
    select domain, account_id
    from {{ ref('canon_accounts') }}
    where domain is not null
    qualify row_number() over (partition by domain order by account_id) = 1
),

internal_domains as (
    select distinct lower(trim(domain)) as domain from {{ ref('internal_domains') }}
),

with_domain as (
    select *, {{ email_domain('email') }} as email_domain from contacts
)

select
    c.contact_id,
    coalesce(c.account_id, a.account_id) as account_id,
    case
        when c.account_id is not null then 'source'
        when a.account_id is not null then 'email_domain'
    end as account_match,
    c.email,
    c.email_domain,
    c.created_at,
    c.became_lead_at,
    i.domain is not null as is_internal,
    c.source_system
from with_domain as c
left join accounts_by_domain as a on c.account_id is null and a.domain = c.email_domain
left join internal_domains as i on i.domain = c.email_domain
