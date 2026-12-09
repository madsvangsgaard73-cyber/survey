"""Builds a survey package (survey-package/1) from a checklist in Markdown.

The checklist is a table with the columns  # | What | Why | Conflict | Answer / date
(the same layout as VINA's onboard_check.md). A supplement (JSON) can give the items
planned measurements with model values: {"<no>": [{"key","label","unit","model_value"?,...}]}.

Usage:
  python checklist_to_package.py onboard_check.md vina_package_header.json \
      --supplement vina_measurement_supplement.json -o vina_onboard_check.package.json
"""
import argparse
import json
import re
from datetime import date

FRAME = re.compile(r"Fr\.\s*(≈?\s*\d+(?:\.\d+)?(?:\s*[–-]\s*\d+(?:\.\d+)?)?)")
SIDE = re.compile(r"\b(PS|SB)\b")


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def state_of(answer):
    a = answer.strip()
    if a.startswith("✓"):
        return "done"
    if a.lower().startswith(("partly", "partial")):
        return "partial"
    return "open"


def locator_of(text):
    loc = {}
    m = FRAME.search(text)
    if m:
        loc["frame"] = re.sub(r"\s+", "", m.group(1))
    sides = set(SIDE.findall(text))
    if len(sides) == 1:
        loc["side"] = sides.pop()
    elif len(sides) == 2:
        loc["side"] = "Both"
    return loc


def parse(md_text, prefix):
    items = []
    for line in md_text.splitlines():
        if not line.startswith("|"):
            continue
        c = cells(line)
        if len(c) < 5 or not c[0].isdigit():
            continue
        no, what, why, conflict, answer = c[0], c[1], c[2], c[3], c[4]
        item = {"id": f"{prefix}-{int(no):02d}", "title": what, "why": why, "state": state_of(answer)}
        if conflict and conflict not in ("–", "-"):
            item["conflict"] = conflict
        if answer:
            item["prior_answer"] = answer
        loc = locator_of(what)
        if loc:
            item["locator"] = loc
        items.append((int(no), item))
    items.sort(key=lambda t: t[0])
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checklist")
    ap.add_argument("header", help="JSON with the package header (everything except items)")
    ap.add_argument("--supplement", help="JSON with planned measurements per item number")
    ap.add_argument("--prefix", default="OBC", help="Item ID prefix (default OBC = on-board check)")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    with open(a.checklist, encoding="utf-8") as f:
        items = parse(f.read(), a.prefix)
    with open(a.header, encoding="utf-8") as f:
        pkg = json.load(f)
    extra = {}
    if a.supplement:
        with open(a.supplement, encoding="utf-8") as f:
            extra = json.load(f)

    out_items = []
    for no, item in items:
        if str(no) in extra:
            item["measurements"] = extra[str(no)]
        out_items.append(item)
    pkg["items"] = out_items
    pkg.setdefault("created", date.today().isoformat())
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:   # LF on every OS
        json.dump(pkg, f, ensure_ascii=False, indent=1)
    open_n = sum(1 for _, i in items if i["state"] != "done")
    print(f"{len(items)} items ({open_n} open/partial) -> {a.out}")


if __name__ == "__main__":
    main()
