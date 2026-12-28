-- Channel x model x close month credit, with campaign cost by start month.
select
    channel,
    model,
    case model
        when 'first_touch' then 'First touch'
        when 'last_touch' then 'Last touch'
        when 'linear' then 'Linear'
        when 'time_decay' then 'Time decay'
        when 'u_shaped' then 'U-shaped'
        when 'w_shaped' then 'W-shaped'
    end as model_label,
    month,
    credit_usd,
    deals_touched,
    cost_usd,
    roi
from marts.agg_channel_credit
