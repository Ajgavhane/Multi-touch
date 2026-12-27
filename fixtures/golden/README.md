# Golden fixture

Six hand-built won deals with the expected share of every touch under each rule-based model,
worked out by hand below and written to `expected.csv`. `make golden` (and
`tests/test_golden.py`) loads these raw CSVs, runs `dbt build` with `attribution_rules.yml`
(the defaults, except `account_fallback_weight: 0.5`) and the singular test
`golden_fixture_matches` compares `fct_attribution` with `expected.csv` row by row
(tolerance 1e-9).

All timestamps are midnight UTC. Every deal closes on 2026-09-01. Deals 1, 2, 5 and 6 are
created on 2026-06-01; deals 3 and 4 on 2026-06-10. Touch dates are whole multiples of 30 days
before close, so with the 30-day half-life each time-decay weight is a power of 1/2:

| Days before close | Date | Weight 2^(−d/30) |
| --- | --- | --- |
| 30 | 2026-08-02 | 1/2 |
| 60 | 2026-07-03 | 1/4 |
| 90 | 2026-06-03 | 1/8 |
| 120 | 2026-05-04 | 1/16 |
| 150 | 2026-04-04 | 1/32 |

U-shaped: FT 0.40, OC 0.40, middle 0.20. W-shaped: FT 0.30, LC 0.30, OC 0.30, middle 0.10.

## 1. One touch only

`g_t11` webinar, 05-04 (pre-opp). It is FT and OC, the only touch: every model gives 1.

## 2. Two touches, FT = OC (milestone collision)

`g_t21` paid ad 05-04 (pre-opp), `g_t22` webinar 08-02 (post-opp). OC is the last touch on or
before 06-01, which is `g_t21`, also FT. No contact has `became_lead_at`, so LC is unknown.

| Model | g_t21 | g_t22 | Working |
| --- | --- | --- | --- |
| first_touch | 1 | 0 | |
| last_touch | 1 | 0 | OC = g_t21 |
| linear | 0.5 | 0.5 | |
| time_decay | 1/9 | 8/9 | (1/16) / (1/16 + 1/2) |
| u_shaped | 0.8 | 0.2 | FT + OC collide: 0.4 + 0.4; g_t22 is the only middle touch |
| w_shaped | 0.9 | 0.1 | LC unknown: FT 0.45, OC 0.45, collide; middle 0.1 |

## 3. Five touches, LC known (standard W-shaped)

Created 06-10. Contact `g_con_3a` became a lead on 05-10.

| Touch | Date | Phase | Milestone |
| --- | --- | --- | --- |
| g_t31 content | 04-04 | pre | FT |
| g_t32 webinar | 05-04 | pre | LC (last touch on or before 05-10) |
| g_t33 event | 06-03 | pre | OC (last touch on or before 06-10) |
| g_t34 cold email reply | 07-03 | post | middle |
| g_t35 sales meeting | 08-02 | post | middle |

| Model | t31 | t32 | t33 | t34 | t35 |
| --- | --- | --- | --- | --- | --- |
| first_touch | 1 | 0 | 0 | 0 | 0 |
| last_touch | 0 | 0 | 1 | 0 | 0 |
| linear | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 |
| time_decay | 1/31 | 2/31 | 4/31 | 8/31 | 16/31 |
| u_shaped | 0.4 | 0.2/3 | 0.4 | 0.2/3 | 0.2/3 |
| w_shaped | 0.3 | 0.3 | 0.3 | 0.05 | 0.05 |

Time decay: weights 1/32, 1/16, 1/8, 1/4, 1/2 sum to 31/32. U-shaped ignores LC, so t32 is a
middle touch there.

## 4. Account fallback only, weight 0.5

No contact roles, and the only contact emails from `delta-mail.example` while the account's
domain is `delta.example`, so association finds nobody and the account's contacts are used.
Created 06-10. `g_t41` paid ad 05-04 (FT), `g_t42` organic form fill 06-03 (OC). No middle
touch, LC unknown. Each share is halved; the other half goes to `unattributed`.

| Model | Before scaling (t41, t42) | g_t41 | g_t42 | unattributed |
| --- | --- | --- | --- | --- |
| first_touch | 1, 0 | 0.5 | 0 | 0.5 |
| last_touch | 0, 1 | 0 | 0.5 | 0.5 |
| linear | 0.5, 0.5 | 0.25 | 0.25 | 0.5 |
| time_decay | 1/3, 2/3 ((1/16) / (1/16 + 1/8)) | 1/6 | 1/3 | 0.5 |
| u_shaped | 0.5, 0.5 (no middle: 0.4 and 0.4 rescaled) | 0.25 | 0.25 | 0.5 |
| w_shaped | 0.5, 0.5 (0.45 and 0.45 rescaled) | 0.25 | 0.25 | 0.5 |

## 5. Won deal with zero qualifying touches

The contact's only touches are an email open and a click 30 seconds after send (a security
scanner under R1). Neither counts, so every model gives `unattributed` 1.

## 6. Every touch after opp creation (OC fallback)

Not in the original list of five; added because the synthetic data never triggers this rule.
`g_t61` webinar 07-03 and `g_t62` event 08-02, both after creation on 06-01. No touch is on or
before creation, so OC falls back to the last touch before close, `g_t62`.

| Model | g_t61 | g_t62 | Working |
| --- | --- | --- | --- |
| first_touch | 1 | 0 | |
| last_touch | 0 | 1 | OC fallback |
| linear | 0.5 | 0.5 | |
| time_decay | 1/3 | 2/3 | (1/4) / (1/4 + 1/2) |
| u_shaped | 0.5 | 0.5 | no middle: 0.4 and 0.4 rescaled |
| w_shaped | 0.5 | 0.5 | LC unknown: 0.45 and 0.45, rescaled |
