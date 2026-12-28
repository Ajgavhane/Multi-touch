---
title: Methodology
---

```sql rules
select * from warehouse.rules
```

```sql text
-- Each sentence is built from the rules this build ran with, so the page never drifts from
-- config/attribution_rules.yml.
select
    'Closed deals of type ' || opp_types || '. '
        || case when include_lost then 'Lost deals are attributed as pipeline too.'
                else 'Revenue credit covers won deals only.' end as scope,
    included_events || '. These never count: ' || excluded_events || '.' as events,
    'Email clicks within ' || cast(scanner_click_seconds as bigint)
        || ' seconds of send are treated as security scanners and dropped.' as scanner,
    'From ' || cast(lookback_days as bigint) || ' days before the opportunity was created to its '
        || case when include_post_opp_touches then 'close' else 'creation' end || ' date.'
        as window_text,
    'The same person, channel and campaign within ' || cast(dedupe_hours as bigint)
        || ' hours is one touch, and each person-campaign pair counts at most '
        || cast(max_touches_per_contact_campaign as bigint) || ' time(s) per deal.' as dedupe,
    identity_precedence || '. Account-fallback touches keep '
        || cast(round(account_fallback_weight * 100) as integer)
        || '% of the deal''s credit. Internal and test domains are removed.' as people,
    'Their revenue goes to the ' || zero_touch_channel
        || ' channel, so credit always adds up to won revenue.' as zero_touch,
    'Halves a touch''s weight for every ' || cast(half_life_days as bigint) || ' days before close.'
        as time_decay,
    cast(round(u_first * 100) as integer) || '% to the first touch, '
        || cast(round(u_opp_creation * 100) as integer)
        || '% to the touch that created the opportunity and '
        || cast(round(u_middle * 100) as integer) || '% to the rest.' as u_shaped,
    cast(round(w_first * 100) as integer) || '% to the first touch, '
        || cast(round(w_lead_creation * 100) as integer) || '% to lead creation, '
        || cast(round(w_opp_creation * 100) as integer) || '% to opportunity creation and '
        || cast(round(w_middle * 100) as integer) || '% to the rest.' as w_shaped
from ${rules}
```

```sql models
select model_label as model, question from warehouse.models order by sort_order
```

Every number on this site comes from the dbt project in the repository, run on synthetic data.
The parameters below are read from the build itself (`marts.rules_applied`), which took them from
`config/attribution_rules.yml`; the rules version is a hash of that file. The full spec is
`docs/PLAN.md`.

**Rules version:** <Value data={rules} column=rules_version />

## What counts as a touch

- **Deals in scope:** <Value data={text} column=scope />
- **Engaged actions only:** <Value data={text} column=events />
- **Scanner clicks:** <Value data={text} column=scanner />
- **Window:** <Value data={text} column=window_text />
- **Deduplication:** <Value data={text} column=dedupe />
- **People, in order:** <Value data={text} column=people />
- **Deals with no qualifying touch:** <Value data={text} column=zero_touch />

## The six models

<DataTable data={models} rows=all />

- **Time decay:** <Value data={text} column=time_decay />
- **U-shaped:** <Value data={text} column=u_shaped />
- **W-shaped:** <Value data={text} column=w_shaped />

Data-driven models (Markov removal effect and Shapley values) are planned for a later phase.

## Limits

- **Attribution is not causation.** It shares credit among touches that happened; it cannot say
  which ones made the difference.
- **Untracked touches don't appear.** Ad impressions, dark social and word of mouth are invisible
  to every model here.
- **The data is synthetic.** It's generated with planted channel effects so the method can be
  checked. No real CRM data is published on this site.
