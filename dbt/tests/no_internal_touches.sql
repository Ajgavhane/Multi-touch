-- R6: no clean touch belongs to a contact on an internal domain.
select t.touch_id, c.email
from {{ ref('int_touches_clean') }} as t
inner join {{ ref('int_contacts_resolved') }} as c on c.contact_id = t.contact_id
inner join {{ ref('internal_domains') }} as i on lower(i.domain) = c.email_domain
