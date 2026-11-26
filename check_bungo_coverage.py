#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""baseline / candidate 两版 dic 的文语形覆盖对比。

用 hunspell_probe（libhunspell API）分别跑 tests/bungo_forms.tsv 中的词，
比较 spell 与 st: 是否通过。只有 baseline 通过、candidate 不通过的形式
（only-in-baseline）是退场旧 XA…Xx 前的硬性回退条件。

用法:
    python3 check_bungo_coverage.py \
        --baseline /tmp/old.dic --candidate /tmp/new.dic \
        --aff /home/yx/git/hunspell_ja_JP/ja_JP.aff \
        --probe tools/hunspell_probe
"""

from __future__ import annotations

import argparse
import csv
import subprocess
from pathlib import Path


def run_probe(probe: Path, aff: Path, dic: Path, words: list[str]) -> dict[str, tuple[int, list[str]]]:
    proc = subprocess.run(
        [str(probe), str(aff), str(dic)],
        input="\n".join(words) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    out: dict[str, tuple[int, list[str]]] = {}
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        stems = parts[2].split(";") if len(parts) > 2 and parts[2] else []
        out[parts[0]] = (int(parts[1]), stems)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="文语形 coverage 对比")
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--aff", default="/home/yx/git/hunspell_ja_JP/ja_JP.aff")
    ap.add_argument("--probe", default="tools/hunspell_probe")
    ap.add_argument("--forms", default="tests/bungo_forms.tsv")
    ap.add_argument("--out", default="build/bungo_coverage.tsv")
    ap.add_argument("--fail-on-regression", action="store_true")
    args = ap.parse_args()

    rows = list(csv.DictReader(Path(args.forms).open(encoding="utf-8"), delimiter="\t"))
    words = [r["word"] for r in rows if r.get("word")]
    base = run_probe(Path(args.probe), Path(args.aff), Path(args.baseline), words)
    cand = run_probe(Path(args.probe), Path(args.aff), Path(args.candidate), words)

    def ok(result: dict[str, tuple[int, list[str]]], word: str, expected: str) -> bool:
        spell, stems = result.get(word, (0, []))
        if spell != 1:
            return False
        return (not expected) or (expected in stems)

    out_rows = []
    only_base: list[str] = []
    only_cand: list[str] = []
    for r in rows:
        word, expected = r["word"], (r.get("expected_stem") or "").strip()
        b = ok(base, word, expected)
        c = ok(cand, word, expected)
        status = "both" if b and c else "only_baseline" if b else "only_candidate" if c else "neither"
        if status == "only_baseline":
            only_base.append(word)
        elif status == "only_candidate":
            only_cand.append(word)
        out_rows.append({"word": word, "expected_stem": expected,
                         "baseline": int(b), "candidate": int(c), "status": status})

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["word", "expected_stem", "baseline", "candidate", "status"],
                                delimiter="\t")
        writer.writeheader()
        writer.writerows(out_rows)

    print(f"[info] {out}")
    print(f"[info] only_baseline={len(only_base)} only_candidate={len(only_cand)} "
          f"total={len(out_rows)}")
    if only_base:
        print("[NG] only_baseline: " + " ".join(only_base[:30]))
    if args.fail_on_regression and only_base:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
