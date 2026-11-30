# Output checks: hard_red_rerun_datapoints.csv

216 companies, 5792 filled values checked (2026-11-30, `python -m extractor.output_checks`). A check that doesn't apply is n/a and doesn't count; quotes are looked up again in the cached source documents.

| Status | Values |
|---|---|
| Pass | 5552 (96%) |
| Review | 116 (2%) |
| Fail | 13 (0%) |
| Fail (hard) | 111 (2%) |

## By category

| Category | Values | Pass | Review | Fail | Fail (hard) |
|---|---|---|---|---|---|
| Identity | 1422 | 1419 | 0 | 0 | 3 |
| Listing and market | 1185 | 1175 | 0 | 0 | 10 |
| Sector | 403 | 398 | 0 | 0 | 5 |
| Reporting basis | 639 | 636 | 0 | 0 | 3 |
| Financials | 654 | 567 | 60 | 0 | 27 |
| Workforce | 192 | 157 | 27 | 0 | 8 |
| Ownership and control | 1076 | 1030 | 0 | 0 | 46 |
| Segment and geography | 221 | 170 | 29 | 13 | 9 |

## By check

| Check | What it checks | Hard | Ran | Pass | Fail | n/a | Most common failure |
|---|---|---|---|---|---|---|---|
| CORE-01 | Locator present (PDF links open at a page) | yes | 5792 | 5790 | 2 | 0 | PDF link without #page= |
| CORE-02 | Value can be read off its quote | yes | 1368 | 1325 | 43 | 4424 | N not in the quote |
| CORE-03 | Quote is in the cached source, on the linked page | yes | 2113 | 2047 | 66 | 3679 | quote not in the source text |
| CORE-04 | Period end present (dated fields only) |  | 1931 | 1850 | 81 | 3861 | no period_end |
| CORE-05 | Type matches (number, date, breakdown) |  | 5792 | 5790 | 2 | 0 | period_end 'N October N' is not a date |
| COD-01 | Value in its code list or closed set | yes | 1619 | 1617 | 2 | 4173 | 'Frankfurt' matches no ISO N exchange |
| COD-02 | Classification scheme named |  | 199 | 199 | 0 | 5593 |  |
| COD-03 | Identifier check digits (LEI, ISIN) | yes | 429 | 428 | 1 | 5363 | no ISIN |
| COD-06 | Dates are valid | yes | 333 | 333 | 0 | 5459 |  |
| NUM-01 | Money has an ISO 4217 currency | yes | 489 | 488 | 1 | 5303 | unit '' is not ISO N |
| NUM-02 | Printed figure and unit recorded |  | 310 | 310 | 0 | 5482 |  |
| NUM-04 | Magnitude in a plausible range |  | 846 | 836 | 10 | 4946 | N outside Ne+N |
| NUM-05 | Counts are whole numbers | yes | 264 | 264 | 0 | 5528 |  |
| NUM-06 | Percentages in range | yes | 175 | 175 | 0 | 5617 |  |
| NUM-07 | Holdings add up to 100% or less | yes | 175 | 171 | 4 | 5617 | holdings add up to N% |
| NUM-08 | Breakdown adds up to the company total (5%) |  | 194 | 154 | 40 | 5598 | adds up to N vs N (N% apart) |
| NUM-09 | LTI says what it measures (granted, vested, expensed) |  | 0 | 0 | 0 | 5792 |  |
| NUM-11 | STI paid not above its maximum |  | 0 | 0 | 0 | 5792 |  |
| NUM-12 | A role's amounts share currency and period |  | 0 | 0 | 0 | 5792 |  |
| NUM-13 | FTE not above headcount |  | 50 | 47 | 3 | 5742 | FTE N above headcount N |
| DER-03 | Derived value recalculates | yes | 0 | 0 | 0 | 5792 |  |
| DER-06 | Derived value shows its formula |  | 329 | 329 | 0 | 5463 |  |
| XF-01 | Parts not above the stated total (2%) | yes | 0 | 0 | 0 | 5792 |  |
| XF-02 | Total equals its parts (2%) |  | 0 | 0 | 0 | 5792 |  |

