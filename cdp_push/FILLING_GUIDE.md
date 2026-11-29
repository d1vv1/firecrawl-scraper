# How to fill in CDP_data.xlsx

This workbook carries company and executive-pay data into CDP (Allshares' data hub). A script reads it exactly as you fill it in, so the formats below matter.

## Before you start
- Fill in a copy of the template. Don't rename the sheets or the column headers, and don't add or reorder columns.
- Orange headers are required. Blue headers are optional: leave a cell empty if you don't know the value.
- Grey italic rows starting with EXAMPLE are samples. Delete them (the script ignores them anyway).
- Type plain values. Don't use formulas, merged cells or notes inside cells.
- Coded columns have dropdowns: country, sector, currency, exchange, units, basis, TRUE/FALSE and CDP role. The allowed values are on the Reference values sheet (and CDP roles for the role titles). Pick from the list where there is one.
- Each sheet has a source column. Put the report URL and page there, so every value can be checked.

## Sheet: Companies (one row per company)
- company_id: leave it empty, unless you know the company's CDP id.
- company_name: the company's legal name (e.g. Nestlé S.A., not NESTLE N or Nestle shares). Pay rows must use exactly this name.
- country_code: the country of incorporation as 2 upper-case letters (CH, DE, SE, GB).
- lei and isin: give at least one of them. CDP uses them to match the company. For several ISINs, separate them with ; (e.g. CH0038863350;US6410694060).
- business_id: the register number. Swiss companies: CHE-123.456.789. Belgian: 10 digits, no dots. Spanish: the CIF only. German companies: leave it empty.
- website: the domain only (example.com), without https:// or www.
- hq_city, exchange_primary (the exchange code from the dropdown, e.g. XSWX), ticker, sector (from the dropdown): fill them in if you have them.
- company_type: listed, private or other.
- source: where the identifiers come from (GLEIF, the exchange's site, the annual report).

## Sheet: Financials (optional, one row per company per year)
- company_name: the same name as on the Companies sheet.
- fiscal_year: e.g. 2025.
- currency: the currency the figures are in (EUR, CHF, SEK...).
- revenue_m and total_assets_m are in MILLIONS, e.g. 1234.5 means 1,234,500,000.
- employees: the headcount as a whole number.
- source: where the figures come from (report URL and page).

## Sheet: Ownership (one row per company per year)
- company_name: the same name as on the Companies sheet. year: e.g. 2025.
- controlling_owner: the type of the shareholder that holds 20% or more of the VOTES (not of the capital), picked from the dropdown: private_equity, venture_capital, family_founder (a family, founder or individual), foundation, state, corporate (another company), institutional (funds, pension funds), members (cooperative / mutual).
- If no one holds 20% of the votes, choose widely_held. If the report doesn't say, choose unknown.
- owner_name: who that shareholder is (e.g. Schindler family). voting_pct: its share of the votes, for the reviewer.
- has_pe_stake: TRUE if a private-equity firm holds any stake, FALSE if not. Leave it empty if you don't know.
- source: the shareholder section of the annual report (URL and page).

## Sheet: Pay (one row per executive per year, or one per group line)
- reporting_year: the fiscal year the pay is for (2025).
- company_name: EXACTLY as on the Companies sheet. A different spelling means the row is not loaded.
- role_title_internal: the title exactly as the report prints it (Group CEO, Chief Finance Officer, Member of the Executive Board).
- role_title_generic: LEAVE EMPTY. The script maps the printed title to CDP's standard roles with the same role mapping the pipeline uses. Only fill it in to override a wrong mapping, with a name from the CDP roles sheet (there is a dropdown).
- currency_code: the currency of the amounts as the report states it (CHF, EUR, €...). Don't convert.
- units: how the report's table prints the amounts: units, thousands or millions. Empty means units. Type the amounts exactly as printed: for "CHF 1,250 (in thousands)", type 1250 and set units to thousands.
- comp_base_salary is required and must be above 0. Leave a row out if the person had no salary in the year.
- comp_sti_actual: bonus paid for the year. comp_lti_actual: LTI vested in the year, as money (leave it empty if the report gives only a number of shares or an accounting expense). lti_grant_value: LTI granted in the year, as money. benefits_value_total and pension_contribution: as reported.
- comp_sti_target, comp_sti_max, comp_lti_target, comp_lti_max: type them as printed, and say what they are in the matching _basis column. pct_of_base (the default when empty) is a percent of base salary (100 = 100%). amount is a money amount (in the same units). pct_of_target, for maximums only, is 200 for 200% of target or 2 for 2x target. The script turns them all into a percent of base salary.
- is_aggregated: FALSE for one person, TRUE for a group line ("other members of the Executive Board").
- For a group line, set role_title_internal to MGMT, aggregate_headcount to the number of people, and aggregate_excludes to who is not in the group (e.g. CEO).
- months_in_position: only if the person served part of the year (e.g. 6).
- data_provenance: Public, or leave it empty.
- source: the report URL and page, so the reviewer can check the figures.
- Leave out board of directors / supervisory board members. Pay only covers executives.

## Checklist before sending
- Every company in Pay is on the Companies sheet, with exactly the same name.
- Every company has an LEI or an ISIN.
- Every company in Ownership and Financials is on the Companies sheet, with exactly the same name.
- The amounts are as printed, in the report's currency, with units set; the targets and maximums have their _basis set when they are not a percent of base salary.
- Every Pay row has a base salary and a currency.
- The EXAMPLE rows are deleted, and no sheets or headers are renamed.
- Save the file as .xlsx and send it.
