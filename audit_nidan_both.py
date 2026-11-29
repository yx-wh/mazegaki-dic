#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计二段动词是否应同时有现代形与古典形两个 st: 目标。

对每个 WC/WD/WE 行：
- 从 source / v2_dictionary 还原古典终止形
- 在七部辞典里确认终止形是二段动词
- 确认 st_targets 是现代的上一/下一/五段动词
- 两个词条正文互相提到对方时，视为同一 lexeme

输出:
    nidan_both.tsv          可自动设为 st_policy=both 的行
    build/nidan_both_audit.tsv  全量审计结果
    build/nidan_both_review.tsv 未确认行的可操作复核表
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

import lookup_v2 as lv

KANJI_RE = re.compile(r"[一-龯々]")
# 連用形末字 -> 対応する文語終止形末字。both の alt を head と同じ
# 漢字表記に揃えるためだけに使う。
TERMINAL_LAST = {
    "へ": "ふ", "ひ": "ふ", "ゑ": "う", "ゐ": "う",
    "え": "ゆ", "い": "ゆ",
    "け": "く", "げ": "ぐ", "せ": "す", "ぜ": "ず",
    "て": "つ", "で": "づ", "ね": "ぬ", "べ": "ぶ",
    "め": "む", "れ": "る",
    "き": "く", "ぎ": "ぐ", "し": "す", "じ": "ず",
    "ち": "つ", "ぢ": "づ", "に": "ぬ", "び": "ぶ",
    "み": "む", "り": "る",
}


def script_matched_classical(head: str, target: str) -> str:
    """漢字 head の both alt を漢字表記へ寄せる。

    例: 仕へ + つかう -> 仕ふ、仕上げ + しあぐ -> 仕上ぐ。
    純仮名 head や、対応する終止形末字が分からない語はそのまま。
    """
    if not KANJI_RE.search(head) or not target or KANJI_RE.search(target):
        return target
    last = TERMINAL_LAST.get(head[-1:], "")
    return head[:-1] + last if last else target


def terminal_from_source(row: dict[str, str], report: dict[str, dict[str, str]]) -> str:
    source = row.get("source", "")
    if source.startswith("旺文社:"):
        return source.split(":", 1)[1].strip()
    match = re.search(r"v2_(?:dictionary|audit):(\d+)", source)
    if match:
        item = report.get(match.group(1))
        if item:
            return (item.get("head") or "").strip()
    return ""


def strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text)


