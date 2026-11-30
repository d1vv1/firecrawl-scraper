"""Validation-flow diagrams for the accuracy deck (diagram-design conventions, deck skin).

    python docs/handoff_divyanshu/diagrams/build_diagrams.py

Writes four self-contained HTML files next to this script (inline SVG, 1280x720, the
slide-16x9 preset), one per diagram:
  accuracy_chain.html    the five layers that make a delivered value accurate, and what
                         can still slip through each (compensating-layers pattern)
  company_flow.html      company and financial data: registers -> documents -> guards ->
                         evidence -> checks -> gate -> client file
  pay_flow.html          executive pay: remuneration report -> table read -> pay checks ->
                         pay gate -> client rules -> Pay sheet / held lines
  ownership_flow.html    ownership: sources -> derivation -> checks (with the missing
                         cross-check marked) -> gate -> Ownership sheet

Skin: the deck's palette (navy ink, teal accent) and Calibri, so the PNGs sit on the
slides without web fonts. Export PNGs with export_png.ps1 (Edge headless).
Connector rules from diagram-design: orthogonal only, arrows drawn before boxes,
masked labels, one accent (teal) for the focal outcome.
"""
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
W, H = 1280, 720
PAPER, NODE = "#F5F7F9", "#FFFFFF"
INK, MUTED, SOFT = "#1F3550", "#4F6A85", "#5F6B7A"
RULE = "rgba(31,53,80,0.16)"
ACCENT, ACCENT_TINT = "#0E7C7B", "rgba(14,124,123,0.08)"
FONT = "Calibri, Carlito, 'Segoe UI', Arial, sans-serif"


def t(x, y, s, size=12, fill=INK, weight=400, anchor="start", italic=False, spacing=0):
    st = ' font-style="italic"' if italic else ""
    ls = f' letter-spacing="{spacing}em"' if spacing else ""
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" font-weight="{weight}" '
            f'font-family="{FONT}" text-anchor="{anchor}"{st}{ls}>{escape(s)}</text>')


def lines(x, y, rows, size=12, fill=MUTED, gap=16, anchor="start", weight=400, italic=False):
    return "".join(t(x, y + i * gap, r, size, fill, weight, anchor, italic) for i, r in enumerate(rows))


def box(x, y, w, h, tag, name, sub, focal=False, dashed=False):
    stroke = ACCENT if focal else (MUTED if dashed else INK)
    fill = ACCENT_TINT if focal else NODE
    dash = ' stroke-dasharray="5,4"' if dashed else ""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="{1.5 if focal else 1}"{dash}/>']
    tw = 9 + len(tag) * 6
    out.append(f'<rect x="{x + 10}" y="{y + 10}" width="{tw}" height="16" rx="2" fill="none" stroke="{stroke}" stroke-opacity="0.45" stroke-width="0.8"/>')
    out.append(t(x + 10 + tw / 2, y + 22, tag, 10, stroke, 600, "middle", spacing=0.08))
    cx = x + w / 2
    names = name if isinstance(name, list) else [name]
    ny = y + 56
    out.append(lines(cx, ny, names, 18, INK, 21, "middle", 700))
    out.append(lines(cx, ny + 21 * len(names) + 6, sub, 13.5, MUTED, 17, "middle"))
    return "".join(out)


def arrow(points, accent=False, dashed=False):
    """Orthogonal polyline (rounded r=8 elbows) ending in an arrowhead."""
    col = ACCENT if accent else MUTED
    d = f"M{points[0][0]},{points[0][1]}"
    for i in range(1, len(points)):
        (x0, y0), (x1, y1) = points[i - 1], points[i]
        if i < len(points) - 1:
            x2, y2 = points[i + 1]
            r = 8
            ax = x1 - r * (1 if x1 > x0 else -1 if x1 < x0 else 0)
            ay = y1 - r * (1 if y1 > y0 else -1 if y1 < y0 else 0)
            bx = x1 + r * (1 if x2 > x1 else -1 if x2 < x1 else 0)
            by = y1 + r * (1 if y2 > y1 else -1 if y2 < y1 else 0)
            d += f" L{ax},{ay} Q{x1},{y1} {bx},{by}"
        else:
            d += f" L{x1},{y1}"
    dash = ' stroke-dasharray="5,4"' if dashed else ""
    mk = "arrow-accent" if accent else "arrow"
    return f'<path d="{d}" fill="none" stroke="{col}" stroke-width="1.4"{dash} marker-end="url(#{mk})"/>'


