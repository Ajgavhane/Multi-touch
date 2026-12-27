-- (opp_id, contact_id) is the primary key of canon_opp_contacts and int_opp_contacts.
select 'canon_opp_contacts' as model, opp_id, contact_id, count(*) as n
from {{ ref('canon_opp_contacts') }}
group by opp_id, contact_id
having count(*) > 1
union all
select 'int_opp_contacts', opp_id, contact_id, count(*)
from {{ ref('int_opp_contacts') }}
group by opp_id, contact_id
having count(*) > 1
