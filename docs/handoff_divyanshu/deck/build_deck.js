// Builds docs/validation_deck.pptx (v2). Run from this folder: npm install, then node build_deck.js
// Needs the diagram PNGs in ../diagrams (python ../diagrams/build_diagrams.py; ../diagrams/export_png.ps1).
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa");
const { applyTheme } = require("./apply_theme.js");

const OUT = process.argv[2] || path.join(__dirname, "..", "..", "validation_deck.pptx");

const THEME = {
  name: "Validation",
  headFontFace: "Calibri",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2433", lt1: "FFFFFF", dk2: "1F3550", lt2: "EEF2F5",
    accent1: "0E7C7B", accent2: "5A7A99", accent3: "2E7D5B",
    accent4: "D4951C", accent5: "E0703A", accent6: "9E2A2B",
    hlink: "0E7C7B", folHlink: "5A7A99",
  },
};
const HEX = THEME.colors;
const STATUS = { pass: "2E7D5B", review: "D4951C", fail: "E0703A", hard: "9E2A2B" };
const MUTED = "5F6B7A";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Data validation approach";
pres.subject = "How extracted company data is checked";
const C = pres.SchemeColor;
const W = 13.333;

// ---------------------------------------------------------------- layouts
const footer = (label) => ({
  text: { text: label, options: { x: 0.6, y: 7.0, w: 8, h: 0.3, fontSize: 10, color: C.accent2, margin: 0 } },
});
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.1, w: 11.2, h: 2.0, fontSize: 40, bold: true, color: C.background1, valign: "bottom", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.35, w: 11.2, h: 1.4, fontSize: 18, color: "CFE3E3", valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.13, h: 1.05, fontSize: 28, bold: true, color: C.text2, valign: "middle", align: "left", margin: 0 }, text: "" } },
    footer("Data validation approach  |  FY2025 company and executive pay data"),
  ],
  slideNumber: { x: 12.23, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: C.accent2, align: "right" },
});
pres.defineSlideMaster({
  title: "APPENDIX",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.13, h: 1.05, fontSize: 26, bold: true, color: C.text2, valign: "middle", align: "left", margin: 0 }, text: "" } },
    footer("Appendix  |  technical detail for questions"),
  ],
  slideNumber: { x: 12.23, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: C.accent2, align: "right" },
});
pres.defineSlideMaster({
  title: "SECTION_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 0.6, w: 11.7, h: 1.6, fontSize: 32, bold: true, color: C.background1, valign: "middle", align: "left", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.23, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: "AFC3D6", align: "right" },
});

// ---------------------------------------------------------------- helpers
async function icon(Comp, color = "FFFFFF") {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color: "#" + color, size: 256 }));
  const buf = await sharp(Buffer.from(svg)).resize(256, 256).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}
function txt(slide, text, o) { slide.addText(text, Object.assign({ isTextBox: true, fontSize: 14, color: C.text1, margin: 0, valign: "top" }, o)); }
async function iconCircle(slide, Comp, x, y, d, fill, name) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: name + " circle" });
  const pad = d * 0.25;
  slide.addImage({ data: await icon(Comp), x: x + pad, y: y + pad, w: d - 2 * pad, h: d - 2 * pad, altText: name, objectName: name + " icon" });
}
function numBadge(slide, n, x, y, d, fill) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: "badge " + n });
  txt(slide, String(n), { x, y, w: d, h: d, fontSize: d > 0.5 ? 18 : 13, bold: true, color: C.background1, align: "center", valign: "middle" });
}
function card(slide, x, y, w, h, name, fill = C.background2) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill }, line: { color: fill }, objectName: name });
}
function caption(slide, text, y = 6.62) {
  txt(slide, text, { x: 0.6, y, w: 12.1, h: 0.3, fontSize: 11, italic: true, color: MUTED });
}
const fmt = (n) => n.toLocaleString("en-GB");
let section = "";
function addSlide(masterName) { return pres.addSlide({ masterName, sectionTitle: section }); }