def label(x, y, s, accent=False):
    w = len(s) * 7 + 12
    col = ACCENT if accent else MUTED
    return (f'<rect x="{x - w / 2}" y="{y - 11}" width="{w}" height="16" fill="{PAPER}"/>'
            + t(x, y + 1, s, 11, col, 600, "middle", spacing=0.06))


def legend(items, h=H):
    y = h - 30
    out = [f'<line x1="40" y1="{h - 56}" x2="{W - 40}" y2="{h - 56}" stroke="{RULE}"/>']
    x = 40
    for kind, s in items:
        if kind == "focal":
            out.append(f'<rect x="{x}" y="{y - 10}" width="22" height="14" rx="3" fill="{ACCENT_TINT}" stroke="{ACCENT}"/>')
        elif kind == "dashed":
            out.append(f'<rect x="{x}" y="{y - 10}" width="22" height="14" rx="3" fill="{NODE}" stroke="{MUTED}" stroke-dasharray="4,3"/>')
        elif kind == "node":
            out.append(f'<rect x="{x}" y="{y - 10}" width="22" height="14" rx="3" fill="{NODE}" stroke="{INK}"/>')
        elif kind == "line":
            out.append(f'<line x1="{x}" y1="{y - 3}" x2="{x + 22}" y2="{y - 3}" stroke="{MUTED}" stroke-width="1.4" stroke-dasharray="5,4"/>')
        out.append(t(x + 30, y + 1, s, 11, SOFT))
        x += 46 + len(s) * 6.2
    return "".join(out)


