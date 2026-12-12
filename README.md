**English** | [Українська](README.uk.md)

# Procurement Exposure & Obligation Reconciliation

**Forest Service net contract obligations rose 17.11% in FY2024. The top 10 recipients' share of positive obligations rose from 14.40% to 20.98%.** The portfolio-wide figures mask a sharper category decision. In PSC 6850, a single recipient accounted for 99.94% of $253.81 million in positive obligations. This makes 6850 a candidate for a sourcing review. [Financial ledger](results/finance.csv) · [Recipient ranks](results/recipient_ranks.csv) · [Category screen](results/category_review.csv)

![Financial overview with a monthly trend, obligation waterfall and two-year comparison](figures/financial-overview.png)

## Decision context

This independent portfolio case supports a hypothetical procurement analytics manager. The manager chooses categories for sourcing review, traces significant deobligations to award actions, and decides when recipient evidence needs another check.

The frozen USAspending export covers **77,367 USDA Forest Service prime contract actions** on **October 1, 2022 through September 30, 2024**, inclusive. It contains 54,693 distinct awards, 8,974 structurally valid recipient IDs and 903 PSCs. Each action is a signed movement in obligations, which record commitments. Outlays, remaining balances and supplier performance require separate evidence. [Source and scope](data/README.md)

## Key results

Across both years, $7,438,846,350.79 in gross positive obligations less $324,223,137.54 in deobligations yields **$7,114,623,213.25 net**. The top 10 recipients accounted for 16.92% of the full positive base.

| Metric | FY2023 | FY2024 |
|---|---:|---:|
| Gross positive | $3,385,261,260.71 | $4,053,585,090.08 |
| Deobligations | $108,285,844.85 | $215,937,292.69 |
| Net obligations | $3,276,975,415.86 | $3,837,647,797.39 |
| Actions | 36,277 | 41,090 |
| Top 10 share | 14.40% | 20.98% |

- **Calendar context.** September accounted for 24.20% of FY2023 net and 25.58% of FY2024 net. The nine-day control across October 1 matched the earlier 1,475 actions and $253,608,259.60 net. Use the full years for annual comparisons and the nine days for the calendar boundary check. [Financial ledger](results/finance.csv)
- **Category concentration.** Prioritize PSC 6850 for a review of supplier alternatives and category definitions. PSC F003 had $2.99 billion in positive obligations and a 3.59% leading-recipient share. Review its $115.96 million in deobligations as a separate financial-control question. [Category screen](results/category_review.csv)
- **Adjustment trace-back.** PSC R707 had $6.60 million in deobligations, or 87.43% of its positive base. Compare the original and adjusting actions for the flagged awards to establish timing and purpose. The largest award-level adjustment group, A-22827, had $31.76 million in deobligations across three negative actions. [Category screen](results/category_review.csv) · [Award shortlist](results/adjustment_awards.csv)
- **Identity sensitivity.** 508 recipients had multiple observed parent identifiers. Their actions account for 21.42% of total positive obligations. Keep the decision at the legal-recipient level until a dated ownership mapping is available. [Assurance](results/assurance.json)

The illustrative sourcing screen flags 122 PSCs at **$1 million** of positive obligations and a **40%** leading-recipient share. At **$2 million and 50%**, 67 remain. Use the stricter list to prioritize an initial review. These thresholds are analytical scenarios. [Method and review rules](docs/methodology.md)

## Interactive report

The local web dashboard offers three views over the same checked aggregates. Filter by fiscal year, action month range, recipient, PSC and transaction direction. Select a recipient or PSC in the results to drill into its activity, and use **Reset filters** to restore the full cohort. The award detail covers a fixed shortlist of 15 awards with the largest absolute deobligations in the original extract.

[Supplier and category preview](figures/supplier-concentration.png) · [Adjustments and reconciliation preview](figures/adjustments-reconciliation.png)

## Native Power BI report

In addition to the browser dashboard, the project includes a three-page Power BI Desktop source report (PBIP/PBIR/TMDL) with nine tables, 13 relationships and 21 DAX measures. Power Query loads the same embedded aggregate snapshot. Desktop opening, refresh, full-scope figures and targeted FY2024/PSC filters were demonstrated; the polished revision was reopened and populated. [Open and verify the report](docs/powerbi.md) · [DAX source](powerbi/Procurement%20Exposure.SemanticModel/definition/tables/KPI%20Measures.tmdl)

![Actual Power BI Desktop financial overview](figures/powerbi/financial-overview.png)

[Power BI concentration](figures/powerbi/supplier-concentration.png) · [Power BI reconciliation](figures/powerbi/adjustments-reconciliation.png). The binary PBIX is retained privately; remaining native verification limits are documented in the guide.

## Method and assurance

Python acquires and verifies an official projected export. SQLite enforces transaction grain and many-to-one dimensional joins, and uses integer cents for the obligation bridge and windowed recipient rankings. An independent Decimal calculation from the raw CSV reconciles 64,609 slices. All 32 matched publisher comparisons have zero residual. The Treasury controls share a publisher and upstream reporting systems with the export.

Concentration uses gross positive obligations. HHI is calculated on identified recipients' positive shares. Parent grouping is a sensitivity scenario based on snapshot observations. The dashboard uses monthly aggregates with snapshot-specific aliases. A later publisher extraction can reflect revisions. The analysis supports review priorities within the defined agency and periods. [Methodology](docs/methodology.md) · [Control comparisons](results/reconciliation.csv)

## Run and reproduce

The stack uses Python 3.12+ with SQLite 3.37+, standard-library Python, SQL and browser-native JavaScript. Run the commands from the repository root in a fresh Python environment.

```sh
python -m pip install -r requirements.txt
python -m pip check
python -m unittest discover -s tests -v
python -m src.verify
python -m http.server 8000 --bind 127.0.0.1
```

Open the local dashboard while the server is running. These commands work with the public package alone. Use the separately held frozen snapshot for an exact analytical replay. A new USAspending download supports a fresh analysis at the latest available vintage. [Local dashboard](http://127.0.0.1:8000/dashboard/) · [Reproduction commands and reproducibility levels](docs/reproduction.md)

This is an independent portfolio analysis developed with AI assistance. Original code is available under the [MIT License](LICENSE). Data and third-party materials retain their own terms. [Data and asset terms](data/README.md)
