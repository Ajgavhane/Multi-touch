select
    cast(account_id as varchar) as account_id,
    {{ normalize_domain('domain') }} as domain,
    cast(name as varchar) as name,
    cast(industry as varchar) as industry,
    cast(employee_band as varchar) as employee_band,
    'synthetic' as source_system
from {{ source('raw_synthetic', 'accounts') }}