## Fill rate

Company fields: 5792 of 8856 filled (65%). Blank values are not checked above.

| Field | Filled | Of |
|---|---|---|
| pension_type | 0 | 216 |
| benefits | 0 | 216 |
| shareholding_requirement | 0 | 216 |
| cik | 11 | 216 |
| staff_by_segment | 23 | 216 |
| staff_by_country | 51 | 216 |
| revenue_by_country | 69 | 216 |
| market_cap_band | 70 | 216 |
| revenue_by_segment | 78 | 216 |
| share_price | 79 | 216 |
| fte | 93 | 216 |
| headcount | 99 | 216 |
| exchange_segment | 129 | 216 |
| other_names | 130 | 216 |
| ebitda | 134 | 216 |
| revenue | 138 | 216 |
| total_assets | 138 | 216 |
| fiscal_year | 138 | 216 |
| controlling_owner_name | 144 | 216 |
| fiscal_year_end | 163 | 216 |
| reporting_currency | 164 | 216 |
| shares_outstanding | 165 | 216 |
| listing_date | 170 | 216 |
| pe_stake_5pct | 171 | 216 |
| accounting_basis | 174 | 216 |
| largest_holders | 175 | 216 |
| ticker | 187 | 216 |
| controlling_owner | 187 | 216 |
| ownership_type | 187 | 216 |
| sector_code | 199 | 216 |
| website | 203 | 216 |
| isin | 204 | 216 |
| sub_sector | 204 | 216 |
| exchange | 212 | 216 |
| ultimate_parent | 212 | 216 |
| listing_status | 213 | 216 |
| lei | 214 | 216 |
| legal_name | 216 | 216 |
| business_id | 216 | 216 |
| country_code | 216 | 216 |
| head_office_city | 216 | 216 |

## Failed values (124)

