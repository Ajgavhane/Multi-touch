---
title: Data quality
---

The synthetic generator plants each of these problems on purpose, so every metric below should be
above zero. On real CRM data, the thresholds flag inputs that make attribution unreliable.

```sql health
select * from warehouse.health
```

```sql rules
select * from warehouse.rules
```

```sql checks
with h as (select h.*, r.* exclude (rules_version) from ${health} as h cross join ${rules} as r),
checks_raw as (
    select 1 as sort_order, 'Won revenue credited through account fallback' as metric,
           pct_credit_account_fallback as value, warn_credit_account_fallback as warn_above,
           'Deals with no contact roles and no domain match: every account contact counts.' as meaning
    from h
    union all
    select 2, 'Clean touches in an unmapped channel', pct_touches_unmapped_channel, warn_touches_unmapped_channel,
           'Campaign types or UTM mediums missing from channel_map.csv.' from h
    union all
    select 3, 'Won deals with zero qualifying touches', pct_opps_zero_touch, warn_opps_zero_touch,
           'Their revenue goes to the ' || zero_touch_channel || ' channel.' from h
    union all
    select 4, 'Touched leads dropped (unconverted, no email match)', pct_leads_unconverted, cast(null as double),
           'Lead touches that could not be tied to a contact.' from h
    union all
    select 5, 'Eligible touches removed as duplicates', pct_touches_duplicate, cast(null as double),
           'Same person, channel and campaign within ' || cast(dedupe_hours as bigint) || ' hours.' from h
    union all
    select 6, 'Touches by internal or test contacts', pct_touches_internal, cast(null as double),
           'Domains in internal_domains.csv.' from h
    union all
    select 7, 'Touches that are not engaged actions', pct_touches_excluded_event, cast(null as double),
           'Excluded events: ' || excluded_events || '.' from h
    union all
    select 8, 'Email clicks within the scanner window', pct_touches_scanner_click, cast(null as double),
           'Clicks within ' || cast(scanner_click_seconds as bigint) || ' seconds of send: security scanners.' from h
)
select
    *,
    case
        when warn_above is null then 'info'
        when value > warn_above then 'warn'
        else 'ok'
    end as status
from checks_raw
order by sort_order
```

<Grid cols=3>
<BigValue data={health} value=touches_raw title="Raw touches" fmt=num0 />
<BigValue data={health} value=touches_clean title="Touches after rules" fmt=num0 />
<BigValue data={health} value=pct_won_opps_association title="Won deals matched by domain" fmt=pct1 />
</Grid>

<DataTable data={checks} rows=all>
    <Column id=metric wrap=true />
    <Column id=value fmt=pct1 />
    <Column id=warn_above title="Warn above" fmt=pct0 />
    <Column id=status />
    <Column id=meaning wrap=true />
</DataTable>

## How won deals were matched to people

```sql methods
select match_method, deals, won_usd from warehouse.match_methods order by deals desc
```

Contact roles come from the CRM. Association matches contacts by email domain. Account fallback
uses every contact on the account. Zero-touch deals had no qualifying touch at all.

<BarChart data={methods} x=match_method y=won_usd yFmt=usd0k swapXY=true />
