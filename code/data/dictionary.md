# Data dictionary (supplied corpus)

| Source | Key fields | Meaning / relationship |
| --- | --- | --- |
| `marketing_requests.csv` | `case_id` (PK), `campaign_id`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `outcome_value_usd`, `incentive_cost_usd`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`, `question` | One scored decision. `objective` is one of `cost_per_outcome`, `net_value`, `max_confirmed_outcomes`. `as_of` is the hard evidence cutoff; `budget_usd` is the money available for this decision only. |
| `campaign_briefs/<brand>.md` | `campaign_id`, objective text, qualifying outcome, total budget, testing allowance, deadline | Shared brief for all requests of a campaign. Used for objective phrasing and success-criteria wording in rationales and traces; never overrides request fields. |
| `case_scopes.scope_id` (PK) | `case_id`, `country`, `region`, `audience`, `platform`, `channel`, `device`, `os`, `language`, `age_band`, `eligible`, `max_spend_usd` | Delivery scope. Client scopes (`case_id` set) carry `eligible` and a spend cap; peer scopes (`case_id` null) are competitor benchmark placements and are never fundable. |
| `ads.ad_id` (PK) | `campaign_id`, `ad_copy`, `cta`, `media_path`, `ad_source`, `brand` | Ad variant catalog. `ad_source='campaign'` are client ads; `'peer'` ads belong to competitor brands and are benchmark-only. `media_path` resolves under `dataset/`. |
| `delivery_report.delivery_id` (PK) | `scope_id`, `ad_id`, `delivery_date`, `impressions`, `clicks`, `interactions`, `video_starts`, `spend_usd` | Delivery segment. Join to the catalog on `ad_id`, to scopes on `scope_id`, and to every report table on `delivery_id`. `delivery_date <= as_of` is mandatory. |
| `outcome_reports.report_id` (PK) | `delivery_id`, `event`, `stage`, `count`, `reported_on`, `settles_on`, `measurement_definition` | Funnel/outcome snapshots per delivery and event. A row with `count` is a settled measurement; a row with `settles_on` and null `count` is pending and must never be read as zero. Latest `reported_on <= as_of` wins per (delivery, event). |
| `secondary_reports.report_id` (PK) | `delivery_id`, `metric`, `numerator`, `denominator`, `window_days`, `reported_on`, `settles_on` | Secondary metric counts. Settled rows carry numerator/denominator; pending rows carry null numerator plus `settles_on`. Rate = numerator/denominator * 100. |
| `ad_limits.limit_id` (PK) | `scope_id`, `ad_id`, `max_spend_usd`, `remaining_capacity`, `effective_on`, `reported_on`, `reason` | Ad-specific spend/fulfillment cap per (scope, ad). Only rows with `effective_on <= as_of` and `reported_on <= as_of` apply. When `max_spend_usd` is null, `remaining_capacity` bounds additional units and is converted to a media cap via observed cost per outcome. |
| `ab_tests` | `comparison_id`, `arm_id`, `delivery_id`, `assignment_method`, `changed_element`, `held_fixed`, `reported_on` | Completed comparison designs plus the deliveries assigned to each arm. A comparison is visible only when `reported_on <= as_of`; arms are pooled across their deliveries. |
| `video_segment_metrics.segment_report_id` (PK) | `delivery_id`, `segment_start_ms`, `segment_end_ms`, `playbacks_at_start`, `playbacks_at_end`, `cta_clicks`, `reported_on` | Timestamp-window engagement for selected video deliveries. Timestamps are measured from the start of the linked original video. |
| `media/` | image/video files | Creative assets referenced by `ads.media_path`. Existence, kind, and video duration are verified with the filesystem/ffprobe before any creative claim is made. |

## Missing/pending/zero conventions

* JSON `null` — pending or unreported value (e.g., a report whose `settles_on` is after the cutoff).
* JSON `0` — measured zero (e.g., settled secondary numerator of 0).
* `[]` — no entries for a column.
* Missing rows are never treated as measured zeros; pairs without visible evidence are either excluded from metrics or reported with status `unavailable`.
