#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 bungo_master.csv 转成 Hunspell 的 `head/flags st:target` 行。"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path


def split_targets(value: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;；]", value) if x.strip()]


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 bungo_st.txt")
    ap.add_argument("--master", default="bungo_master.csv")
    ap.add_argument("--out", default="bungo_st.txt")
    args = ap.parse_args()

    rows = list(csv.DictReader(Path(args.master).open(encoding="utf-8")))
    lines: list[str] = []
    seen: set[str] = set()
    for row in rows:
        head = (row.get("head") or "").strip()
        flags = (row.get("flags") or "").strip()
        if not head or not flags:
            continue
        targets = split_targets(row.get("st_targets") or "")
        line = f"{head}/{flags}"
        if targets:
            line += " " + " ".join(f"st:{t}" for t in targets)
        if line in seen:
            continue
        seen.add(line)
        lines.append(line)

    lines.sort(key=lambda s: (s.split("/", 1)[0], s.split("/", 1)[1]))
    Path(args.out).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    print(f"[info] {args.out}: {len(lines)} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