def page(slug, eyebrow, title, desc, body, h=H):
    svg = f'''<svg viewBox="0 0 {W} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="{slug}-title {slug}-desc">
<title id="{slug}-title">{escape(title)}</title>
<desc id="{slug}-desc">{escape(desc)}</desc>
<defs>
<marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{MUTED}"/></marker>
<marker id="arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{ACCENT}"/></marker>
</defs>
<rect width="100%" height="100%" fill="{PAPER}"/>
{body}
</svg>'''
    html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{escape(title)}</title>
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:{FONT};background:{PAPER};color:{INK};min-height:100vh;display:flex;align-items:center;justify-content:center;padding:3rem 2rem}}
.frame{{max-width:1280px;width:100%}}
.diagram-container{{width:100%;overflow-x:auto}}
.eyebrow{{font-size:.72rem;font-weight:600;letter-spacing:.18em;text-transform:uppercase;color:{MUTED};margin-bottom:.5rem}}
h1{{font-family:Cambria,Georgia,serif;font-size:2rem;font-weight:400;color:{INK};margin-bottom:1.5rem}}
svg{{width:100%;min-width:{W}px;display:block}}
@media print{{.diagram-container{{overflow-x:visible}}svg{{min-width:0}}}}
</style></head>
<body><div class="frame"><p class="eyebrow">{escape(eyebrow)}</p><h1>{escape(title)}</h1>
<div class="diagram-container">{svg}</div></div></body></html>
'''
    (HERE / f"{slug}.html").write_text(html, encoding="utf-8")
    (HERE / f"{slug}.svg").write_text(svg, encoding="utf-8")


# ------------------------------------------------------------------ A. accuracy chain
def accuracy_chain():
    rows = [
        ("01", "Right company", "Identity fixed before anything is read",
         ["LEI from the global register (GLEIF); ISINs matched to", "GLEIF's list; an ambiguous name match is refused"],
         ["An LEI supplied in the input is", "trusted as given"]),
        ("02", "Right documents", "The company's own FY2025 reports",
         ["Annual and remuneration report from filings or the company's", "site; the report's own name, country and year end compared"],
         ["Website ownership is not verified;", "a name mismatch only lowers the grade"]),
        ("03", "Right reading", "Every value carries its evidence",
         ["Page link and the quote it was read from; the quote is", "looked up again word for word; grade A, B or C"],
         ["A correct quote can still be scaled", "wrongly (thousands vs units)"]),
        ("04", "Right value", "About 25 automatic rules",
         ["Standards, plausible ranges, parts vs totals, breakdowns vs", "totals, one currency and period per role"],
         ["Ownership has few cross-checks; ranges", "are wide and in local currency"]),
        ("05", "Delivered safely", "Gates before the client file",
         ["Hard fails left out; pay needs a found quote and an agreeing", "table; client bounds in USD; held lines listed with a reason"],
         ["Whatever all five layers miss"]),
    ]
    x0, x1, top, rh = 60, 1220, 64, 76
    body = [t(x0, 48, "WHAT IS CHECKED", 11, MUTED, 600, spacing=0.16),
            t(470, 48, "HOW IT IS CHECKED", 11, MUTED, 600, spacing=0.16),
            t(900, 48, "WHAT CAN STILL GET THROUGH", 11, MUTED, 600, spacing=0.16)]
    for i, (n, name, sub, how, esc) in enumerate(rows):
        y = top + i * rh
        fill = NODE if i % 2 == 0 else "#EEF2F5"
        body.append(f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="{rh}" fill="{fill}"/>')
        body.append(f'<line x1="{x0}" y1="{y + rh}" x2="{x1}" y2="{y + rh}" stroke="{RULE}"/>')
        body.append(t(x0 + 18, y + 38, n, 11, MUTED, 600, spacing=0.14))
        body.append(t(x0 + 60, y + 38, name, 16, INK, 700))
        body.append(t(x0 + 60, y + 58, sub, 12, MUTED))
        body.append(lines(470, y + 38, how, 12, INK, 17))
        body.append(lines(900, y + 38, esc, 12, SOFT, 17, italic=True))
    body.append(f'<rect x="{x0}" y="{top}" width="{x1 - x0}" height="{rh * len(rows)}" fill="none" stroke="{MUTED}"/>')
    ry = top + rh * len(rows) + 20
    for i in range(len(rows)):   # what gets through is carried down to the next layer
        y = top + (i + 1) * rh
        end = ry - 2 if i == len(rows) - 1 else y + 14
        body.append(arrow([(884, y - 14), (884, end)], dashed=True))
    body.append(f'<rect x="{x0}" y="{ry}" width="{x1 - x0}" height="70" rx="6" fill="{ACCENT_TINT}" stroke="{ACCENT}" stroke-width="1.5"/>')
    body.append(t(x0 + 18, ry + 28, "RESIDUAL", 11, ACCENT, 600, spacing=0.14))
    body.append(t(x0 + 110, ry + 30, "Measured, not assumed", 16, INK, 700))
    body.append(t(x0 + 110, ry + 52, "Hand spot checks on the delivered file and comparison with independent reference data give the accuracy rate.", 12, INK))
    body.append(legend([("line", "can still get through to the next layer"), ("focal", "how the remaining error is measured")], 600))
    page("accuracy_chain", "Validation approach", "Five layers make a delivered value accurate",
         "Five checking layers from right company to delivery gate, what each checks, what can still get through, and how the residual error is measured.",
         "\n".join(body), 600)


# ------------------------------------------------------------------ flow helper
def flow(slug, title, desc, nodes, dl, hl, missing=None, legend_items=None, gap_note=None):
    """nodes: list of (tag, name, sub, dashed) in one row; outs: delivered + held boxes under the last."""
    n = len(nodes)
    bw, gap, y, bh = 172, 33, 36, 180
    total = n * bw + (n - 1) * gap
    x0 = (W - total) / 2
    xs = [x0 + i * (bw + gap) for i in range(n)]
    body = []
    for i in range(n - 1):
        body.append(arrow([(xs[i] + bw, y + bh / 2), (xs[i + 1] - 2, y + bh / 2)]))
    # outcomes under the last node(s)
    gx = xs[-1] + bw / 2
    oy = y + bh + 92
    dx = xs[-1] - 36 - 300
    body.append(arrow([(gx - 30, y + bh), (gx - 30, oy - 30), (dx + 150, oy - 30), (dx + 150, oy - 2)], accent=True))
    body.append(arrow([(gx + 30, y + bh), (gx + 30, oy - 2)]))
    body.append(label((gx - 30 + dx + 150) / 2, oy - 46, "DELIVERED", accent=True))
    if missing:
        mx = xs[missing[0]] + bw / 2
        body.append(arrow([(mx, y + bh), (mx, oy - 2)], dashed=True))
        body.append(label(mx + 14 + len(missing[1]) * 3.5 + 6, y + bh + 48, missing[1]))
    for i, (tag, name, sub, dashed) in enumerate(nodes):
        body.append(box(xs[i], y, bw, bh, tag, name, sub, dashed=dashed))
    body.append(box(dx, oy, 300, 150, "CLIENT FILE", dl[0], dl[1], focal=True))
    body.append(box(xs[-1], oy, bw, 150, "HELD", hl[0], hl[1]))
    if missing:
        mx = xs[missing[0]] + bw / 2
        body.append(box(max(40, mx - 130), oy, 260, 150, "EXPLAINED", missing[2], missing[3]))
    if gap_note:
        body.append(t(40, 78, gap_note, 12, SOFT, italic=True))
    body.append(legend(legend_items or [("node", "step"), ("dashed", "check not yet in place"), ("focal", "what the client receives")], 580))
    page(slug, "Validation flow", title, desc, "\n".join(body), 580)


def company_flow():
    flow("company_flow", "Company and financial data: from register to client file",
         "Company identity and financial values pass registers, document guards, evidence, automatic checks and a delivery gate before reaching the Companies and Financials sheets.",
         [("SOURCE", ["Official", "registers"], ["LEI (GLEIF), ISIN,", "exchange, company", "register number"], False),
          ("SOURCE", ["Company", "documents"], ["FY2025 annual report", "from filings or the", "company's own site"], False),
          ("GUARD", ["Identity and", "year guard"], ["report's own name,", "country and year end", "vs the register"], False),
          ("READ", ["Values with", "evidence"], ["exact register or", "tagged figure, or AI", "with quote and page"], False),
          ("CHECK", ["Automatic", "checks"], ["codes and check digits,", "ranges, breakdowns vs", "totals, FTE vs staff"], False),
          ("GATE", ["Delivery", "gate"], ["values that fail a", "hard rule are", "left out"], False)],
         (["Companies and", "Financials sheets"], ["one row per company;", "revenue and assets", "in millions"]),
         (["Held back"], ["listed with", "the failed rule"]),
         missing=(1, "NOT FOUND", ["Gap with a reason"], ["report not found, not", "stated, or needs a link"]))


def pay_flow():
    flow("pay_flow", "Executive pay: from remuneration report to the Pay sheet",
         "Executive pay is read from the remuneration report table, cross-checked, passed through the pay gate and the client's rules, then delivered or held with a reason.",
         [("SOURCE", ["Remuneration", "report"], ["supplied link, SEC", "filing, company site,", "or annual report"], False),
          ("GUARD", ["Year and", "role check"], ["FY2025 only; named", "roles mapped to the", "client's role list"], False),
          ("READ", ["Pay table", "read"], ["figure from its own", "table cell; quote", "and page kept"], False),
          ("CHECK", ["Pay", "checks"], ["parts add up to the", "total; one currency", "and period per role"], False),
          ("GATE", ["Pay", "gate"], ["quote found, table", "agrees, base salary", "above zero"], False),
          ("RULES", ["Client", "rules"], ["USD bounds per", "component; target", "and max caps"], False)],
         (["Pay sheet"], ["one line per role,", "full units, targets", "as % of base"]),
         (["Held pay lines"], ["each with its", "reason"]),
         missing=(0, "NOT FOUND", ["Gap with a reason"], ["remuneration report not", "found or not yet read"]))


def ownership_flow():
    flow("ownership_flow", "Ownership: from shareholder data to the Ownership sheet",
         "Ownership is taken from registers and the report's shareholder table, derived into controlling owner, PE stake and parent, checked, and delivered; the owner-versus-holder cross-check is not yet in place.",
         [("SOURCE", ["Shareholder", "data"], ["UK register of control,", "GLEIF parent, report's", "shareholder table"], False),
          ("DERIVE", ["Owner and", "stakes"], ["controlling owner at", "20% of votes; PE", "stake at 5%"], False),
          ("CHECK", ["Automatic", "checks"], ["stakes 0 to 100%;", "holdings at most", "100%; owner type list"], False),
          ("NOT YET", ["Owner vs", "holder list"], ["owner named in the", "holders with 20% or", "more: not checked"], True),
          ("GATE", ["Delivery", "gate"], ["values that fail a", "hard rule are", "left out"], False)],
         (["Ownership sheet"], ["controlling owner,", "name, voting %,", "PE stake"]),
         (["Held back"], ["listed with", "the failed rule"]),
         missing=(0, "NOT STATED", ["Gap with a reason"], ["no shareholder table,", "or not disclosed"]))


if __name__ == "__main__":
    accuracy_chain()
    company_flow()
    pay_flow()
    ownership_flow()
    print("wrote", ", ".join(p.name for p in sorted(HERE.glob("*.html"))))
