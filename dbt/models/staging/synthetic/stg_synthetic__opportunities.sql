select
    cast(opp_id as varchar) as opp_id,
    cast(account_id as varchar) as account_id,
    cast(opp_type as varchar) as opp_type,
    cast(amount_usd as double) as amount_usd,
    cast(created_at as timestamp) as created_at,
    cast(closed_at as timestamp) as closed_at,
    cast(is_closed as boolean) as is_closed,
    cast(is_won as boolean) as is_won,
    'synthetic' as source_system
from {{ source('raw_synthetic', 'opportunities') }}
