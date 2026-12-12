# Native Power BI report

Open [Procurement Exposure.pbip](../powerbi/Procurement%20Exposure.pbip) in Microsoft Power BI Desktop on Windows, retaining both adjacent project folders. The owner reported Desktop x64 2.160.1233.0. The project is self-contained; Power Query decodes a gzip/base64 copy of `results/dashboard.json` embedded in `Release Snapshot`. No source CSV path, external service or sign-in is required for the imported snapshot. If the data cache is missing, choose **Home → Refresh**. The report is a frozen-release view; refreshing rebuilds the same snapshot, not a live USAspending download. Local `.pbi` caches and the binary PBIX are intentionally outside the public source release.

## Model and measures

The semantic model has nine tables, 13 relationships and 21 DAX measures. Calendar, Recipient, Product Service and Direction filter Obligation Fact, Award Membership and Award Shortlist; Calendar also filters Publisher Control. KPI Measures is a disconnected measures table. Monthly aggregated signed cells retain action counts and exact integer cents; award membership retains alias sets for distinct awards. The award trace-back is a fixed shortlist of 15 awards, not a dynamic top 15 across all possible slices. Measures convert cents to currency and compute distinct counts, positive-base concentration, cumulative shares, HHI, fiscal changes and matched-scope residuals. The [DAX definitions](../powerbi/Procurement%20Exposure.SemanticModel/definition/tables/KPI%20Measures.tmdl) and [relationships](../powerbi/Procurement%20Exposure.SemanticModel/definition/relationships.tmdl) are inspectable source files.

Gross positive obligations minus absolute deobligations equals net obligations. HHI uses identified positive recipients. Fiscal change is blank if both years do not share selected fiscal months. Publisher residual is blank if PSC, recipient or direction selections invalidate the published comparison scope. Snapshot-specific aliases reduce direct disclosure but do not guarantee anonymity. See [data terms](../data/README.md).

## Desktop checks

| Selection | Expected control |
|---|---|
| All | 77,367 actions; 54,693 awards; 8,974 identified recipients; $7,438,846,350.79 gross; $324,223,137.54 reductions; $7,114,623,213.25 net |
| FY2024 | 41,090 actions; 31,754 awards; 6,915 recipients; $3,837,647,797.39 net |
| PSC 6850, both years | 90 actions; 17 awards; 3 recipients; 99.94% leading share; HHI 9,988.79 |
| PSC R707, both years | $6.60M reductions; 87.43% reduction-to-positive ratio; signed residual $0.00; publisher residual blank |

Use Ctrl+click on Reset filters in Desktop editing mode. All four states were observed in owner screenshots of the earlier working native version, including cross-page PSC filter synchronization. The polished version was opened and populated on all three pages, and its full-scope displayed totals agreed. The refined recipient ranking contains a visual-level positive-obligation filter; its filtered rendering and independent PBIX reopen have not yet been evidenced. A saved PBIX exists in the private owner package and passed ZIP integrity checks. Its binary DataModel has not been fully audited independently. All 53 saved PBIX report visual definitions and other report-definition JSON match the saved PBIP semantically. The TMDL definitions match the polished source byte-for-byte. Not all DAX and UI interactions have been exhaustively tested.

## Actual Desktop captures

These are crops of the owner-supplied polished-version screenshots, with editing chrome removed; display numbers retain the owner's regional formatting. They are not regenerated mockups.

- [Financial overview](../figures/powerbi/financial-overview.png)
- [Supplier & category concentration](../figures/powerbi/supplier-concentration.png)
- [Adjustments & reconciliation](../figures/powerbi/adjustments-reconciliation.png)

For the separately retained web version, see [reproduction](reproduction.md). No Excel workbook is included.
