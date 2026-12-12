# Method and analytical contracts

## Scope and custody

The scope is awarding USDA Forest Service and prime contract types A/B/C/D on action dates from 2022-10-01 to 2024-09-30 inclusive. Funding agency, subawards, IDVs and non-contract awards are outside the measured population. A new projected Treasury download matched 77,367 publisher-counted actions. Each calendar year-month is assigned to a federal fiscal year and month independently of the reported fiscal year. Treasury's fiscal year begins October 1. [Fiscal calendar](https://uscode.house.gov/us/usc/t31/s1102/) · [Scope and manifest](../data/README.md)

The historical checkpoint spans four dates in FY2023 and five in FY2024. The new snapshot yielded 1,475 actions, 1,405 award keys, 273 PSCs, 1,103 positive, 92 negative, and 280 zero-value actions. The signed net was $253,608,259.60. All 1,475 source transaction keys and the ten fields compared with the earlier extract matched. The period comparison uses two full fiscal years. Nine dates establish selector and rollover parity. [Checkpoint rows](../results/finance.csv)

The acquisition has an official HTTPS origin check, bounded transfers, export poll and resume, integrity validation and a stable reported update marker before and after download. The private manifest records receipt timestamps, parameters and receiver SHA-256. The public manifest keeps the scope, relevant endpoint, hashes and timestamp while the private delivery retains the original bytes. [Source manifest](../data/manifest.json) · [Acquisition](../src/acquire.py)

## Model and quality

| Table | Key | Rule |
|---|---|---|
| Staging | `contract_transaction_unique_key` | The row receives verified source fields, an exact-cent amount and explicit recipient and parent quality states. A duplicate or invalid action key, amount, date or scope holds the analysis. |
| Transaction fact | Unique transaction key | Repeated award keys are valid. Award, recipient and PSC are properties of the action. |
| Date dimension | Action date | Full calendar through both years, with fiscal month and fiscal year. |
| Award dimension | Unique contract award key | The snapshot assigns an alias to each distinct award. Recipient and PSC can vary across actions. |
| Recipient dimension | Valid source UEI, plus unknown key | Format check is 12 uppercase letters or digits. Missing and invalid IDs enter an explicit unassigned bucket. Format does not verify legal status. |
| PSC dimension | Source code, plus unclassified code | Prefer the most frequent nonempty reported label. Use alphabetical order to break a tie and count conflicting labels. |
| Agency dimension | Awarding department and subagency | The approved export has one awarding agency pair. |

The stage-to-fact gate checks row counts, integrity of all foreign keys, gross positives and signed net after joins. 11,377 awards repeat across actions. All 77,367 action rows have a structurally valid recipient UEI. 45 actions lack a parent UEI and three PSCs have multiple nonempty descriptions. The private lookups map snapshot aliases to the source identifiers for trace-back. [Schema](../sql/schema.sql) · [Model](../sql/model.sql) · [Quality counts](../results/assurance.json)

## Measures

| Measure | Contract |
|---|---|
| Gross positive | Sum `federal_action_obligation` for amounts above zero. |
| Absolute deobligations | Sum the magnitudes of amounts below zero. |
| Signed net | Sum all signed action amounts. Equivalently, gross positive minus absolute deobligations. |
| Zero-value actions | Count as transactions and in applicable distinct award and recipient counts. They contribute zero to monetary amounts. |
| Distinct awards and recipients | Exact counts in the current slice. An award may appear in several months, signs or categories. Summing monthly distinct counts repeats it. The recipient count excludes the unassigned bucket. |
| Negative action frequency | Count negative actions divided by all selected actions. |
| Adjustment-to-positive ratio | Absolute deobligations divided by gross positive. Undefined when the denominator is zero. The value can exceed 100% when a slice contains reversals of obligations recorded outside that slice. |
| Top-k positive share | Top k identified recipient positive totals divided by the full positive base. Ties are ordered by snapshot alias. The unassigned positive share remains in the denominator. |
| HHI | 10,000 × sum of squared shares of positive amounts among identified recipients. Display a dash when identified positive obligations are zero. HHI here describes spending commitment concentration within the cohort. |