| Company | Field | Role | Value | Status | Why |
|---|---|---|---|---|---|
| T0255 | share_price |  | 0.135 | Fail (hard) | CORE-02: 0.135 not in the quote |
| T0443 | share_price |  | 4.14 | Fail (hard) | CORE-03: quote not in the source text |
| abb-ltd | staff_by_segment |  | Electrification: 53400; Motion | Fail | NUM-08: adds up to 103,900 vs 111,900 (7.1% apart) |
| aiq-limited | fte |  | 7 | Fail (hard) | CORE-03: quote not in the source text |
| alina-holdings-plc | largest_holders |  | Vidacos Nominees Limited 44.22 | Fail (hard) | NUM-07: holdings add up to 107.27% |
| amadeus-it-group-s-a | revenue_by_country |  | EMEA: 3299.6; Asia & Pacific:  | Fail | NUM-08: adds up to 8,301,000,000 vs 6,517,000,000 (27.4% apart) |
| asia-strategic-holdings-limited | sub_sector |  | The principal activities of th | Fail (hard) | CORE-03: quote not in the source text |
| athens-medical-c-s-a | listing_date |  | 1991 | Fail (hard) | CORE-02: not in the quote: 1991 |
| baywa-ag-na-o-n | controlling_owner |  | corporate | Fail (hard) | CORE-03: quote not in the source text |
| baywa-ag-na-o-n | controlling_owner_name |  | Bayerische Raiffeisen-Beteilig | Fail (hard) | CORE-03: quote not in the source text |
| baywa-ag-na-o-n | largest_holders |  | Bayerische Raiffeisen-Beteilig | Fail (hard) | CORE-03: quote not in the source text |
| baywa-ag-na-o-n | ownership_type |  | subsidiary | Fail (hard) | CORE-03: quote not in the source text |
| baywa-ag-na-o-n | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| baywa-ag-vink-na-o-n | controlling_owner_name |  | Bayerische Raiffeisen-Beteilig | Fail (hard) | CORE-02: not in the quote: aktiengesellschaft |
| belimo-holding-ag | sub_sector |  | Belimo is a global market lead | Fail (hard) | CORE-03: quote not in the source text |
| belysse-group | headcount |  | 958 | Fail (hard) | CORE-03: quote not in the source text |
| branicks-group-ag | controlling_owner_name |  | Deutsche Immobilien Chancen-Gr | Fail (hard) | CORE-02: not in the quote: gruppe |
| bvz-holding-ag | shares_outstanding |  | 197278 | Fail (hard) | CORE-03: quote not in the source text; CORE-04: no period_end |
| chill-brands-group-plc | share_price |  | 0.01575 | Fail (hard) | CORE-02: 1.575 not in the quote |
| cie-bois-sauvage | revenue_by_country |  | Belgique: 54618; France: 21158 | Fail (hard) | CORE-03: quote not in the source text |
| cie-bois-sauvage | revenue_by_segment |  | Chocolat: 304886; Industrie et | Fail (hard) | CORE-03: quote not in the source text; NUM-08: adds up to 305,120,000 vs 323,819,000 (5.8% apart) |
| cie-bois-sauvage | sub_sector |  | Compagnie du Bois Sauvage est  | Fail (hard) | CORE-03: quote not in the source text |
| cir | controlling_owner_name |  | F.lli De Benedetti S.p.A | Fail (hard) | CORE-02: not in the quote: lli de benedetti |
| clinica-baviera-s-a | ebitda |  | 84535000 | Fail (hard) | CORE-03: quote not in the source text |
| colonial-sfl-socimi-s-a | share_price |  | 5.085 | Fail (hard) | CORE-02: 5.085 not in the quote; CORE-03: quote not in the source text |
| colonial-sfl-socimi-s-a | staff_by_country |  | Spain: 158; France: 68 | Fail (hard) | CORE-03: quote not in the source text |
| cox-infrastructure-group-s-a | staff_by_segment |  | Management 1: 12; Management 2 | Fail (hard) | CORE-03: quote not in the source text |
| crediabank-s-a | other_names |  | Attica Bank S.A. | Fail (hard) | CORE-02: not in the quote: attica |
| cykel-ai-plc | largest_holders |  | Charitable Impact Foundation ( | Fail (hard) | CORE-03: quote not in the source text |
| cykel-ai-plc | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| cykel-ai-plc | total_assets |  | 1537768 | Fail (hard) | CORE-03: quote not in the source text |
| defence-holdings-plc | total_assets |  | 3265000 | Fail (hard) | CORE-03: quote not in the source text |
| dt-konsum-real-estae-ag-4e32eb34 | exchange |  | Frankfurt | Fail (hard) | COD-01: 'Frankfurt' matches no ISO 10383 exchange |
| east-star-resources-plc | fte |  | 13 | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| erste-group-bank-ag | listing_date |  | 1997-12-04 | Fail (hard) | CORE-02: not in the quote: 1997 |
| euronext-athens-holding-s-a | controlling_owner_name |  | EURONEXT NV | Fail (hard) | CORE-02: not in the quote: nv |
| euronext-athens-holding-s-a | ebitda |  | 42213000 | Fail (hard) | CORE-02: 42213 not in the quote |
| evs | ebitda |  | 43342000 | Fail (hard) | CORE-02: 43.342 not in the quote |
| exor-nv | other_names |  | IFI; IFIL | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| first-tin-plc-9086dd77 | total_assets |  | 45589013 | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| flexopack-societe-anonyme-commercial-and-industrial-plastics-company | ebitda |  | 25861000 | Fail (hard) | CORE-02: 25.861 not in the quote |
| fortec-elektro-b45e5cd6 | controlling_owner_name |  | JotWe GmbH and FloJulCosMar Gm | Fail (hard) | CORE-02: not in the quote: and |
| fortec-elektro-b45e5cd6 | largest_holders |  | JotWe GmbH and FloJulCosMar Gm | Fail (hard) | CORE-03: quote not in the source text |
| fortec-elektro-b45e5cd6 | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| futebol-clube-do-porto-futebol-sad | ebitda |  | 61844000 | Fail (hard) | CORE-02: 61844 not in the quote |
| futebol-clube-do-porto-futebol-sad | exchange_segment |  | Main Market | Fail (hard) | CORE-02: not in the quote: main market |
| gabetti-property-solutions | controlling_owner |  | corporate | Fail (hard) | CORE-03: quote not in the source text |
| gabetti-property-solutions | controlling_owner_name |  | Marcegaglia Investments S.r.l. | Fail (hard) | CORE-03: quote not in the source text |
| gabetti-property-solutions | largest_holders |  | Marcegaglia Investments S.r.l. | Fail (hard) | CORE-03: quote not in the source text |
| gabetti-property-solutions | ownership_type |  | subsidiary | Fail (hard) | CORE-03: quote not in the source text |
| gabetti-property-solutions | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| gabetti-property-solutions | revenue |  | 300000000 | Fail (hard) | CORE-01: PDF link without #page=; CORE-02: no quote in the note; CORE-04: no period_end |
| gabetti-property-solutions | total_assets |  | 190000000 | Fail (hard) | CORE-01: PDF link without #page=; CORE-02: no quote in the note; CORE-04: no period_end |
| gbl | staff_by_segment |  | GBL: 83; Imerys: 12392; Affide | Fail | CORE-04: no period_end |
| gem-resources-plc-cf7e06ac | ebitda |  | -899000 | Fail (hard) | CORE-02: -899 not in the quote |
| general-commercial-industrial-s-a | reporting_currency |  | EUR | Fail (hard) | CORE-03: quote not in the source text |
| grupo-media-capital-sgps-s-a | exchange_segment |  | Main Market | Fail (hard) | CORE-02: not in the quote: main market |
| grupo-media-capital-sgps-s-a | fte |  | 1139 | Fail (hard) | CORE-03: quote not in the source text |
| hawick-data-nv | controlling_owner |  | corporate | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| hawick-data-nv | controlling_owner_name |  | Value8 NV | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| hawick-data-nv | largest_holders |  | Value8 NV 55%; P.P.F. de Vries | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote; NUM-07: holdings add up to 105% |
| hawick-data-nv | ownership_type |  | subsidiary | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| hawick-data-nv | pe_stake_5pct |  | no | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| heineken-holding | sub_sector |  | Heineken Holding N.V. acts as  | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| hemogenyx-pharmaceuticals-plc-ff627795 | fte |  | 16 | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| ibersol-s-g-p-s-s-a | revenue_by_country |  | Portugal: 271729629; Angola: 1 | Fail (hard) | CORE-03: quote not in the source text |
| igd-immobiliare-grande-distribuzione-siiq | staff_by_country |  | Italy: 146; Romania: 23 | Fail (hard) | CORE-03: quote not in the source text |
| ilyda-sa | fiscal_year_end |  | 2025-12-31 | Fail (hard) | CORE-03: quote not in the source text |
| immo-moury | controlling_owner |  | corporate | Fail (hard) | CORE-03: quote not in the source text |
| immo-moury | controlling_owner_name |  | G4 FINANCE SRL | Fail (hard) | CORE-02: not in the quote: srl; CORE-03: quote not in the source text |
| immo-moury | largest_holders |  | G4 FINANCE 50.01%; SARI DEVELO | Fail (hard) | CORE-03: quote not in the source text |
| immo-moury | ownership_type |  | subsidiary | Fail (hard) | CORE-03: quote not in the source text |
| immo-moury | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| innovative-solutions-ecosystem-s-a | controlling_owner_name |  | PATRICK CREAN | Fail (hard) | CORE-02: not in the quote: patrick |
| innovative-solutions-ecosystem-s-a | largest_holders |  | PARAGON FINANCIAL INVESTMENTS  | Fail (hard) | NUM-07: holdings add up to 153.74% |
| innovative-solutions-ecosystem-s-a | other_names |  | Service Point Solutions; SPS | Fail (hard) | CORE-02: not in the quote: service point solutions |
| josef-manner-comp-ag-4b81bd60 | controlling_owner |  | other | Fail (hard) | CORE-03: quote not in the source text |
| josef-manner-comp-ag-4b81bd60 | controlling_owner_name |  | Manner/Riedl-Syndikat | Fail (hard) | CORE-03: quote not in the source text |
| josef-manner-comp-ag-4b81bd60 | largest_holders |  | Privatstiftung Manner 49.78%;  | Fail (hard) | CORE-03: quote not in the source text |
| josef-manner-comp-ag-4b81bd60 | ownership_type |  | other | Fail (hard) | CORE-03: quote not in the source text |
| josef-manner-comp-ag-4b81bd60 | pe_stake_5pct |  | no | Fail (hard) | CORE-03: quote not in the source text |
| kavango-resources-plc-86ebc0c1 | ebitda |  | -14911000000 | Fail (hard) | CORE-02: -14911000 not in the quote |
| kavango-resources-plc-86ebc0c1 | headcount |  | 186 | Fail (hard) | CORE-02: 186 not in the quote; CORE-03: quote not in the source text |
| kavango-resources-plc-86ebc0c1 | staff_by_country |  | Zimbabwe: 181; Botswana: 5 | Fail (hard) | CORE-03: quote not in the source text |
| lufthansa-ag-0bc3d92c | revenue_by_country |  | Deutschland: 10406; USA: 7047 | Fail | NUM-08: adds up to 17,453,000,000 vs 39,597,000,000 (55.9% apart) |
| lufthansa-ag-0bc3d92c | revenue_by_segment |  | Passagier-Airlines: 30576; Log | Fail | NUM-08: adds up to 43,194,000,000 vs 39,597,000,000 (9.1% apart) |
| melhus-sparebank | exchange |  | Euronext | Fail (hard) | CORE-02: not in the quote: euronext; COD-01: 'Euronext' matches no ISO 10383 exchange |
| melhus-sparebank | total_assets |  | 15200000000 | Fail (hard) | CORE-04: no period_end; NUM-01: unit '' is not ISO 4217 |
| mig-holdings-s-a | revenue_by_segment |  | Financial Services: 407; Real  | Fail | NUM-08: adds up to 14,764,000 vs 11,115,000 (32.8% apart) |
| mila-resources-plc-585b51da | headcount |  | 6 | Fail (hard) | CORE-02: 6 not in the quote |
| mila-resources-plc-585b51da | share_price |  | 0.00825 | Fail (hard) | CORE-02: 0.825 not in the quote |
| mindmaze-therapeutics-holding-sa-b2339575 | sub_sector |  | Relief Therapeutics is a comme | Fail (hard) | CORE-03: quote not in the source text |
| montebalito-s-a | largest_holders |  | José Alberto Barreras Barreras | Fail (hard) | NUM-07: holdings add up to 183.1% |
| montebalito-s-a | revenue_by_country |  | España: 6997; República Domini | Fail (hard) | CORE-03: quote not in the source text |
| new-sources-energy | share_price |  | 0.025 | Fail (hard) | CORE-02: 0.025 not in the quote |
| ops-italia | accounting_basis |  | IFRS as adopted by the EU | Fail (hard) | CORE-03: quote not in the source text |
| option | controlling_owner_name |  | Van Zele Holding NV | Fail (hard) | CORE-02: not in the quote: nv |
| performance-technologies-s-a | exchange_segment |  | Regulated Market | Fail (hard) | CORE-02: not in the quote: regulated market |
| petrolia | ebitda |  | 12171000 | Fail (hard) | CORE-02: 12.171 not in the quote |
| petrolia | isin |  | CY 010 263 0916 | Fail (hard) | COD-03: no ISIN |
| plc | controlling_owner_name |  | Pendant Power S.p.A. | Fail (hard) | CORE-02: not in the quote: pendant power |
| rc365-holding-plc-1f4ebdbd | largest_holders |  | LYS Limited 17.3%; Alvar Finan | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| rc365-holding-plc-1f4ebdbd | pe_stake_5pct |  | no | Fail (hard) | CORE-03: source not cached; the run itself did not find the quote |
| rc365-holding-plc-1f4ebdbd | total_assets |  | 11122422 | Fail (hard) | CORE-02: 11122422 not in the quote; CORE-03: source not cached; the run itself did not find the quote |
| real-consulting-s-a | controlling_owner_name |  | Nikolaos Vardinoyannis | Fail (hard) | CORE-02: not in the quote: nikolaos |
| ren-redes-energeticas-nacionais-sgps-s-a | exchange_segment |  | Regulated Market | Fail (hard) | CORE-02: not in the quote: regulated market |
| repsol-s-a | share_price |  | 15.925 | Fail (hard) | CORE-02: 15.925 not in the quote |
| sca-a | revenue_by_country |  | Sweden: 3850; Germany: 2115; U | Fail | NUM-08: adds up to 20,427,000,000 vs 23,447,000,000 (12.9% apart) |
| sca-a | revenue_by_segment |  | Forest: 158; Wood: 6125; Pulp: | Fail | NUM-08: adds up to 20,427,000,000 vs 23,447,000,000 (12.9% apart) |
| sca-a | staff_by_segment |  | Forest: 741; Wood: 912; Pulp:  | Fail | NUM-08: adds up to 2,893 vs 3,424 (15.5% apart) |
| seb-c | revenue_by_country |  | Sweden: 113051; Denmark: 8466; | Fail | NUM-08: adds up to 195,269,000,000 vs 76,939,000,000 (153.8% apart) |
| seb-c | staff_by_segment |  | Corporate & Investment Banking | Fail | CORE-04: no period_end; NUM-08: adds up to 11,889 vs 19,922 (40.3% apart) |
| seco | largest_holders |  | Daniele Conti 21.66%; Luciano  | Fail (hard) | CORE-03: quote not in the source text |
| seco | pe_stake_5pct |  | yes | Fail (hard) | CORE-03: quote not in the source text |
| sgs-ag-65380806 | revenue_by_country |  | Asia Pacific: 2027; North Amer | Fail (hard) | CORE-03: quote not in the source text; NUM-08: adds up to 6,165,000,000 vs 6,945,000,000 (11.2% apart) |
| sonaecom-sgps-s-a | share_price |  | 2.8 | Fail (hard) | CORE-02: 2.8 not in the quote |
| tekna-holding | controlling_owner_name |  | Arendals Fossekompani ASA | Fail (hard) | CORE-02: not in the quote: arendals fossekompani asa |
| total-graphite-plc-c68433cc | ebitda |  | -5100000000 | Fail (hard) | CORE-02: -5100000 not in the quote |
| toyota-caetano-portugal-s-a | headcount |  | 1681 | Fail (hard) | CORE-02: 1681 not in the quote |
| toyota-caetano-portugal-s-a | revenue_by_segment |  | Domestic - Motor Vehicles - In | Fail | NUM-08: adds up to 218,533,148 vs 666,993,850 (67.2% apart) |
| toyota-caetano-portugal-s-a | total_assets |  | 470740760 | Fail (hard) | CORE-02: 470740760 not in the quote |
| traton-se-8a6b8f62 | staff_by_country |  | Deutschland: 21292; Schweden:  | Fail | NUM-08: adds up to 58,366 vs 107,454 (45.7% apart) |
| unicorn-mineral-resources-plc-3fc39557 | revenue |  | 0 | Fail (hard) | CORE-03: quote not in the source text |
| united-eco-solutions-ag-44c5756c | listing_date |  | 2026-05-19 | Fail (hard) | CORE-02: not in the quote: 2026 19 |
