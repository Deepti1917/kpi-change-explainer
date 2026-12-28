# Nykaa Quarterly Data Sources & Verification Log

All figures in `nykaa_quarterly.csv` come from **public secondary coverage citing Nykaa (FSN E-Commerce Ventures Ltd.) Investor Presentations**. Exact PDF slide/page numbers are **not yet confirmed** because the raw PDFs could not be opened directly here.

> [!IMPORTANT]
> To complete 100% primary-source verification, download these three Investor Presentations from https://www.nykaa.com/investor-relations/lp (also filed on NSE/BSE):
> 1. **Q1 FY26 Investor Presentation** (quarter ended June 30, 2025)
> 2. **Q2 FY26 Investor Presentation** (quarter ended September 30, 2025)
> 3. **Q2 FY27 Investor Presentation** (quarter ended September 30, 2026)

## Row-by-Row Status

| Vertical | Period | Verified from web sources | Missing / Needs PDF Check |
| :--- | :--- | :--- | :--- |
| Beauty | Q1_FY26 | GMV `3208`, NSV `1834`, Visits `411`, Orders `14.5`, AOV `2009`, EBITDA % `9.0` (Nykaa / Finology / Business Standard) | Confirm PDF page number & footnote explaining why `14.5 × 2009 = ₹2,913.05 cr` vs `₹3,208 cr` GMV (-9.2%) |
| Fashion | Q1_FY26 | GMV `964`, NSV `294`, Visits `165`, **Orders `2.0`** (corrected from draft `2.1`), AOV `4504`, EBITDA % `-6.2` (Finology / AlphaStreet) | Confirm PDF page number & footnote explaining why `2.0 × 4504 = ₹900.80 cr` vs `₹964 cr` GMV (-6.6%) |
| Beauty | Q2_FY26 | GMV `3551` (BeautyMatter), NSV `1981` (StockScans), AOV `2049` (ICICI Direct), EBITDA % `9.0` (StockScans) | Fill exact `visits_mn` and `orders_mn` from PDF; confirm page numbers |
| Fashion | Q2_FY26 | GMV `1180`, NSV `346`, Visits `191` (Nykaa / StockScans), AOV `4651` (ICICI Direct), EBITDA % `-3.5` (StockScans) | Fill exact `orders_mn` from PDF; confirm page numbers |
| Beauty | Q2_FY27 | GMV `4454`, NSV `2536` (Kotak Neo / Investing.com / Pexeta), AOV `2149` (Finology), EBITDA % `10.5` (Investing.com) | Fill exact quarterly `visits_mn` (do **not** substitute MAUV `54.1 mn`) and `orders_mn` from PDF; confirm page numbers |
| Fashion | Q2_FY27 | GMV `1674`, NSV `509` (Pexeta), Visits `239`, Orders `3.3`, AOV `4378` (Finology), EBITDA % `0.2` (Pexeta / Investing.com) | Confirm PDF page number & footnote explaining why `3.3 × 4378 = ₹1,444.74 cr` vs `₹1,674 cr` GMV (-13.7%) |

## Open Data Question: `Orders × AOV` vs `GMV` Gap
In every row where both `orders_mn` and `aov_inr` are present, `orders_mn × aov_inr` is lower than reported segment `GMV` (by 6.6% to 13.7%). Per Nykaa's glossary, `AOV = GMV across websites, mobile apps, and physical stores ÷ total orders considered for such GMV`. **No explanation is assumed** until confirmed directly from the slide footnotes in the investor presentations.
