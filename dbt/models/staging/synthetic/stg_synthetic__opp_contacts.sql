select
    cast(opp_id as varchar) as opp_id,
    cast(contact_id as varchar) as contact_id,
    'contact_role' as match_method,
    cast(is_primary as boolean) as is_primary
from {{ source('raw_synthetic', 'opp_contacts') }}
