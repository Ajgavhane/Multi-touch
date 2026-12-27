-- canon_touches: exactly one of contact_id / lead_id is set.
select touch_id, contact_id, lead_id
from {{ ref('canon_touches') }}
where (contact_id is null) = (lead_id is null)
