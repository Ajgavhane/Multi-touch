-- One row: data-quality health of the latest dbt run.
select * exclude (built_at), cast(built_at as varchar) as built_at
from marts.dq_attribution_health
