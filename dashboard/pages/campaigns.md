---
title: Campaigns
---

```sql models
select model, model_label, sort_order from warehouse.models order by sort_order
```

<Dropdown name=model data={models} value=model label=model_label defaultValue="w_shaped" title="Model" />

```sql campaigns
select
    campaign_id,
    campaign_name,
    channel,
    credit_usd,
    deals_touched,
    pipeline_usd,
    cost_usd,
    roi
from warehouse.campaign_credit
where model = '${inputs.model.value}'
order by credit_usd desc
```

Credit is the campaign's share of won revenue. Campaign names repeat when two campaigns share a
channel, topic and quarter, so the ID tells them apart. Pipeline applies the same shares to every closed
deal in scope, won and lost. Campaigns of type `unmapped` are missing from
`dbt/seeds/channel_map.csv`; see [Data quality](/data-quality).

<DataTable data={campaigns} rows=all search=true compact=true>
    <Column id=campaign_id title="ID" />
    <Column id=campaign_name title="Campaign" wrap=true />
    <Column id=channel />
    <Column id=credit_usd title="Won credit" fmt=usd0k />
    <Column id=pipeline_usd title="Pipeline credit" fmt=usd0k />
    <Column id=deals_touched title="Won deals" fmt=num0 />
    <Column id=cost_usd title="Cost" fmt=usd0 />
    <Column id=roi title="ROI (x)" fmt=num1 />
</DataTable>
