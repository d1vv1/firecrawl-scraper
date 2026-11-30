"""Accuracy rate per data area from a filled spot-check sheet (delivered_spot_check.py).

    python docs/handoff_divyanshu/tools/spot_check_rate.py <filled_spot_check>.xlsx

Per sheet (Companies, Financials, Ownership, Pay) and overall:
  checked   lines with a result
  correct   result = Correct
  error rate (Wrong + Not in source) / checked, with a 95% Wilson interval
  missing   result = Missing (stated in the source, but not delivered): a completeness gap,
            reported apart from errors
Lines left blank are counted as "not yet checked" and leave the rate out until filled.
"""
import math
import sys
from pathlib import Path

import pandas as pd

SHEETS = ["Companies", "Financials", "Ownership", "Pay"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def main(path: Path) -> None:
    rows, frames = [], []
    for s in SHEETS:
        try:
            d = pd.read_excel(path, s)
        except ValueError:
            continue
        frames.append(d)
        rows.append((s, d))
    rows.append(("All areas", pd.concat(frames) if frames else pd.DataFrame()))
    print("| Area | Lines | Checked | Correct | Wrong | Not in source | Missing | Error rate (95% CI) |")
    print("|---|---:|---:|---:|---:|---:|---:|---|")
    for name, d in rows:
        res = d.get("result", pd.Series(dtype=str)).fillna("").astype(str).str.strip()
        n = int((res != "").sum())
        k = {r: int((res == r).sum()) for r in ("Correct", "Wrong", "Not in source", "Missing")}
        err = k["Wrong"] + k["Not in source"]
        base = n - k["Missing"]
        lo, hi = wilson(err, base)
        rate = f"{err / base:.1%} ({lo:.1%}-{hi:.1%})" if base else "[results pending]"
        print(f"| {name} | {len(d)} | {n} | {k['Correct']} | {k['Wrong']} | {k['Not in source']} | "
              f"{k['Missing']} | {rate} |")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
