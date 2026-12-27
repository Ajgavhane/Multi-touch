select
    cast(lead_id as varchar) as lead_id,
    {{ normalize_email('email') }} as email,
    cast(converted_contact_id as varchar) as converted_contact_id,
    cast(created_at as timestamp) as created_at,
    'synthetic' as source_system
from {{ source('raw_synthetic', 'leads') }}
