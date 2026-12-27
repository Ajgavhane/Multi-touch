-- R3: no qualifying touch outside the attribution window.
select t.opp_touch_id, t.touch_at, t.opp_created_at, t.opp_closed_at
from {{ ref('int_touch_to_opp') }} as t
where not {{ in_attribution_window('t.touch_at', 't.opp_created_at', 't.opp_closed_at') }}