(async () => {
  // ===================================================================== main slides (v2)
  const DIAG = (n) => path.join(__dirname, "..", "diagrams", n + ".png");
  const ASOF_FILE = "Client file as built on 29 Nov 2026 (provisional: the final build waits for the full exchange-rate file).";
  function diagramSlide(title, png, caption_, notes) {
    const s = addSlide("CONTENT");
    s.addText(title, { placeholder: "title" });
    const w = 11.6, h = w * (png === "accuracy_chain" ? 600 : 580) / 1280;
    s.addImage({ path: DIAG(png), x: (W - w) / 2, y: 1.42, w, h, altText: title, objectName: png });
    if (caption_) caption(s, caption_, 6.7);
    s.addNotes(notes);
    return s;
  }
  function table(s, head, rows, o) {
    const hd = (t) => ({ text: t, options: { bold: true, color: "FFFFFF", fill: { color: HEX.dk2 }, fontSize: o.headSize || 13 } });
    const body = rows.map((r, i) => r.map((c, j) => {
      const flag = typeof c === "string" && c.startsWith("Not yet");
      return { text: c, options: { fontSize: o.fontSize || 12.5, bold: j === 0 || flag, color: flag ? STATUS.hard : j === 0 ? HEX.dk2 : HEX.dk1, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } };
    }));
    s.addTable([head.map(hd)].concat(body), Object.assign({ x: 0.6, y: 1.55, w: 12.13, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.08, fontFace: "Calibri" }, o.box));
  }

  // ---------------------------------------------------------------- 1 Title
  section = "Overview"; pres.addSection({ title: section });
  let s = addSlide("TITLE_DARK");
  s.addText("How the delivered company and pay data is checked, and why it can be trusted", { placeholder: "title" });
  s.addText("Validation approach for FY2025 company, ownership and executive pay data\n[Presenter name]  |  [Date]", { placeholder: "body" });
  s.addNotes(
`Purpose: explain to senior management how the data our data provider delivers is checked, and on what basis a delivered value can be called accurate.

The argument in one sentence: a value counts as accurate when it is about the right company, comes from that company's own report for the right year, was read correctly (with the page and quote to prove it), is consistent with the company's other values, and passed the delivery gates; and the error that still gets through is measured by hand, not assumed to be zero.

All figures describe what the client receives (the delivered workbook), unless a slide says it shows the extraction data set behind it. The delivered workbook used here was built on 29 November 2026 and is provisional: the final build waits for a complete exchange-rate file. Re-check the numbers on the final build before presenting.`);

  // ---------------------------------------------------------------- 2 Accuracy chain
  diagramSlide("A value counts as accurate only when it passes five layers of checks, and the error left is measured",
    "accuracy_chain", "",
`This is the spine of the presentation. Each of the next sections covers one layer.

1. Right company: identity is fixed against the global LEI register before anything is read.
2. Right documents: the company's own FY2025 annual and remuneration reports, found on regulatory filings or the company's site, with guards against another company's report and the wrong year.
3. Right reading: every value carries its source, page and quote, and the quote is looked up again word for word.
4. Right value: about 25 automatic rules (standards, plausible ranges, cross-field checks such as parts adding up to the total).
5. Delivered safely: gates before the client file. Values that fail a hard rule are left out; pay lines need a found quote and an agreeing table, and the client's own rules apply.

The right-hand column is deliberate: no layer is perfect. Each says what can still get through to the next layer.

The bottom box is the key message for senior management: the error that gets through all five layers is not assumed to be zero. It is measured by hand spot checks on the delivered file and by comparison with independent reference data.`);

  // ---------------------------------------------------------------- 3 Right company
  section = "Layer 1 and 2: right company, right documents"; pres.addSection({ title: section });
  s = addSlide("CONTENT");
  s.addText("Every company is pinned to its official identity before any value is read", { placeholder: "title" });
  txt(s, "How identity is fixed", { x: 0.6, y: 1.6, w: 6.6, h: 0.4, fontSize: 18, bold: true, color: C.accent1 });
  const idSteps = [
    [fa.FaGlobeEurope, "Global LEI register (GLEIF)", "Looked up by LEI, then by ISIN or register number, then by name"],
    [fa.FaBalanceScale, "Strict name match", "Name and legal form must agree; an ambiguous match is refused and the reason recorded"],
    [fa.FaBarcode, "Securities identifiers", "ISIN and exchange from the EU securities register; an ISIN read from a report counts only if GLEIF lists it"],
    [fa.FaCheckDouble, "Check digits", "LEI and ISIN check digits are verified on every value"],
  ];
  for (let i = 0; i < idSteps.length; i++) {
    const [I, h, d] = idSteps[i];
    const y = 2.15 + i * 1.08;
    await iconCircle(s, I, 0.6, y, 0.7, C.text2, h);
    txt(s, h, { x: 1.5, y: y - 0.02, w: 5.7, h: 0.35, fontSize: 16, bold: true, color: C.text2 });
    txt(s, d, { x: 1.5, y: y + 0.33, w: 5.7, h: 0.65, fontSize: 14 });
  }
  const idStats = [["1,494", "companies in the client file"], ["1,101", "with an LEI (74%)"], ["1,419", "with an ISIN (95%)"], ["29", "with neither: flagged for review"]];
  idStats.forEach(([big, small], i) => {
    const x = 7.6 + (i % 2) * 2.62, y = 1.65 + Math.floor(i / 2) * 2.25;
    card(s, x, y, 2.45, 2.05, "id stat " + i, i === 3 ? "F6E9E8" : C.background2);
    txt(s, big, { x: x + 0.2, y: y + 0.25, w: 2.1, h: 0.8, fontSize: 36, bold: true, color: i === 3 ? STATUS.hard : C.accent1, valign: "middle" });
    txt(s, small, { x: x + 0.2, y: y + 1.1, w: 2.1, h: 0.8, fontSize: 14 });
  });
  caption(s, ASOF_FILE);
  s.addNotes(
`Before a single figure is read, the company is pinned to its official identity.

How: the company is looked up in the global LEI register (GLEIF). If the company list gives an LEI it is used directly; otherwise GLEIF is searched by ISIN or register number, and only then by name. A name match must agree on the name and the legal form (for example Oyj and plc count as equal); if several records match, no LEI is taken and the reason is recorded, rather than guessing. ISINs and the stock exchange come from the EU securities register (ESMA FIRDS) and OpenFIGI; an ISIN read from a report is only treated as exact if GLEIF lists it for that LEI. LEI and ISIN check digits are verified for every value.

Numbers, client file of 29 November 2026 (provisional): 1,494 companies; 1,101 have an LEI (74%); 1,419 have an ISIN (95%); 29 have neither and are flagged for review.

Honest caveat (next-but-one slide): for 946 of the 1,494 company rows, the identifiers come from the company list supplied as input, and an LEI supplied there is used as given; it is check-digit verified but not re-compared with the company name.`);

  // ---------------------------------------------------------------- 4 Right documents
  s = addSlide("CONTENT");
  s.addText("Each listed company's own FY2025 annual and remuneration reports are the sources of record", { placeholder: "title" });
  const docStats = [["1,503", "listed companies"], ["1,420", "with the FY2025 annual report (94%)"], ["1,394", "with a remuneration report (93%)"], ["49", "with neither: named, with the link to supply"]];
  docStats.forEach(([big, small], i) => {
    const y = 1.6 + i * 1.22;
    card(s, 0.6, y, 4.6, 1.08, "doc stat " + i, i === 3 ? "F6E9E8" : C.background2);
    txt(s, big, { x: 0.8, y: y + 0.12, w: 1.7, h: 0.84, fontSize: 32, bold: true, color: i === 3 ? STATUS.hard : C.accent1, valign: "middle" });
    txt(s, small, { x: 2.5, y: y + 0.12, w: 2.6, h: 0.84, fontSize: 14, valign: "middle" });
  });
  txt(s, "Guards on every document", { x: 5.7, y: 1.6, w: 7, h: 0.4, fontSize: 18, bold: true, color: C.accent1 });
  const guards = [
    [fa.FaSearch, "Most official source first", "Regulatory filing under the company's LEI, then SEC or the national register, then the company's own site"],
    [fa.FaBuilding, "Not a subsidiary's report", "Reports of subsidiaries and financing entities are ranked down; reports over three years old are refused"],
    [fa.FaIdCard, "The report names the company", "The report's own name and country are compared with the register; a mismatch flags its values"],
    [fa.FaCalendarCheck, "The right year", "The fiscal year comes from the report's own year-end date; values from an older report are flagged (81 values)"],
  ];
  for (let i = 0; i < guards.length; i++) {
    const [I, h, d] = guards[i];
    const y = 2.15 + i * 1.08;
    await iconCircle(s, I, 5.7, y, 0.7, C.text2, h);
    txt(s, h, { x: 6.6, y: y - 0.02, w: 6.1, h: 0.35, fontSize: 16, bold: true, color: C.text2 });
    txt(s, d, { x: 6.6, y: y + 0.33, w: 6.1, h: 0.65, fontSize: 14 });
  }
  caption(s, "Report library, 29 Nov 2026: 1,503 listed companies. Older-report flag: missing-value report, 26 Nov 2026 (1,510 companies).");
  s.addNotes(
`A listed company publishes an annual report, and in Europe almost always a remuneration report. These are the sources of record.

Coverage (report library, 29 November 2026): of 1,503 listed companies, 1,420 have their FY2025 annual report on file (94%) and 1,394 a remuneration report (93%). 34 have only a remuneration report. 49 have neither; they are named, and each needs a document link supplied.

How a report is found, most official first: the regulatory (ESEF) filing registered under the company's LEI; SEC or the national register; then the company's own website (map, investor pages, search restricted to the company's domain or a host carrying its name).

Guards: reports of subsidiaries and financing entities (names with "treasury", "finance", a different legal form or country) are ranked down; reports older than three years are refused. After reading, the report's own legal name and country are compared with the register; if they differ, its values are graded C (check needed), and if both differ the report is set aside. The fiscal year is taken from the report's own year-end date, not from a label; values read from a report older than FY2025 are flagged "read from an older report" (81 values at 26 November) and re-run when the current report is supplied.

What is not guaranteed at this stage is on the next slide.`);

  // ---------------------------------------------------------------- 5 Stage-1 gaps
  s = addSlide("CONTENT");
  s.addText("What the identity and document stage does not yet guarantee, and what covers it", { placeholder: "title" });
  table(s, ["Gap", "Effect", "What covers it now, and the proposed fix"], [
    ["The company's website is not proven to be its own", "A look-alike site could supply a report", "The report must still pass the name, country and year check. Proposed: confirm the domain from the legal notice or the register"],
    ["A report naming another company is only downgraded, unless name and country both differ", "Its values reach the file graded C (check needed)", "Grade C values are listed for review. Proposed: hold them back until reviewed"],
    ["Identifiers from the company list are used as given (946 of 1,494 rows)", "An error in the input list carries through", "Check digits are verified. Proposed: compare the LEI's registered name with the company name"],
    ["Reports supplied by hand are not name-checked", "A wrong file supplied by hand would pass", "Proposed: run the same identity check on supplied reports"],
    ["A missing report stops nothing; it is recorded as a reason", "Values are missing, not wrong (49 companies have neither report)", "Each company is listed with the document link to supply; only those companies are re-run"],
  ], { box: { colW: [3.9, 3.4, 4.83], rowH: 0.78 } });
  caption(s, "Gaps from a review of the collection code on 30 Nov 2026. Counts: client file of 29 Nov 2026 and report library of 29 Nov 2026.");
  s.addNotes(
`This slide is deliberately open about the limits of the first stage, with what covers each one today and the proposed fix.

1. Website ownership: the company's site is chosen by how well its domain and page title match the company name (or taken from Wikidata or the input list). Nothing reads the legal notice or register number on the site to prove ownership. Cover: any report from that site must still pass the identity check (its own name, country, year end), and every value links to its page so spot checks can catch a wrong document. Proposed fix: confirm the domain from the site's legal notice, or from a register that lists the website.

2. Identity check strength: if a report names a different company or country, its values are graded C (check needed) but still delivered; the report is only set aside when both the name and the country differ. Proposed: hold back grade-C values from a report that failed the identity check until a person reviews them.

3. Input identifiers: for 946 of the 1,494 company rows the identifiers come from the company list supplied as input. An LEI given there is check-digit verified but its registered name is not compared with the company name.

4. Reports supplied by hand (a link in the input list) skip the identity check. Filings registered under the company's LEI are also not name-checked, which is low risk because the regulator files them under that LEI.

5. A missing report is recorded as a reason code, never silently ignored. It produces missing values, not wrong ones.`);

  // ---------------------------------------------------------------- 6 Evidence + traceability
  section = "Layer 3 and 4: right reading, right value"; pres.addSection({ title: section });
  s = addSlide("CONTENT");
  s.addText("Every delivered value names its source page, but 44% of pay lines cite a file name, not a link", { placeholder: "title" });
  const ev = [
    [fa.FaBuilding, "Source", "Who published it: a register, a regulatory filing, the annual or remuneration report"],
    [fa.FaLink, "Page", "A PDF link opens at the exact page; a web link scrolls to the passage"],
    [fa.FaQuoteRight, "Quote", "The words the value was read from, looked up again word for word"],
    [fa.FaTag, "Grade", "A exact register or tagged figure; B quote found; C quote not found, check needed"],
  ];
  for (let i = 0; i < ev.length; i++) {
    const [I, h, d] = ev[i];
    const y = 1.65 + i * 1.1;
    await iconCircle(s, I, 0.6, y, 0.66, C.text2, h);
    txt(s, h, { x: 1.45, y: y - 0.02, w: 4.4, h: 0.35, fontSize: 16, bold: true, color: C.text2 });
    txt(s, d, { x: 1.45, y: y + 0.33, w: 4.4, h: 0.7, fontSize: 13.5 });
  }
  const srcRows = [["Financials (857)", 743, 114, 0, 0], ["Ownership (790)", 689, 101, 0, 0], ["Pay (2,269)", 408, 864, 997, 0], ["Companies (1,494)", 548, 0, 0, 946]];
  const srcLabels = srcRows.map((r) => r[0]);
  const srcPct = (k) => srcRows.map((r) => { const t = r[1] + r[2] + r[3] + r[4]; return +(100 * r[k] / t).toFixed(1); });
  s.addChart(pres.charts.BAR, [
    { name: "Public link", labels: srcLabels, values: srcPct(1) },
    { name: "Google Drive (shared)", labels: srcLabels, values: srcPct(2) },
    { name: "File name only", labels: srcLabels, values: srcPct(3) },
    { name: "Company list", labels: srcLabels, values: srcPct(4) },
  ], {
    x: 6.1, y: 1.5, w: 6.7, h: 3.9, barDir: "bar", barGrouping: "percentStacked", barGapWidthPct: 50,
    chartColors: [STATUS.pass, HEX.accent2, STATUS.hard, "B8C4CF"], catAxisOrientation: "maxMin",
    catAxisLabelColor: "3B4757", catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt",
    valAxisLabelColor: MUTED, valAxisLabelFontSize: 10, valAxisLabelFontFace: "+mn-lt", valAxisLabelFormatCode: "0%",
    valGridLine: { color: "D5DCE3", size: 0.5 }, catGridLine: { style: "none" },
    showLegend: true, legendPos: "t", legendFontSize: 11, legendFontFace: "+mn-lt", legendColor: "3B4757",
    showTitle: true, title: "Can the client open each row's source? (rows per sheet)", titleFontSize: 12, titleColor: C.text2, titleFontFace: "+mn-lt",
  });
  card(s, 6.1, 5.5, 6.63, 1.05, "trace fix", "F6E9E8");
  txt(s, [{ text: "To fix before delivery: ", options: { bold: true, color: STATUS.hard } }, { text: "997 pay lines cite only a file name (page included). Map each file to its public or shared address so every line opens at its page." }], { x: 6.3, y: 5.58, w: 6.3, h: 0.9, fontSize: 13, valign: "middle" });
  caption(s, ASOF_FILE);
  s.addNotes(
`Left: the evidence every value carries. Source (who published it), page (a PDF link ends in #page=N; a web link carries a text fragment browsers scroll to), the quote the value was read from (looked up again word for word in a stored copy of the document), and a grade: A exact (a register field or a tagged figure in a regulatory filing), B read by AI with its quote found word for word, C quote not found, check needed.

Right: an honest measure of whether the client can actually open each source in the delivered file of 29 November 2026 (provisional):
- Financials, 857 rows: 743 public links, 114 Google Drive.
- Ownership, 790 rows: 689 public links, 101 Google Drive.
- Pay, 2,269 lines: 408 public links, 864 Google Drive, and 997 lines that cite only a file name with its page (for example "GB_Aviva-PLC_FY2025_Remuneration.pdf#page=20"). 2,115 of the 2,269 pay lines name a page.
- Companies, 1,494 rows: 548 link to a register record; 946 cite the company list supplied as input.

The Google Drive links are documents in a shared folder; they open for people given access [confirm whose folder it is and that the client has access].

The 997 file-name-only pay lines are the gap to close before delivery: the file is known and the page is known, so each can be mapped to its public or shared address.`);

  // ---------------------------------------------------------------- 7 Aviva example
  s = addSlide("CONTENT");
  s.addText("A real example: Aviva's CEO pay in the client file matches page 133 of its annual report", { placeholder: "title" });
  table(s, ["Component", "In the client file", "Annual report 2025, page 133 (£ thousands)", "Result"], [
    ["Base salary", "£1,204,000", "\"Basic salary | 1,204\"", "Matches"],
    ["Long-term incentive (vested)", "£5,895,000", "\"LTIP | 5,895\"", "Matches"],
    ["Benefits", "£55,000", "\"Benefits | 55\"", "Matches"],
    ["Pension", "£147,000", "\"Pension | 147\"", "Matches"],
    ["Annual bonus", "Held back for review", "\"Annual bonus | 2,464\"", "Not yet: 205% of salary vs a 200% maximum; a client rule holds it"],
    ["Total (cross-check)", "Not a delivered field", "\"Total | 9,764\"", "Parts add up to 9,765: within 2%"],
  ], { box: { colW: [2.7, 2.4, 3.6, 3.43], rowH: 0.62 } });
  const AVIVA = "https://static.aviva.io/content/dam/aviva-corporate/documents/investors/pdfs/reports/2025/annual-report-and-accounts-2025.pdf#page=133";
  txt(s, [{ text: "Source: ", options: { bold: true } }, { text: "Aviva plc Annual report and accounts 2025, page 133", options: { hyperlink: { url: AVIVA }, color: C.accent1, underline: { style: "sng" } } }, { text: "   Targets in the file: bonus 100% / 200% of salary, long-term incentive 175% / 350% (page 122)." }],
    { x: 0.6, y: 6.05, w: 12.1, h: 0.5, fontSize: 13 });
  caption(s, ASOF_FILE + " Report figures read 5 Nov 2026.");
  s.addNotes(
`One real company, checked line by line against its own report.

Aviva plc, Chief Executive Officer, FY2025. The client file (29 November 2026, provisional) holds: base salary GBP 1,204,000; long-term incentive vested GBP 5,895,000; benefits GBP 55,000; pension GBP 147,000; bonus target 100% and maximum 200% of salary; long-term incentive target 175% and maximum 350%. Each equals the figure printed in the single-figure table on page 133 of Aviva's Annual report and accounts 2025 (printed in thousands), and the targets on page 122. Open the link on the slide to show it live.

The annual bonus shows a gate at work. The report prints a bonus of 2,464 thousand. That is 205% of the 1,204 thousand salary paid, above the 200% maximum, so one of the client's own rules ("bonus paid above its maximum") empties the field and lists it for review rather than delivering it. A person then decides; the likely explanation is that the maximum applies to the salary rate rather than the salary paid in the year. The point for this audience: a doubtful value is held back and listed, not delivered silently.

The total (9,764 thousand) is not a delivered field, but it is used as a cross-check: the parts read separately add up to 9,765 thousand, within the 2% tolerance.

Note: the client file cites Aviva's remuneration report extract (page 20) as its source; the comparison here uses the annual report, read independently in the extraction run.`);

  // ---------------------------------------------------------------- 8 Rules matrix
  s = addSlide("CONTENT");
  s.addText("About 25 automatic rules test each value, including range and cross-field checks", { placeholder: "title" });
  table(s, ["Data area", "Standards and codes", "Plausible range", "Cross-field checks", "Delivery gate"], [
    ["Company identity", "ISO country and exchange codes; LEI and ISIN check digits", "Not applicable", "Report's own name and country vs the register", "Values failing a hard rule are left out"],
    ["Financials and workforce", "ISO currency; valid dates", "Magnitude range; whole-number counts", "Breakdowns add up to the total (5%); FTE not above headcount", "Values failing a hard rule are left out"],
    ["Executive pay", "ISO currency; one currency and period per role", "Client bounds per component in USD; targets at most 1,000% of salary", "Parts add up to the stated total (2%); bonus paid not above its maximum", "Quote found, table agrees, salary above zero, role mapped, FY2025"],
    ["Ownership", "Owner type from a closed list", "Stakes 0 to 100%; holdings at most 100%", "Not yet: owner against the holder list and the 20% stake", "Values failing a hard rule are left out"],
  ], { box: { colW: [2.0, 2.55, 2.45, 2.75, 2.38], rowH: 0.9 }, fontSize: 12.5 });
  caption(s, "24 rules on extracted values (12 of them hard) plus the delivery gates and the client's own rules. Full list in the appendix and the per-field documents.");
  s.addNotes(
`How the "right value" layer works, per data area. Columns are the kinds of rule; the right-hand column is what keeps unchecked values out of the client file.

Company identity: country and exchange codes must be valid ISO codes; LEI and ISIN check digits must pass; the report's own name and country are compared with the register.

Financials and workforce: money needs an ISO currency; dates must be valid; magnitudes must be in a plausible range; counts must be whole numbers. Cross-field: a breakdown (revenue by country or segment, staff by country) must add up to the company total within 5%, or it is emptied; full-time equivalents may not exceed headcount (+10%); an EBITDA figure equal to revenue is refused.

Executive pay (delivered through its own path): one currency and one period per role; the components must add up to the stated total within 2% (parts above the total is a hard fail); bonus paid not above its maximum; the client's anomaly rules cap each component in US dollars and targets at 1,000% of salary. The pay gate then requires a found quote, a pay-table cross-check that agrees, a base salary above zero, a role that maps to the client's role list, and fiscal year 2025.

Ownership: owner type must come from a closed list; stakes must be 0 to 100% and the listed holdings may not add up to more than 100%. Honest gap: the controlling owner is not yet checked against the shareholder list or the 20% stake (see the ownership flow and the limits slide).

In total: 24 automatic rules on extracted values, 12 of them "hard" (failing any one holds the value back), plus the delivery gates and the client's rules.`);

  // ---------------------------------------------------------------- 9-11 Flows
  section = "Validation flows"; pres.addSection({ title: section });
  diagramSlide("Company and financial values pass five steps before they reach the client file", "company_flow",
    "Flow as implemented on 30 Nov 2026. A value that fails a hard rule is held back and listed; a value not found carries a reason.",
`The path of a company or financial value, left to right.

1. Official registers: LEI from GLEIF; ISIN and exchange from the EU securities register; company register number.
2. Company documents: the FY2025 annual report, from the regulatory filing or the company's own site.
3. Identity and year guard: the report's own name, country and year end are compared with the register.
4. Values with evidence: an exact register field or tagged filing figure (grade A), or a value read by AI with its quote and page (grade B or C).
5. Automatic checks: codes and check digits, plausible ranges, breakdowns against totals, FTE against headcount.
6. Delivery gate: any value failing a hard rule is left out of the client file and listed.

The client receives the Companies and Financials sheets (revenue and total assets in millions, headcount). A document that cannot be found does not stop the run: the value is left empty with a reason code saying which link to supply.`);

  diagramSlide("Pay lines pass a stricter gate and the client's own rules before delivery", "pay_flow",
    "Pay is delivered through its own path, with its own gate. Flow as implemented on 30 Nov 2026.",
`Executive pay has its own, stricter path.

1. Remuneration report: a supplied link, an SEC filing, the company's site, or the remuneration section of the annual report.
2. Year and role check: FY2025 only; each named role must map to the client's role list (or wait for approval if the AI proposed the mapping).
3. Pay table read: where a pay table can be read from the PDF, each figure comes from its own table cell; the quote and page are kept.
4. Pay checks: components add up to the stated total; one currency and period per role.
5. Pay gate: the quote must be found in the source, the table cross-check must agree, and base salary must be above zero.
6. Client rules: the client's own bounds per component in US dollars, and caps on targets and maxima. A field that breaks a rule is emptied and listed; a line whose base salary breaks one is held.

Every held line goes to a separate "held" sheet with its reason (next results slide).`);

  diagramSlide("Ownership values are checked for range, but not yet against the shareholder list", "ownership_flow",
    "Flow as implemented on 30 Nov 2026. The dashed step is a cross-check that is not yet in place.",
`Ownership data, and its honest gap.

1. Shareholder data: the UK register of persons with significant control, the parent recorded in GLEIF, and the shareholder table in the annual report.
2. Owner and stakes: the controlling owner is the holder of 20% or more of the votes; a private-equity stake is flagged at 5% or more; the parent company from GLEIF where it is recorded.
3. Automatic checks: stakes between 0 and 100%; the listed holdings add up to at most 100%; owner type from a closed list.
4. Not yet in place: checking that the named controlling owner appears in the shareholder list with at least 20%, and that owner and parent agree. Until this is built, ownership is a priority in the hand spot checks.
5. Delivery gate: values failing a hard rule are left out.

The client receives the Ownership sheet: controlling owner type, owner name, voting percentage, and the PE-stake flag.`);

  // ---------------------------------------------------------------- 12 Company/ownership results
  section = "Results"; pres.addSection({ title: section });
  s = addSlide("CONTENT");
  s.addText("95% of extracted company and ownership values pass their checks; hard fails are left out", { placeholder: "title" });
  const cats = [
    ["Identity", 7003, 6982, 0, 0, 21], ["Listing and market", 6047, 5924, 0, 0, 123], ["Sector", 2072, 2039, 0, 0, 33],
    ["Reporting basis", 4962, 4942, 0, 0, 20], ["Financials", 4593, 4185, 228, 1, 179], ["Workforce", 1692, 1445, 138, 4, 105],
    ["Ownership and control", 5554, 5335, 0, 0, 219], ["Segment and geography", 2073, 1442, 355, 80, 196],
  ];
  const labels = cats.map((c) => `${c[0]} (${fmt(c[1])})`);
  const pct = (k) => cats.map((c) => +(100 * c[k] / c[1]).toFixed(1));
  s.addChart(pres.charts.BAR, [
    { name: "Pass", labels, values: pct(2) }, { name: "Review", labels, values: pct(3) },
    { name: "Fail", labels, values: pct(4) }, { name: "Held back (hard fail)", labels, values: pct(5) },
  ], {
    x: 0.5, y: 1.5, w: 7.9, h: 5.05, barDir: "bar", barGrouping: "percentStacked", barGapWidthPct: 45,
    chartColors: [STATUS.pass, STATUS.review, STATUS.fail, STATUS.hard], catAxisOrientation: "maxMin",
    catAxisLabelColor: "3B4757", catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt",
    valAxisLabelColor: MUTED, valAxisLabelFontSize: 10, valAxisLabelFontFace: "+mn-lt", valAxisLabelFormatCode: "0%",
    valGridLine: { color: "D5DCE3", size: 0.5 }, catGridLine: { style: "none" },
    showLegend: true, legendPos: "t", legendFontSize: 11, legendFontFace: "+mn-lt", legendColor: "3B4757",
    showTitle: true, title: "Status by category (share of values; number of values in brackets)", titleFontSize: 12, titleColor: C.text2, titleFontFace: "+mn-lt",
  });
  const res = [["Pass", "32,294", "95%", STATUS.pass], ["Review", "721", "2%", STATUS.review], ["Fail", "85", "under 1%", STATUS.fail], ["Held back (hard fail)", "896", "3%", STATUS.hard]];
  res.forEach(([h, n, p, col], i) => {
    const y = 1.6 + i * 0.66;
    s.addShape(pres.shapes.OVAL, { x: 8.75, y: y + 0.14, w: 0.26, h: 0.26, fill: { color: col }, line: { color: col }, objectName: "dot " + h });
    txt(s, h, { x: 9.15, y, w: 2.2, h: 0.55, fontSize: 14, valign: "middle" });
    txt(s, [{ text: n, options: { bold: true } }, { text: "  " + p, options: { color: MUTED } }], { x: 11.15, y, w: 1.6, h: 0.55, fontSize: 14, align: "right", valign: "middle" });
  });
  card(s, 8.75, 4.35, 3.98, 2.2, "hard fail callout", "F6E9E8");
  txt(s, "\"Hard fail\" does not mean wrong", { x: 8.95, y: 4.45, w: 3.6, h: 0.4, fontSize: 15, bold: true, color: STATUS.hard });
  txt(s, "The value broke a rule that needs proof, most often because its quote was not found word for word. It is left out of the client file and listed with the reason until someone checks it.", { x: 8.95, y: 4.85, w: 3.6, h: 1.65, fontSize: 12.5 });
  caption(s, "Checks on the extraction data set, 26 Nov 2026: 1,510 companies, 33,996 company and ownership values. Pay is checked on its own path (next slide).");
  s.addNotes(
`Results of the automatic checks on the company and ownership values in the extraction data set (26 November 2026, 1,510 companies, 33,996 values; the categories that feed the Companies, Financials and Ownership sheets, plus sector and segment data).

- Pass: 32,294 (95%)
- Review: 721 (2%): passed 80 to 95% of the rules that apply; read by a person before use.
- Fail: 85 (0.3%)
- Held back (hard fail): 896 (3%)

Identity, listing, sector and reporting-basis values are almost all Pass because they come from registers and regulatory filings. Segment and geography breakdowns and workforce figures have more Review and hard fails: they are read from report tables, and breakdowns must add up to the company total.

A hard fail is not a finding that the value is wrong. It means the value broke a rule that needs proof (most often: the quote was not found word for word in the source), so it is left out of the client file and listed with its reason until someone checks it.

Pay is not on this chart on purpose: pay reaches the client through its own path and gate (next slide). The pay rows in the extraction data set are not what the client receives, and they include a known unit error (limits slide).`);

  // ---------------------------------------------------------------- 13 Pay gate results
  s = addSlide("CONTENT");
  s.addText("2,269 pay lines reached the client file; 2,314 were held back for a person to resolve", { placeholder: "title" });
  const payStats = [["2,269", "pay lines delivered, for 1,015 companies"], ["1,997", "named individuals"], ["272", "group lines with a headcount"]];
  payStats.forEach(([big, small], i) => {
    const y = 1.6 + i * 1.5;
    card(s, 0.6, y, 3.9, 1.32, "pay stat " + i, i === 0 ? "E3F0EF" : C.background2);
    txt(s, big, { x: 0.8, y: y + 0.1, w: 3.5, h: 0.7, fontSize: 34, bold: true, color: C.accent1, valign: "middle" });
    txt(s, small, { x: 0.8, y: y + 0.8, w: 3.5, h: 0.45, fontSize: 14 });
  });
  const held = [
    ["Role without a named person", 517], ["Role mapped by AI, awaiting approval", 500], ["No clean base salary", 429],
    ["Group line without a headcount", 213], ["Role not in the client's role list", 173], ["Year end in 2026, not 2025", 168],
    ["Base salary breaks a client rule", 177], ["No currency or exchange rate", 129], ["Other", 8],
  ];
  s.addChart(pres.charts.BAR, [{ name: "Held pay lines", labels: held.map((m) => m[0]), values: held.map((m) => m[1]) }], {
    x: 4.8, y: 1.5, w: 8.0, h: 4.95, barDir: "bar", barGapWidthPct: 40,
    chartColors: [HEX.accent2], catAxisOrientation: "maxMin",
    catAxisLabelColor: "3B4757", catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt",
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0", dataLabelFontSize: 11, dataLabelFontFace: "+mn-lt", dataLabelColor: "3B4757",
    showLegend: false, showTitle: true, title: "Held pay lines by reason (2,314)", titleFontSize: 12, titleColor: C.text2, titleFontFace: "+mn-lt",
  });
  caption(s, ASOF_FILE + " Board members (11,335 lines) wait for the board template; auditors (461) are left out.");
  s.addNotes(
`What the pay gate did on the client file of 29 November 2026 (provisional).

Delivered: 2,269 pay lines for 1,015 companies: 1,997 named individuals and 272 group lines (for example "other members of the executive committee", which must carry a headcount and say whom they exclude).

Held back: 2,314 lines, each listed with its reason in a separate "held" sheet. Most are held for structural reasons, not because a figure looked wrong:
- 517: a role without a named person, or not disclosed per person.
- 500: the AI proposed which client role a title maps to; a person must approve it.
- 429: no clean base salary could be taken.
- 213: a group line without a headcount.
- 173: a title that does not map to the client's role list.
- 168: the year end falls in 2026, not FY2025.
- 177: base salary breaks a client rule (148) or is zero (29).
- 129: no usable currency or exchange rate (the final exchange-rate file is still to come).
- 8: other.

Separately: 11,335 board-member lines wait for the board template, 461 auditor lines are left out by design, and 213 single fields were emptied by the client's rules or outlier checks and listed (the Aviva bonus is one of them).

The point for this audience: a pay line reaches the client only when every check on it is clean; anything doubtful is held and listed, not delivered.`);

  // ---------------------------------------------------------------- 14 Proven
  section = "Independent verification"; pres.addSection({ title: section });
  s = addSlide("CONTENT");
  s.addText("Independent comparisons agree with most values; the hand-checked accuracy rate is being measured", { placeholder: "title" });
  const pv = [
    ["Separate source-validation team", "12 listed companies, FY2025", [["110 of 118", "company values agree"], ["258 of 348", "executive pay figures match"]]],
    ["Client's reference (\"golden\") file", "10 UK and Nordic companies", [["16 of 18", "company values; both differences are the file's previous-year figures"], ["120 of 148", "pay figures; 12 of 19 differences are a previous-year mix-up in the file"]]],
  ];
  pv.forEach(([h, sub, items], i) => {
    const x = 0.6 + i * 4.1;
    card(s, x, 1.6, 3.9, 4.85, "proof " + i);
    txt(s, h, { x: x + 0.25, y: 1.78, w: 3.45, h: 0.62, fontSize: 16, bold: true, color: C.text2 });
    txt(s, sub, { x: x + 0.25, y: 2.4, w: 3.45, h: 0.35, fontSize: 12.5, color: MUTED });
    items.forEach(([big, d], j) => {
      const y = 2.9 + j * 1.75;
      txt(s, big, { x: x + 0.25, y, w: 3.45, h: 0.65, fontSize: 30, bold: true, color: C.accent1, valign: "middle" });
      txt(s, d, { x: x + 0.25, y: y + 0.66, w: 3.45, h: 0.9, fontSize: 13 });
    });
  });
  card(s, 8.8, 1.6, 3.93, 4.85, "spot", "F6E9E8");
  txt(s, "Hand spot check of the client file", { x: 9.05, y: 1.78, w: 3.5, h: 0.62, fontSize: 16, bold: true, color: C.text2 });
  txt(s, "1,479 values drawn on 30 Nov 2026, mixed by country, weighted to the thinnest pay data", { x: 9.05, y: 2.4, w: 3.5, h: 0.62, fontSize: 12.5, color: MUTED });
  [["Companies", "208"], ["Financials", "361"], ["Ownership", "170"], ["Pay", "740"]].forEach(([a, n], j) => {
    const y = 3.15 + j * 0.5;
    txt(s, a, { x: 9.05, y, w: 1.6, h: 0.45, fontSize: 14, valign: "middle" });
    txt(s, n + " values", { x: 10.6, y, w: 1.0, h: 0.45, fontSize: 13, color: MUTED, valign: "middle" });
    txt(s, "[pending]", { x: 11.6, y, w: 1.0, h: 0.45, fontSize: 13, bold: true, color: STATUS.hard, valign: "middle" });
  });
  txt(s, "Error rate per area, with its margin: [results pending]", { x: 9.05, y: 5.3, w: 3.5, h: 0.9, fontSize: 14, bold: true, color: STATUS.hard });
  caption(s, "Comparisons run 12 Nov 2026 on test sets (22 companies), before the full FY2025 run. Spot-check sample: client file of 29 Nov 2026.");
  s.addNotes(
`Two kinds of independent evidence, and the one that is still being measured.

Left: a separate source-validation team read 12 listed companies (Benelux, Southern Europe, DACH; FY2025). Where both sides had a value for fields that can be compared exactly or numerically, 110 of 118 company values agree; 258 of the team's 348 executive pay figures match exactly (63 differ, 27 not found). Caveat: the team's values were one reading with a re-read, not yet second-checked, so this compares two independent readings.

Middle: the client's own reference ("golden") file for 10 UK and Nordic companies. 16 of 18 company values match; the 2 differences (Nokia revenue and total assets) are FY2024 figures in the golden file labelled FY2025. 120 of 148 pay figures match; 12 of the 19 differences are Bang & Olufsen, where the golden file holds FY2024/25 and the data holds FY2025/26. The golden file is a reference read from the same reports, not the truth.

Both comparisons date from 12 November 2026, on test sets, before the full FY2025 run.

Right: the measure senior management will ask for. A random sample of 1,479 delivered values (Companies 208, Financials 361, Ownership 170, Pay 740) has been drawn from the client file, mixed by country and weighted toward the companies with the least pay data. Reviewers open each value's source and mark it Correct, Wrong, Missing or Not in source. The result is an error rate per data area with a 95% margin.

[RESULTS PENDING: fill in the error rate per area before presenting.]`);

  // ---------------------------------------------------------------- 15 Missing
  s = addSlide("CONTENT");
  s.addText("Gaps carry a recorded reason, so missing data is explained rather than hidden", { placeholder: "title" });
  const miss = [["Not stated in the documents read", 9865], ["Pay: remuneration report not yet read", 7264], ["Annual report not found", 564], ["Calculated value: an input is missing", 459], ["Other (site errors, older report, unreadable file…)", 318]];
  s.addChart(pres.charts.BAR, [{ name: "Missing values", labels: miss.map((m) => m[0]), values: miss.map((m) => m[1]) }], {
    x: 0.5, y: 1.5, w: 7.9, h: 4.9, barDir: "bar", barGapWidthPct: 45, chartColors: [HEX.accent2], catAxisOrientation: "maxMin",
    catAxisLabelColor: "3B4757", catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt",
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0", dataLabelFontSize: 11, dataLabelFontFace: "+mn-lt", dataLabelColor: "3B4757",
    showLegend: false, showTitle: true, title: "Missing values by recorded reason", titleFontSize: 12, titleColor: C.text2, titleFontFace: "+mn-lt",
  });
  card(s, 8.75, 1.6, 3.98, 4.8, "missing stats");
  txt(s, "18,470", { x: 9.0, y: 1.8, w: 3.5, h: 0.75, fontSize: 38, bold: true, color: C.accent1, valign: "middle" });
  txt(s, "values not found, across 1,486 of 1,510 companies", { x: 9.0, y: 2.55, w: 3.5, h: 0.85, fontSize: 14 });
  txt(s, "All but 1", { x: 9.0, y: 3.5, w: 3.5, h: 0.6, fontSize: 30, bold: true, color: C.accent1, valign: "middle" });
  txt(s, "carry a recorded reason code", { x: 9.0, y: 4.1, w: 3.5, h: 0.4, fontSize: 14 });
  txt(s, "Each reason points to the fix: supply a document link, re-run, or accept that the company does not publish the figure.", { x: 9.0, y: 4.7, w: 3.5, h: 1.5, fontSize: 13, color: MUTED });
  caption(s, "Extraction data set, missing-value report of 26 Nov 2026: 1,510 companies. Fields that do not apply (7,203) are counted separately.");
  s.addNotes(
`Missing is not wrong, and it is never hidden. Every empty value in the extraction data set gets a reason code that says what would fill it.

26 November 2026: 18,470 values asked for and not found, in 1,486 of 1,510 companies:
- 9,865 not stated in the documents read (only a new source would change this);
- 7,264 pay fields where only the annual report was read, not the separate remuneration report (in 813 companies; supplying the report and re-running pay fills these);
- 564 annual report not found (34 companies);
- 459 calculated fields whose input is missing (mostly the market-cap band, which needs a share price);
- 318 other: site errors (104), values from an older report (81), stated in another form (50), unreadable documents (32), remuneration report not found (28), no LEI or register number (20), and three single cases.

Only 1 missing value has no reason recorded. 7,203 values that do not apply (for example a group headcount on one person's row) are counted separately and are not gaps.`);

  // ---------------------------------------------------------------- 16 Limits
  section = "Limits and conclusion"; pres.addSection({ title: section });
  s = addSlide("CONTENT");
  s.addText("Known limits are stated openly, together with what is done about each", { placeholder: "title" });
  table(s, ["Limit", "Effect", "What is done about it"], [
    ["Long-term incentive share counts delivered as amounts", "About 100 pay lines; e.g. Bakkafrost CEO: 1,228 shares shown as DKK 1,228", "Not yet fixed: carry the form (shares or money) into the pay gate and hold share counts"],
    ["Pay unit error in the extraction data set", "About 90 values in 10 companies read 1,000 times too large; the client file is correct for the 5 it holds", "Proposed hard check: a per-person pay cap in euros; refresh the 10 companies"],
    ["Ownership cross-checks missing", "16 of 409 delivered owners hold under 20% of votes; owner not checked against the shareholder list", "Build the cross-checks; until then ownership is a spot-check priority"],
    ["997 pay lines cite a file name, not a link", "The client cannot open those sources directly", "Map each file to its public or shared address before delivery"],
    ["Client rules can empty a correct value", "For example Aviva's bonus (205% vs a 200% maximum)", "Every emptied field is listed (213) for a person to decide"],
    ["Client-file figures are provisional", "The final build waits for the full exchange-rate file", "Re-measure every delivered number on the final build"],
  ], { box: { colW: [3.5, 4.4, 4.23], rowH: 0.66 } });
  caption(s, "Status on 30 Nov 2026.");
  s.addNotes(
`This slide is deliberately candid.

1. Long-term incentive share counts (in the client file): where a report gives the long-term incentive as a number of shares, the pay path delivers that number as a money amount. About 100 pay lines are affected, for example Bakkafrost's CEO: 1,228 shares delivered as DKK 1,228. Fix: carry the form (shares or money) through the pay gate and hold share counts; until then these lines should be removed or reviewed before delivery.

2. Pay unit error (extraction data set only): some remuneration reports print pay in full units; the AI took them as thousands, so about 90 pay values in 10 companies (ATOSS, Medartis, Weir, Pharma Mar, APG SGA, Basilea, RS Group, MindMaze, Harena, Kendrick) were 1,000 times too large, and about 60 still passed the checks, because the parts and the total were inflated together and the size check works in local currency. The client file is built through the separate pay path and is correct for the five of these companies it contains (e.g. ATOSS CEO base salary EUR 690,000; Kendrick GBP 18,000). Fix: a hard check capping pay per person in euros, then a refresh.

3. Ownership: the controlling owner is not yet cross-checked against the shareholder list or the 20% threshold (16 of the 409 delivered owners with a voting percentage hold under 20%; the AI may name a 'principal' owner below 20%), an owner of type 'employees' is dropped at delivery, and the parent company from the report can be the immediate rather than the ultimate parent.

4. Traceability: 997 delivered pay lines cite a file name and page instead of an openable link.

5. Client rules are conservative: they can empty a value that is probably correct (the Aviva bonus). Every emptied field is listed for review.

6. Also known: 130 of the 272 delivered group lines do not say whom they exclude (built before that gate existed), and the source rules were off for this build. The client file of 29 November is provisional; the final build waits for a complete exchange-rate file.`);

  // ---------------------------------------------------------------- 17 Closing
  s = addSlide("SECTION_DARK");
  s.addText("What can be stood behind: right company, right document, every value checked, the remaining error measured", { placeholder: "title" });
  const close = [
    [fa.FaIdCard, "Right company and documents", "Identity fixed against the LEI register; values read from the company's own FY2025 reports, with guards on company and year."],
    [fa.FaClipboardCheck, "Checked and gated", "About 25 rules, cross-field and range checks, and a stricter gate for pay. Values that fail are held and listed; the known gaps are named."],
    [fa.FaLink, "Traceable", "Every value names its source page; the remaining file-name links are being converted."],
    [fa.FaBalanceScale, "Measured, not assumed", "Independent comparisons agree with most values; the hand-checked error rate: [results pending]."],
  ];
  for (let i = 0; i < close.length; i++) {
    const [I, h, d] = close[i];
    const x = 0.8 + (i % 2) * 6.0, y = 2.55 + Math.floor(i / 2) * 1.75;
    await iconCircle(s, I, x, y, 0.75, C.accent1, h);
    txt(s, h, { x: x + 1.0, y: y - 0.05, w: 4.7, h: 0.4, fontSize: 18, bold: true, color: C.background1 });
    txt(s, d, { x: x + 1.0, y: y + 0.37, w: 4.7, h: 1.0, fontSize: 14, color: "D6E2EC" });
  }
  txt(s, "What is not claimed: that any single step is never wrong. That is why there are five layers, and why the rest is measured.", { x: 0.8, y: 6.2, w: 11.7, h: 0.5, fontSize: 15, italic: true, color: "CFE3E3" });
  s.addNotes(
`Close on what can be stood behind.

1. Right company and documents: every company is pinned to its LEI-register identity, and values are read from the company's own FY2025 annual and remuneration reports, with guards against another company's report and the wrong year.
2. Checked and gated: about 25 automatic rules including cross-field and range checks; pay passes a stricter gate and the client's own rules. Anything doubtful is held and listed with its reason.
3. Traceable: every value names its source and page; the 997 pay lines that cite a file name are being mapped to openable links.
4. Measured, not assumed: independent comparisons agree with most values; the hand spot check of the delivered file gives the error rate per area [results pending].

What is not claimed: that the AI, or any single check, is never wrong. The approach assumes each step can fail, which is why there are five layers and why the remaining error is measured.

Suggested close: invite the audience to pick any value in the client file and open its source.`);


  // ============================================================ Appendix
  section = "Appendix"; pres.addSection({ title: section });
  s = addSlide("SECTION_DARK");
  s.addText("Appendix: technical detail for questions", { placeholder: "title" });
  txt(s, "A1  The full rule set\nA2  Results by rule\nA3  Comparison detail\nA4  Methods, grades and missing-value reasons\nA5  Source rules and delivery gates\n\nField-by-field detail: the validation_by_field documents", { x: 0.8, y: 2.6, w: 8, h: 2.8, fontSize: 18, color: "D6E2EC", paraSpaceAfter: 8 });
  s.addNotes("The appendix holds the technical detail behind the main slides: rule identifiers, results per rule, field-level comparison tables, definitions of methods, grades and missing-value reason codes, and the source rules. Use it to answer questions; it is not meant to be presented slide by slide.");

  // A1 rule list
  s = addSlide("APPENDIX");
  s.addText("A1. The full rule set: 24 automatic checks, 12 of them hard rules", { placeholder: "title" });
  const rules = [
    ["CORE-01", "yes", "Link present; a PDF link opens at a page"], ["CORE-02", "yes", "Value readable from its quote (as printed, summed or scaled)"],
    ["CORE-03", "yes", "Quote is in the stored source, on the linked page"], ["CORE-04", "", "Dated values have a period end"],
    ["CORE-05", "", "Types match: numbers, dates, breakdowns"], ["COD-01", "yes", "ISO country, currency, exchange; closed lists; NACE"],
    ["COD-02", "", "Industry code names its scheme"], ["COD-03", "yes", "LEI (ISO 17442) and ISIN check digits"],
    ["COD-06", "yes", "Fiscal year end and listing date are valid dates"], ["NUM-01", "yes", "Money has an ISO 4217 currency"],
    ["NUM-02", "", "A scaled figure keeps the number and unit as printed"], ["NUM-04", "", "Magnitude in a plausible range"],
    ["NUM-05", "yes", "Counts are whole numbers"], ["NUM-06", "yes", "Stakes, % of max 0–100; % of base salary 0–1000"],
    ["NUM-07", "yes", "Holdings add up to 100% or less"], ["NUM-08", "", "Breakdown adds up to the total within 5%"],
    ["NUM-09", "", "LTI says if granted, vested or expensed"], ["NUM-11", "", "STI paid not above its maximum"],
    ["NUM-12", "", "A role's amounts share one currency and period"], ["NUM-13", "", "FTE not above headcount (+10%)"],
    ["DER-03", "yes", "Calculated value recalculates from its inputs"], ["DER-06", "", "Calculated value shows its formula"],
    ["XF-01", "yes", "Pay parts not more than the stated total (2%)"], ["XF-02", "", "Stated total equals its parts within 2%"],
  ];
  const rh = (t) => ({ text: t, options: { bold: true, color: "FFFFFF", fill: { color: HEX.dk2 } } });
  [rules.slice(0, 12), rules.slice(12)].forEach((part, k) => {
    const t = [[rh("Rule"), rh("Hard"), rh("What it checks")]].concat(part.map((r, i) => r.map((c, j) => ({ text: c, options: { bold: j === 1 && !!c, color: j === 1 ? HEX.accent6 : HEX.dk1, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } }))));
    s.addTable(t, { x: 0.6 + k * 6.15, y: 1.55, w: 5.95, colW: [0.95, 0.6, 4.4], rowH: 0.36, fontSize: 11, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.05, fontFace: "Calibri" });
  });
  caption(s, "Status: Fail (hard) if any hard rule fails; otherwise Pass at 95%+ of applicable checks, Review at 80%+, else Fail. Rules that do not apply are n/a.", 6.95 - 0.35);
  s.addNotes(
`The complete list of automatic checks, with their identifiers as used in the check reports. 24 rules, 12 of them hard.

The identifiers follow an earlier client-facing validation page so results can be compared with it. Differences from that page: a check that cannot run is "n/a" and does not count (previously it made the value "Incomplete"); quotes are looked up again in the stored source document rather than taken from the extraction's own grade; only values that hold for a date need a period end; the total-versus-parts tolerance is 2% (protocol R11), with parts above the total a hard fail and a total above its parts a soft flag (usually pay outside the collected fields, such as a one-off payment).

Not run: annualisation and performance-period checks, because the output has no such fields.`);

  // A2 results by rule
  s = addSlide("APPENDIX");
  s.addText("A2. Results by rule: most failures come from the evidence and breakdown checks", { placeholder: "title" });
  const byc = [
    ["CORE-03", "yes", "Quote is in the source, on the linked page", 44467, 1901, "quote not in the source text"],
    ["CORE-02", "yes", "Value can be read off its quote", 28864, 913, "figure not in the quote"],
    ["CORE-04", "", "Period end present", 39011, 656, "no period end"],
    ["XF-02", "", "Total equals its parts (2%)", 2862, 644, "parts differ from stated total"],
    ["NUM-08", "", "Breakdown adds up to the total (5%)", 2046, 440, "adds up to another figure"],
    ["XF-01", "yes", "Parts not above the stated total", 2862, 174, "parts exceed the total"],
    ["COD-01", "yes", "Value in its code list", 22257, 155, "unit not a target form"],
    ["NUM-04", "", "Plausible range", 23094, 92, "outside the range"],
    ["NUM-11", "", "STI paid not above its maximum", 1382, 81, "paid above maximum"],
    ["CORE-01", "yes", "Link present, PDF opens at a page", 67635, 56, "no link"],
    ["NUM-13", "", "FTE not above headcount", 711, 56, "FTE above headcount"],
    ["Others (13)", "", "Remaining rules", null, 119, "e.g. currency, dates, holdings"],
  ];
  const t2 = [[rh("Rule"), rh("Hard"), rh("What it checks"), rh("Ran on"), rh("Failed"), rh("Most common failure")]].concat(
    byc.map((r, i) => [r[0], r[1], r[2], r[3] == null ? "" : fmt(r[3]), fmt(r[4]), r[5]].map((c, j) => ({ text: c, options: { align: j === 3 || j === 4 ? "right" : "left", bold: j === 1 && !!c, color: j === 1 ? HEX.accent6 : HEX.dk1, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } }))));
  s.addTable(t2, { x: 0.6, y: 1.55, w: 12.13, colW: [1.3, 0.7, 3.9, 1.3, 1.2, 3.73], rowH: 0.38, fontSize: 12, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.06, fontFace: "Calibri" });
  caption(s, "FY2025 data: 1,510 companies, 67,635 filled values; 26 Nov 2026. A value can fail more than one rule, so failures do not add up to the number of values.");
  s.addNotes(
`Results per rule on the FY2025 data set (26 November 2026). "Ran on" is the number of values the rule applied to; a rule that does not apply is n/a.

The evidence rules account for most failures: the quote not found in the source text (1,901) and the figure not readable from its quote (913). The breakdown and total rules come next: totals that differ from their parts by more than 2% (644, a soft flag; usually pay outside the collected fields) and breakdowns that do not add up to the company total within 5% (440).

"Others (13)" groups the remaining 13 rules, which have 119 failures together: currency codes (32), invalid dates (26), unreadable types (16), holdings above 100% (15), role currency or period mix (15), whole-number counts (12), percentage bounds (2), ISIN check digits (1); DER-03, DER-06, COD-02, NUM-02 and NUM-09 had no failures.

A single value can fail more than one rule, so these failures do not add up to the 3,137 hard-failed values.`);

  // A3 comparison detail
  s = addSlide("APPENDIX");
  s.addText("A3. Comparison detail by field: source-validation team and client golden file", { placeholder: "title" });
  const comp = [
    ["LEI", "12", "0"], ["Register number", "11", "1"], ["ISIN", "4", "0"], ["Country", "12", "0"], ["Website", "12", "0"],
    ["Revenue", "10", "2"], ["Total assets", "11", "1"], ["EBITDA", "11", "1"], ["Headcount / FTE", "10", "1"], ["Shares outstanding", "10", "1"], ["Share price", "7", "1"],
  ];
  const tc = [[rh("Company field (12 companies)"), rh("Agree"), rh("Differ")]].concat(comp.map((r, i) => r.map((c, j) => ({ text: c, options: { align: j ? "right" : "left", fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } })))).concat([[{ text: "Total", options: { bold: true } }, { text: "110", options: { bold: true, align: "right" } }, { text: "8", options: { bold: true, align: "right" } }]]);
  s.addTable(tc, { x: 0.6, y: 1.55, w: 4.6, colW: [2.8, 0.9, 0.9], rowH: 0.36, fontSize: 12, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.06, fontFace: "Calibri" });
  const pay = [["Base salary", 51, 39, 12, 0], ["Bonus paid", 45, 40, 5, 0], ["LTI received", 42, 30, 12, 0], ["Benefits", 38, 26, 6, 6], ["Pension", 52, 32, 14, 6], ["Total pay", 53, 37, 9, 7], ["Bonus target / max %", 38, 31, 0, 7], ["LTI target / max %", 29, 23, 5, 1]];
  const tp = [[rh("Pay field (team's figures)"), rh("Figures"), rh("Same"), rh("Differ"), rh("None")]].concat(pay.map((r, i) => r.map((c, j) => ({ text: String(c), options: { align: j ? "right" : "left", fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } })))).concat([["Total", "348", "258", "63", "27"].map((c, j) => ({ text: c, options: { bold: true, align: j ? "right" : "left" } }))]);
  s.addTable(tp, { x: 5.5, y: 1.55, w: 7.23, colW: [2.83, 1.1, 1.1, 1.1, 1.1], rowH: 0.36, fontSize: 12, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.06, fontFace: "Calibri" });
  card(s, 5.5, 5.35, 7.23, 1.2, "golden summary");
  txt(s, [
    { text: "Client golden file (10 UK and Nordic companies): ", options: { bold: true } },
    { text: "company fields 16 match, 2 differ, 0 missing; pay figures 120 match, 19 differ, 9 missing (of 148). Differences: Nokia revenue and total assets (golden holds FY2024), Bang & Olufsen 12 pay figures (golden holds FY2024/25), BioArctic 5, Novo Nordisk 2." },
  ], { x: 5.7, y: 5.42, w: 6.85, h: 1.08, fontSize: 12, valign: "middle" });
  caption(s, "Both comparisons run 12 Nov 2026. Numbers: within 1% after the unit; codes: exact. Pay: a figure matches if any of the company's role rows has the same value.", 6.62);
  s.addNotes(
`Left: company fields compared with the separate source-validation team (12 companies: ASML, Azkoyen, CTT, Jumbo, Kendrion, Komax, Leonardo, Recticel, Rosenbauer, SES, Siemens, Verbund). Only fields where both sides had a value and the value can be compared exactly (codes) or numerically (within 1% after the unit) are counted. The 8 differences: Siemens register number (same number, theirs adds the registration authority), CTT revenue, Jumbo revenue, total assets, EBITDA and headcount, SES shares outstanding (theirs counts A and B shares, 557.2m; ours 344.7m), Leonardo share price (49.23 vs 48.47).

Fields only counted as found, not compared value by value (legal name, ticker, exchange segment, listing date, sector, owners, parent, segment breakdowns, pension type) are in the full comparison report. Coverage gaps on our side there: ISIN 4 of 12, ticker 6 of 12, exchange segment 4 of 12, listing date 4 of 12, sector code 1 of 12 at the time of that comparison.

Middle: the team's executive pay figures. A figure counts as matched if any of our role rows for that company has the same value, so role titles do not have to agree.

Bottom right: client golden file (Shell, AO World, BioArctic, Equinor, Aker Carbon Capture, Novo Nordisk, Bang & Olufsen, Nokia, Marimekko, Volvo). Differences broken down by company: Bang & Olufsen 12 differ and 2 missing, BioArctic 5 differ and 1 missing, Novo Nordisk 2 differ and 4 missing, Volvo 2 missing. Nokia and Bang & Olufsen differences are year mismatches in the golden file.

Caveat for the source-validation team: their summary says values are from one extraction pass with a re-read, not yet checked by a second reader.`);

  // A4 definitions
  s = addSlide("APPENDIX");
  s.addText("A4. Definitions: methods, grades and the reasons recorded for missing values", { placeholder: "title" });
  const meth = [["API", "Register field (GLEIF, ESMA FIRDS, OpenFIGI, national registers, SEC EDGAR)"], ["XBRL", "Tagged figure in a regulatory filing (ESEF, SEC)"], ["PARSE", "Read from a filed document (PDF report)"], ["SCRAPE", "Read from a web page"], ["DERIVED", "Calculated from other values; formula in the note"]];
  const tm = [[rh("Method"), rh("Meaning")]].concat(meth.map((r, i) => r.map((c, j) => ({ text: c, options: { bold: j === 0, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } }))));
  s.addTable(tm, { x: 0.6, y: 1.55, w: 5.4, colW: [1.2, 4.2], rowH: 0.45, fontSize: 12, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.06, fontFace: "Calibri" });
  const gr = [["A", "Exact: register field or XBRL tag"], ["B", "Read by AI, quote found in the source"], ["C", "Read by AI, quote not found verbatim: check it"]];
  const tg = [[rh("Grade"), rh("Meaning")]].concat(gr.map((r, i) => r.map((c, j) => ({ text: c, options: { bold: j === 0, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } }))));
  s.addTable(tg, { x: 0.6, y: 4.5, w: 5.4, colW: [1.2, 4.2], rowH: 0.42, fontSize: 12, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.06, fontFace: "Calibri" });
  const codes = [
    ["NOT_DISCLOSED", "Not stated in the documents read", 9865], ["REMUNERATION_REPORT_NOT_READ", "Pay: only the annual report read", 7264],
    ["REPORT_NOT_FOUND", "Annual report not found", 564], ["DERIVATION_INPUT_MISSING", "Calculated: an input is missing", 459],
    ["NETWORK_ERROR", "Network or site error", 104], ["WRONG_YEAR_REPORT", "Read from an older report", 81],
    ["STATED_IN_OTHER_FORM", "Stated, not in the form asked", 50], ["DOCUMENT_UNREADABLE", "Document could not be read", 32],
    ["REMUNERATION_REPORT_NOT_FOUND", "Remuneration report not found", 28], ["NO_IDENTIFIER", "Needs an LEI or register number", 20],
    ["Other (3 codes)", "Credits, exchange rate, unknown", 3], ["NOT_APPLICABLE", "Does not apply (not a gap)", 7203],
  ];
  const tcd = [[rh("Reason code"), rh("Meaning"), rh("Values")]].concat(codes.map((r, i) => [r[0], r[1], fmt(r[2])].map((c, j) => ({ text: c, options: { align: j === 2 ? "right" : "left", fontSize: j === 0 ? 10 : 11, fill: { color: i % 2 ? "FFFFFF" : HEX.lt2 } } }))));
  s.addTable(tcd, { x: 6.3, y: 1.55, w: 6.43, colW: [2.75, 2.78, 0.9], rowH: 0.37, fontSize: 11, border: { type: "solid", pt: 0.5, color: "D5DCE3" }, valign: "middle", margin: 0.05, fontFace: "Calibri" });
  caption(s, "Missing-value report for the FY2025 data: 1,510 companies; 26 Nov 2026. 18,470 values missing in 1,486 companies, excluding not-applicable and not-requested fields.");
  s.addNotes(
`Methods (left, top): how each value was obtained. Order of precedence, most exact first: official APIs (the LEI register GLEIF, the EU securities register ESMA FIRDS and OpenFIGI, the home company register for Norway, Finland and the UK, and SEC EDGAR); then the annual-report pipeline (a regulatory filing with tagged figures, or the report itself); then one AI pass over the same report for the remaining facts, each with a quote that is looked up in the report to find its page; then executive pay per role from the remuneration report or the annual report's remuneration section, with amounts taken from the pay table itself where possible; then other company documents for what is still missing.

Grades (left, bottom): as on the main slide.

Reason codes (right): every empty value has exactly one. The "Other (3 codes)" row is credits exhausted (1), no exchange rate (1) and no reason recorded (1). Not-applicable values (7,203) are listed for completeness; they are not failures. Fields a run was not asked to collect (17,908) are counted separately and are not failures either.`);

  // A5 source rules and delivery gates
  s = addSlide("APPENDIX");
  s.addText("A5. Source rules and delivery gates in detail", { placeholder: "title" });
  const a5 = [
    ["Source rules (legal, 24 Nov 2026)", [
      "Blocked hosts: exchanges, listed news sites and one file host are never used",
      "robots.txt (RFC 9309) for all crawlers and for the crawler used; a robots.txt that cannot be fetched counts as \"disallow all\"",
      "Text-and-data-mining reservations: /.well-known/tdmrep.json, /ai.txt and the TDM-Rep header",
      "Identifiers from a source legal does not allow are not stored",
      "Official data APIs (LEI, EU securities and company registers) are not crawled",
      "Every skip or drop is logged",
      "Status: the rules were OFF for the 29 Nov build (250 ISINs from OpenFIGI were delivered); switch on once legal confirms the list"]],
    ["Delivery gates", [
      "Company, financial and ownership values with a hard fail are left out of the delivered file",
      "Pay comes from its own path: a line is used only if its quote was found, the table check agrees, salary is above zero, the role maps and the year is FY2025",
      "Client business and anomaly rules: an optional field that trips one is emptied; a row whose base salary or year trips one is held",
      "Every line left out, and why, is written to a separate \"held\" sheet for review",
      "[Confirm: the final build uses the full exchange-rate file, so the client rules apply to every currency]"]],
  ];
  a5.forEach(([h, items], i) => {
    const x = 0.6 + i * 6.15;
    card(s, x, 1.55, 5.95, 5.0, "a5 " + i);
    txt(s, h, { x: x + 0.3, y: 1.72, w: 5.4, h: 0.4, fontSize: 17, bold: true, color: C.text2 });
    s.addText(items.map((t, j) => ({ text: t, options: { bullet: { indent: 14 }, breakLine: j < items.length - 1, paraSpaceAfter: 6, color: t.startsWith("[") ? STATUS.hard : undefined, bold: t.startsWith("[") || undefined } })),
      { isTextBox: true, x: x + 0.3, y: 2.2, w: 5.4, h: 4.25, fontSize: 13, color: C.text1, margin: 0, valign: "top" });
  });
  s.addNotes(
`Left: legal's source rules as implemented (24 November 2026). They run before every download. Blocked hosts include stock exchanges, a list of news sites and one content-delivery host. robots.txt is read under RFC 9309; if it cannot be fetched (server error, no answer) the site is treated as disallowing everything. Text-and-data-mining reservations are read from the tdmrep.json file, the ai.txt file and the TDM-Rep response header. A file kept in storage is judged by the address it was originally downloaded from. The public XBRL filings repository stays allowed until legal answers. The rules are a switch (off, on, or report-only for measuring). [Confirm whether it was on for the delivery runs.]

Right: what keeps unchecked values out of the delivered file. Company-level values with a hard fail are excluded. Pay amounts have their own gate: the quote must have been found, the pay-table cross-check must not disagree, and the amount must not be negative; amounts are converted to full units and targets to % of base salary. The client's anomaly and business rules are applied as the upload applies them. Every excluded line is written to a "held" workbook with the reason.

[Confirm: the pay gate is based on the quote check and table check, not on the overall status; check whether a pay value that fails only the total-versus-parts rule is held.]`);

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch((e) => { console.error(e); process.exit(1); });
