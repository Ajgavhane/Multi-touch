-- How each won deal's contacts were found (R2), with its revenue.
with deals as (
    select distinct opp_id, amount_usd, coalesce(match_method, 'zero_touch') as match_method
    from marts.fct_attribution
    where model = 'linear' and (touch_id <> 'unattributed' or unattributed_reason = 'zero_touch')
)
select match_method, count(*) as deals, sum(amount_usd) as won_usd
from deals
group by match_method