The financial truth source is signed integer USD cents, parsed from text. Nonzero fractional cents are rejected. A separate Python pass opens the source ZIP again, uses `Decimal` and independently resolves period, direction and group attributes. It compares 64,609 slices across total, year, month, award, recipient, PSC and checkpoint. SQL controls ranks and cumulative shares with explicit window frames. Python only rounds ratios for presentation. [Financial queries](../sql/finance.sql) · [Rank query](../sql/concentration.sql) · [Separate control](../src/controls.py)

USAspending transaction count and spending-over-time responses used identical filters and transaction semantics. The 32 comparisons include counts for the full extract and checkpoint, net over 24 calendar months and both fiscal years, and checkpoint fiscal-year nets and roll-ups. All residuals were zero. These are same-publisher controls with shared upstream inputs. [Control export](../results/reconciliation.csv) · [Endpoint index](https://api.usaspending.gov/docs/endpoints)

## Decision rules and sensitivity

For a given PSC, the lower leading-recipient share divides the largest identified positive amount by total positive obligations. The upper share adds all unidentified positive obligations to that largest numerator. These are conservative allocation bounds. A missing-identity share can send a category to identity verification when only the upper scenario crosses the review threshold. In the issued data the positive recipient universe is fully populated at the structural-format level, so these two bounds coincide.

| Review | Illustrative threshold | Action |
|---|---|---|
| Sourcing review | Gross positives ≥ $1m and leading-recipient lower share ≥ 40% | Ask the procurement lead to validate category boundaries, active agreements and alternatives. |
| Stricter sourcing screen | Gross positives ≥ $2m and leading-recipient lower share ≥ 50% | Use the smaller list to plan the first round. Compare scenarios when a category policy would change. |
| Establish identity first | Gross meets the amount test and only the upper share meets the share threshold | Request verified recipient mapping before a concentration-based action. |
| Adjustment trace-back | Absolute deobligations ≥ $1m and adjustment-to-positive ratio ≥ 25%, or the positive base is zero and the absolute threshold is met | Ask financial operations to reconcile award and modification records. Keep high absolute adjustments visible even when overall positives are much larger. |

The figures describe recorded obligation movements. Risk of default, market competition, outlays, current open balances and realized business impact require separate evidence. The two years show recurring high September activity within the sample. Broader seasonality and the cause of fiscal-year changes require more periods or process evidence. [Review policy](../config/study.json) · [Category results](../results/category_review.csv)

### Parent sensitivity

The baseline groups actions by recipient UEI. A sensitivity scenario uses a parent label only when the recipient has one structurally valid observed parent and all of its actions supply a valid parent. Ambiguous or incomplete recipients remain at legal-recipient grain. Group labels have distinct namespaces. 508 recipients with multiple observed parents account for $1,593,134,403.93 in positive obligations. Comparing legal-recipient and proxy groups shifts overall top-10 share from 16.915815% to 16.947069% and HHI from 51.927046 to 52.026643. Unresolved identity remains material despite this small proxy movement. No dated ownership relationship was verified. [Parent scenario SQL](../sql/parent_sensitivity.sql) · [Assurance export](../results/assurance.json)

## Dashboard grain

The browser reads month × recipient alias × PSC cells with counts and amounts by sign. Per-sign alias sets preserve exact distinct-award counts across filter combinations. Fiscal-year, month, recipient, PSC and direction filters reaggregate the same cells. The single awarding agency is fixed. Month granularity supports the full-year comparison and limits the public detail. The award table filters the fixed top-15 award cohort by the same dimensions and retains rows with a matching negative action. A ranked adjustment segment follows the selection. Publisher controls cover matching periods at the publisher's cohort definition. Entity, category and direction selections display full fiscal-year controls for context. [Dashboard SQL](../sql/dashboard.sql) · [Award detail SQL](../sql/dashboard_awards.sql) · [Public number verifier](../src/verify.py)
