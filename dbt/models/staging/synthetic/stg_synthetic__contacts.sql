select
    cast(contact_id as varchar) as contact_id,
    cast(account_id as varchar) as account_id,
    {{ normalize_email('email') }} as email,
    cast(created_at as timestamp) as created_at,
    cast(became_lead_at as timestamp) as became_lead_at,
    'synthetic' as source_system
from {{ source('raw_synthetic', 'contacts') }}