def main() -> int:
    ap = argparse.ArgumentParser(description="审计二段动词的双 st 目标")
    ap.add_argument("--master", default="bungo_master.csv")
    ap.add_argument("--v2-dictionary", default="build/v2_dictionary.tsv")
    ap.add_argument("--st-map", default="st_modern.tsv")
    ap.add_argument("--out", default="nidan_both.tsv")
    ap.add_argument("--audit", default="build/nidan_both_audit.tsv")
    ap.add_argument("--review", default="build/nidan_both_review.tsv")
    ap.add_argument("--dict", action="append", default=[])
    args = ap.parse_args()

    rows = list(csv.DictReader(Path(args.master).open(encoding="utf-8")))
    report: dict[str, dict[str, str]] = {}
    if Path(args.v2_dictionary).exists():
        with Path(args.v2_dictionary).open(encoding="utf-8", newline="") as fh:
            for item in csv.DictReader(fh, delimiter="\t"):
                line = (item.get("line") or "").strip()
                if line:
                    report[line] = item

    st_map: dict[str, str] = {}
    if Path(args.st_map).exists():
        with Path(args.st_map).open(encoding="utf-8", newline="") as fh:
            for item in csv.DictReader(fh, delimiter="\t"):
                old = (item.get("old") or "").strip()
                new = (item.get("new") or "").strip()
                if old and new:
                    st_map[old] = new

    items: list[tuple[dict[str, str], str]] = []
    for row in rows:
        if row.get("flags") not in ("WC", "WD", "WE"):
            continue
        # both は既に現代＋古典を持つ。classical は「現代形なし」と確定済みで、
        # ここで再度 both 候補にしない（あざへ の あざなう のような誤追加を防ぐ）。
        if row.get("st_policy") in ("both", "classical"):
            continue
        terminal = terminal_from_source(row, report)
        if not terminal or terminal == row.get("st_targets", ""):
            continue
        items.append((row, terminal))

    queries = {word for row, terminal in items for word in (terminal, row["st_targets"])}
    print(f"[info] items={len(items)} queries={len(queries)}")
    if args.dict:
        dicts = []
        for item in args.dict:
            name, _, path = item.partition("=")
            dicts.append((name.strip(), path.strip()))
    else:
        dicts = lv.DEFAULT_DICTS

    records: dict[str, dict[str, list[tuple[str, bool]]]] = {q: {} for q in queries}
    for name, path in dicts:
        if not Path(path).exists():
            continue
        found = lv.scan_dictionary(Path(path), queries)
        for query, bodies in found.items():
            records[query][name] = bodies
        print(f"[info] {name}: {sum(len(v) for v in found.values())} 命中")

    def bodies_for(word: str):
        for dictionary in records.get(word, {}).values():
            for body, _is_link in dictionary:
                yield body

    def classes_for(word: str) -> set[str]:
        classes: set[str] = set()
        for body in bodies_for(word):
            for _row, conjugation in lv.pos_hits(body):
                classes.add(conjugation)
        return classes

    def texts_for(word: str) -> str:
        return " ".join(strip_tags(body) for body in bodies_for(word))

    def docs_for(word: str) -> list[str]:
        return sorted(name for name, bodies in records.get(word, {}).items() if bodies)

    audit: list[dict[str, str]] = []
    confirmed: list[dict[str, str]] = []
    stats: Counter[str] = Counter()

    for row, terminal in items:
        modern = row.get("st_targets", "")
        terminal_classes = classes_for(terminal)
        modern_classes = classes_for(modern)
        terminal_docs = docs_for(terminal)
        modern_docs = docs_for(modern)
        suggested_st = ""
        action = ""

        if not terminal_classes:
            status = "terminal_no_pos"
            action = "check_terminal"
        elif (row["flags"] == "WC" and "上二" not in terminal_classes) or \
             (row["flags"] == "WD" and "下二" not in terminal_classes):
            status = "terminal_pos_mismatch"
            action = "check_terminal_pos"
        elif not modern_classes:
            # 有词头但没有抽出活用型时，先保留 target 让人核对；
            # 连词头都查不到（崇へ 的 崇う）才退回古典 terminal。
            status = "modern_no_pos"
            if modern_docs:
                suggested_st = modern
                action = "check_modern_pos"
            else:
                suggested_st = terminal
                action = "use_classical"
        elif not (modern_classes & {"上一", "下一", "五段"}):
            # 找到的 target 仍是文语二段。它可能只是同音的古典词，
            # 也可能是现代词的纯假名表记；两种都不应继续标成 modern。
            # target 本身可以保留，只把 policy 改成 classical。
            status = "modern_not_modern_verb"
            action = "set_policy_classical"
        else:
            terminal_text = texts_for(terminal)
            modern_text = texts_for(modern)
            if modern not in terminal_text and terminal not in modern_text:
                status = "no_crossref"
                action = "check_crossref"
            else:
                mapped = st_map.get(terminal)
                classical_st = script_matched_classical(
                    row["head"], mapped or terminal
                )
                if not mapped and terminal[-1:] in "ふひへ":
                    status = "needs_modernization"
                    action = "run_modernize_st"
                elif not mapped:
                    status = "confirmed"
                    action = "keep_single"
                else:
                    status = "confirmed"
                    action = "apply_both"
                if status == "confirmed" and classical_st != modern:
                    confirmed.append({
                        "head": row["head"],
                        "flags": row["flags"],
                        "st_targets": modern,
                        "st_target_alt": classical_st,
                    })

        stats[status] += 1
        audit.append({
            "head": row["head"],
            "flags": row["flags"],
            "terminal": terminal,
            "modern": modern,
            "suggested_st": suggested_st,
            "action": action,
            "terminal_classes": ",".join(sorted(terminal_classes)),
            "modern_classes": ",".join(sorted(modern_classes)),
            "terminal_docs": ",".join(terminal_docs),
            "modern_docs": ",".join(modern_docs),
            "status": status,
            "source": row.get("source", ""),
        })

    audit_path = Path(args.audit)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_fields = ["head", "flags", "terminal", "modern", "suggested_st",
                    "action", "terminal_classes", "modern_classes",
                    "terminal_docs", "modern_docs", "status", "source"]
    with audit_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=audit_fields,
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(audit)

    review_path = Path(args.review)
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_rows = [item for item in audit if item["status"] != "confirmed"]
    with review_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=audit_fields,
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(review_rows)

    out = Path(args.out)
    # 既存の確認済み mapping を保持する。final master に対して再実行しても、
    # st_policy=both の行が audit 対象から外れて表が空にならないようにする。
    mapping: dict[tuple[str, str], dict[str, str]] = {}
    if out.exists():
        with out.open(encoding="utf-8", newline="") as fh:
            for item in csv.DictReader(fh, delimiter="\t"):
                head = (item.get("head") or "").strip()
                flags = (item.get("flags") or "").strip()
                if head and flags:
                    mapping[(head, flags)] = item
    for item in confirmed:
        mapping[(item["head"], item["flags"])] = item

    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["head", "flags", "st_targets", "st_target_alt"],
            delimiter="\t",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(mapping[key] for key in sorted(mapping))

    print(f"[info] {out}: {len(mapping)} 条（今回確認 {len(confirmed)} 条）")
    print(f"[info] {audit_path}: {len(audit)} 条")
    print(f"[info] {review_path}: {len(review_rows)} 条（未确认）")
    for status, count in stats.most_common():
        print(f"  {status}={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
