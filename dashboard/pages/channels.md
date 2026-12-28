---
title: Channels
---

```sql models
select model, model_label, sort_order from warehouse.models order by sort_order
```

<Dropdown name=model data={models} value=model label=model_label defaultValue="w_shaped" title="Model" />

```sql monthly
select month, channel, credit_usd
from warehouse.channel_credit
where model = '${inputs.model.value}' and credit_usd <> 0
order by month
```

```sql all_time
select
    channel,
    sum(credit_usd) as credit_usd,
    sum(deals_touched) as deal_months_touched,
    sum(cost_usd) as cost_usd,
    sum(credit_usd) / nullif(sum(cost_usd), 0) as roi
from warehouse.channel_credit
where model = '${inputs.model.value}'
group by channel
order by credit_usd desc
```

## Won credit by close month

<BarChart data={monthly} x=month y=credit_usd series=channel type=stacked yFmt=usd0k />

## All-time credit, cost and ROI

ROI is credited revenue divided by campaign cost, both summed over the whole period. ROI is empty
where there is no campaign cost to divide by (organic, unattributed, and channels whose campaigns
cost nothing). Monthly ROI is not shown: credit lands in the deal's close month and cost in the
campaign's start month.

<DataTable data={all_time} rows=all>
    <Column id=channel />
    <Column id=credit_usd title="Credit" fmt=usd0k />
    <Column id=cost_usd title="Cost" fmt=usd0k />
    <Column id=roi title="ROI (x)" fmt=num1 />
</DataTable>
