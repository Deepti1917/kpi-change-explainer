# Project Decisions (Locked in Part 0)

1. **Nykaa Data Verification (Part 1)**
   - Verify **both** Beauty and Fashion rows against Nykaa's official investor presentations (record file name and page number for every figure).
   - Do not assume any reason for the Beauty `Orders × AOV` vs `GMV` gap until a source confirms it.

2. **App Flow & Custom KPIs**
   - Follow Section 9 in the Streamlit app: business selector, multi-select of **5–8 KPIs**, and two CSV uploads (Period A and Period B) plus a "Try sample data" button.
   - Build the custom YAML KPI loader later as a tested Python module, with no YAML upload UI in the app for now.

3. **KPI Breakdown Rules**
   - Use **LMDI** for `GMV`, `NSV`, `AOV`, and `Conversion Rate` (when values are strictly positive).
   - For percentage KPIs (`Discount %`, `Return Rate`, `Gross Margin %`, `Full-Price Share`, `Hero SKU Share`, `Returning Customer Share`, `Bundle Attachment Rate`), show **percentage-point change by segment** instead of forcing a waterfall.

4. **Confirmed KPI Availability & Formulas**
   - **Conversion Rate:** `Orders / Visits` — shown only when `visits` is present in the files.
   - **Marketing pressure:** Dropped from scope.
   - **AUTC:** Shown only if the uploaded file contains it.
   - **Hero SKU Share:** Net revenue of the top 3 SKUs in each period ÷ total Net Revenue in that period.
   - **Full-Price Share:** Units sold with `discount_amt = 0` ÷ all units sold.
   - **Returning Customer Share** (renamed from *Repeat Purchase Rate*): Unique returning customers ÷ all unique customers.
   - **Gross Margin:** Remove revenue for all returned items; remove COGS for returned items **except** `Damaged` returns (damaged COGS is treated as a loss).

5. **Bridge 6A Consistency**
   - Value `Returns` at **net price after discount** (`returned_units × p`), not `list_price`, so drivers reconcile exactly to `Net Revenue_B − Net Revenue_A`.
   - Split the `Price/Discount` effect into **List Price change** and **Discount change**.

6. **Unverified External Items**
   - Verify xAI Grok model names and pricing against xAI documentation in Part 5.
   - Do not add `autoPVM` to `requirements.txt` until verified on PyPI.

7. **Synthetic Sample Split**
   - Split the sample pair into **September (Period A)** vs **October (Period B)**, with all three planted scenarios clearly visible in October.
