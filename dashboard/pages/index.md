---
title: Multi-touch attribution
---

<Alert status="info">
Synthetic demo data from <code>mta generate</code>. Attribution splits a deal's revenue across the
touches that preceded it; it does not prove that a channel caused revenue. Measuring that needs
holdout tests.
</Alert>

```sql health
select * from warehouse.health
```

```sql models
select model_label from warehouse.models order by sort_order
```

```sql totals
-- Channels by average credit across models, the zero-touch channel last; models in spec order.
with by_model as (
    select c.channel, c.model, c.model_label, m.sort_order, sum(c.credit_usd) as credit_usd
    from warehouse.channel_credit as c
    inner join warehouse.models as m using (model)
    group by all
),
channel_rank as (
    select channel, avg(credit_usd) as avg_credit_usd
    from by_model
    group by channel
)
select b.channel, b.model, b.model_label, b.credit_usd
from by_model as b
inner join channel_rank as r using (channel)
cross join warehouse.rules as rules
order by b.channel = rules.zero_touch_channel, r.avg_credit_usd desc, b.sort_order
```

```sql spread
-- The zero-touch channel gets the same credit under every model, so it is left out.
with per_channel as (
    select channel, model_label, credit_usd
    from ${totals}
    where channel <> (select zero_touch_channel from warehouse.rules)
),
ranked as (
    select
        channel,
        min(credit_usd) as min_credit_usd,
        max(credit_usd) as max_credit_usd,
        arg_min(model_label, credit_usd) as lowest_model,
        arg_max(model_label, credit_usd) as highest_model
    from per_channel
    group by channel
)
select
    *,
    max_credit_usd - min_credit_usd as swing_usd,
    (max_credit_usd - min_credit_usd) / nullif((select won_usd from ${health}), 0) as swing_share
from ranked
order by swing_usd desc
```

<Grid cols=4>
<BigValue data={health} value=won_usd title="Won revenue" fmt=usd0k />
<BigValue data={health} value=won_opps title="Won deals" fmt=num0 />
<BigValue data={health} value=pct_credit_unattributed title="Unattributed credit" fmt=pct1 />
<BigValue data={health} value=rules_version title="Rules version" />
</Grid>

## Credit by channel under each model

Every model splits the same <Value data={health} column=won_usd fmt=usd0k /> of won revenue. The
bars show how differently the six models assign it.

<BarChart
    data={totals}
    x=channel
    y=credit_usd
    series=model_label
    seriesOrder={models.map((m) => m.model_label)}
    type=grouped
    swapXY=true
    yFmt=usd0k
    chartAreaHeight=520
    sort=false
/>

## How far credit moves between models

The swing is the gap between a channel's most and least generous model, as a share of won
revenue. Large swings mean the channel's story depends on which model you pick. Unattributed
revenue is the same under every model, so it isn't listed.

<DataTable data={spread} rows=all>
    <Column id=channel />
    <Column id=highest_model title="Most credit under" />
    <Column id=max_credit_usd title="Max" fmt=usd0k />
    <Column id=lowest_model title="Least credit under" />
    <Column id=min_credit_usd title="Min" fmt=usd0k />
    <Column id=swing_usd title="Swing" fmt=usd0k />
    <Column id=swing_share title="Swing / won revenue" fmt=pct1 />
</DataTable>

See [Channels](/channels) for monthly credit and ROI, [Campaigns](/campaigns),
[Data quality](/data-quality) and [Methodology](/methodology).
