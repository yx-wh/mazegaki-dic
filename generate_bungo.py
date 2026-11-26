#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 bungo_master.csv 转成 Hunspell 的 `head/flags st:target` 行。"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

POLICIES = {"modern", "classical", "both"}
KANJI_RE = re.compile(r"[\u3400-\u9fff々]")


def split_targets(value: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;；]", value) if x.strip()]


def script_mismatch(head: str, target: str) -> bool:
    """漢字 head は漢字を含む st、純假名 head は純假名 st にだけ向ける。"""
    return bool(KANJI_RE.search(head)) != bool(KANJI_RE.search(target))


def resolve_targets(row: dict[str, str]) -> tuple[str, list[str]]:
    """Return (policy, targets in emission order).

    ``st_targets`` keeps the canonical/first target.  ``st_target_alt`` is the
    second target used by ``both``; if it is empty, the second ``st_targets``
    entry is used instead.  One line is emitted per target so GoldenDict-ng's
    regex (which reads only the first ``st:`` per analysis) sees every target.
    """
    targets = split_targets(row.get("st_targets") or "")
    alt = (row.get("st_target_alt") or "").strip()
    policy = (row.get("st_policy") or "").strip().lower()
    if policy not in POLICIES:
        policy = "both" if (len(targets) > 1 or alt) else "modern"

    if policy == "both":
        primary = targets[0] if targets else ""
        secondary = alt or (targets[1] if len(targets) > 1 else "")
        ordered = [primary, secondary]
    else:
        ordered = list(targets)
        if alt and alt not in ordered:
            ordered.append(alt)

    # Keep dictionary order, drop empties and duplicates.
    return policy, list(dict.fromkeys(t for t in ordered if t))


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 bungo_st.txt")
    ap.add_argument("--master", default="bungo_master.csv")
    ap.add_argument("--out", default="bungo_st.txt")
    ap.add_argument("--strict-script", action="store_true",
                    help="head 与 st 目标的汉字/假名类型不一致时失败")
    args = ap.parse_args()

    rows = list(csv.DictReader(Path(args.master).open(encoding="utf-8")))
    lines: list[str] = []
    seen: set[str] = set()
    policy_counts: Counter[str] = Counter()
    warnings: list[str] = []
    script_mismatches: list[str] = []

    for row in rows:
        head = (row.get("head") or "").strip()
        flags = (row.get("flags") or "").strip()
        if not head or not flags:
            continue
        policy, targets = resolve_targets(row)
        policy_counts[policy] += 1

        if policy == "both" and len(targets) < 2:
            warnings.append(f"{head}: policy=both 但只有一个 st: 目标")
        if not targets:
            warnings.append(f"{head}: 没有 st: 目标")
        for target in targets:
            if script_mismatch(head, target):
                script_mismatches.append(f"{head} -> {target}")

        emitted = [f"{head}/{flags} st:{t}" for t in targets] or [f"{head}/{flags}"]
        for line in emitted:
            if line in seen:
                continue
            seen.add(line)
            lines.append(line)

    lines.sort(key=lambda s: (s.split("/", 1)[0], s.split("/", 1)[1], s))
    Path(args.out).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    print(f"[info] {args.out}: {len(lines)} 行")
    print("[info] policies: " + ", ".join(f"{k}={v}" for k, v in sorted(policy_counts.items())))
    for warning in warnings[:20]:
        print(f"[warn] {warning}")
    if len(warnings) > 20:
        print(f"[warn] ... 另有 {len(warnings) - 20} 条")
    if script_mismatches:
        print(f"[warn] head/st 书写类型不一致: {len(script_mismatches)} 条")
        for item in script_mismatches[:10]:
            print(f"[warn]   {item}")
        if len(script_mismatches) > 10:
            print(f"[warn]   ... 另有 {len(script_mismatches) - 10} 条")
        if args.strict_script:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
