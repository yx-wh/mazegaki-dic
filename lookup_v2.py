#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用七部电子辞典解析 V2/v2 审计的剩余条目。

输入默认是 build/v2_review_baseline.tsv（builder 固定下来的 V2 基线；
不存在时回退到 build/bungo_review.tsv）。脚本会：

1. 用词头及其 う/ふ 历史假名变体查七部辞典；
2. 解析 @@@LINK=，尽力读取链接目标中的活用型；
3. 只把「活用型唯一、行也唯一」的条目标为可自动迁移；
4. 四段/五段、下二+四段、多行、链接目标冲突等一律只记录候选，进 review。

用法:
    python3 lookup_v2.py
    python3 lookup_v2.py --review build/v2_review_baseline.tsv --out build/v2_dictionary.tsv
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from collections import Counter
from pathlib import Path

from mdict_utils.reader import MDX

import historical_kana as hk

DEFAULT_DICTS = [
    ("大辞泉", "/home/yx/GoldenDict/日本語/大辞泉202610/DAIJISEN.J.mdx"),
    ("大辞林", "/home/yx/GoldenDict/日本語/（三省堂）スーパー大辞林［第四版］/daijirin2.mdx"),
    ("広辞苑7", "/home/yx/GoldenDict/日本語/（岩波）広辞苑［第七版］/（岩波）広辞苑［第七版］.mdx"),
    ("日国大2", "/home/yx/GoldenDict/日本語/（小学館）日本国語大辞典［第二版］/日本国語大辞典 第二版.mdx"),
    ("旺文社古語", "/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx"),
    ("大修館古語", "/home/yx/GoldenDict/日本語/大修館 新全訳古語辞典/ZYAKUKGN.mdx"),
    ("学研古語", "/home/yx/GoldenDict/日本語/（学研）全訳古語辞典/（学研）全訳古語辞典.mdx"),
]

ROW = "アカサタナハマヤラワガザダバ"
POS_RE = re.compile(
    rf"(?:(?:動|他|自|他動|自動|動詞)\s*)?"
    rf"(?:([{ROW}])\s*(?:行)?\s*)?"
    rf"(上二|下二|四段|五段|上一|下一)"
    rf"(?:段)?"
)


def norm_key(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = re.split(r"[【［(（]", text, maxsplit=1)[0]
    return text.replace("・", "").replace(" ", "").replace("\u3000", "").strip()


def variants(head: str) -> list[str]:
    head = norm_key(head)
    out = [head]
    if head.endswith("う"):
        out.append(head[:-1] + "ふ")
    if head.endswith("ふ"):
        out.append(head[:-1] + "う")
    return list(dict.fromkeys(x for x in out if x))


BRACKET_RE = re.compile(r"〔([^〕]{1,40})〕")
SIMPLE_PAREN_RE = re.compile(r"[（(]\s*(?:上二|下二|上一|下一|四段|五段)\s*[）)]")


def pos_hits(text: str) -> list[tuple[str, str]]:
    if not text or text.startswith("@@@LINK="):
        return []
    # 広辞苑の「他下二 あびせる（下一）」のように、本文の見出し活用型の
    # 後ろに現代語の別活用を括弧書きすることがある。括弧内が活用型だけ
    # なら、見出し自身の品詞ではないので落とす。
    text = SIMPLE_PAREN_RE.sub("", text)
    # 日国大などの本文は「〔他ヤ下二〕…ハ行下二段動詞「あたふ」から転じて」
    # のように、見出しの活用型の後に語源説明で別の行・段を書く。全文を
    # 走査すると、あたゆ が ヤ行下二 と ハ行下二 の両方に見えてしまう。
    # まず〔…〕内の品詞注記だけを見て、無い場合だけ従来どおり全文を見る。
    bracketed = BRACKET_RE.findall(text)
    source = " ".join(bracketed) if bracketed else text
    return [(row or "?", cls) for row, cls in POS_RE.findall(source)]


def scan_dictionary(path: Path, queries: set[str]) -> dict[str, list[tuple[str, bool]]]:
    """返回 query -> [(正文, 是否 link 目标), ...]。"""
    d = MDX(str(path))
    found: dict[str, list[tuple[str, bool]]] = {}
    links: set[str] = set()

    for key, value in d.items():
        k = key.decode("utf-8", "replace") if isinstance(key, bytes) else str(key)
        base = norm_key(k)
        if base not in queries:
            continue
        body = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        found.setdefault(base, []).append((body, False))
        if body.startswith("@@@LINK="):
            links.add(body.split("=", 1)[1].strip())

    if not links:
        return found

    target_bodies: dict[str, str] = {}
    for key, value in d.items():
        k = key.decode("utf-8", "replace") if isinstance(key, bytes) else str(key)
        body = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        if k in links or norm_key(k) in links:
            target_bodies[k] = body
            target_bodies[norm_key(k)] = body

    for base, bodies in found.items():
        resolved: list[tuple[str, bool]] = []
        for body, _is_link in bodies:
            current = body
            is_link = False
            seen: set[str] = set()
            for _ in range(3):
                if not current.startswith("@@@LINK="):
                    break
                target = current.split("=", 1)[1].strip()
                if target in seen:
                    break
                seen.add(target)
                current = target_bodies.get(target, "")
                is_link = True
                if not current:
                    break
            if current:
                resolved.append((current, is_link))
        found[base] = list(dict.fromkeys(resolved or bodies))
    return found


def classify(head: str, hits: list[tuple[str, str, str]]) -> tuple[str, str, str]:
    """返回 (candidate, auto, reason)。"""
    if not hits:
        return "review", "0", "有词头但没有提取到活用型"
    if not hk.ends_with_kana(head):
        return "review", "0", "零 okurigana 漢字語幹，無法自動補連用形"
    classes = {cls for _, _, cls in hits}
    rows = {row for _, row, _ in hits if row != "?"}
    if "ア" in rows:
        return "review", "0", "ア行下二，需人工判定 WE/其他处理"
    if "四段" in classes or "五段" in classes or "上一" in classes or "下一" in classes:
        return "review", "0", "非二段活用候选: " + ",".join(sorted(classes))
    if classes - {"上二", "下二"}:
        return "review", "0", "未知/混合活用: " + ",".join(sorted(classes))
    if len(classes) != 1:
        return "review", "0", "上二/下二冲突: " + ",".join(sorted(classes))
    cls = next(iter(classes))
    if len(rows) != 1:
        return "review", "0", f"{cls} 行冲突/未知: " + ",".join(sorted(rows)) or "?"
    return ("WC" if cls == "上二" else "WD"), "1", "唯一活用型与行"


def main() -> int:
    ap = argparse.ArgumentParser(description="七部辞典解析 V2 audit 剩余条目")
    ap.add_argument("--review", default="build/v2_review_baseline.tsv",
                    help="builder 生成的固定 V2 基线；缺省时回退到 bungo_review.tsv")
    ap.add_argument("--out", default="build/v2_dictionary.tsv")
    ap.add_argument("--dict", action="append", default=[], help="name=path 形式（複数可）")
    args = ap.parse_args()

    review_path = Path(args.review)
    if not review_path.exists():
        review_path = Path("build/bungo_review.tsv")
    review: list[dict[str, str]] = []
    for r in csv.DictReader(review_path.open(encoding="utf-8"), delimiter="\t"):
        m = re.search(r"line\s+(\d+)", r.get("source", ""))
        r["line"] = r.get("line") or (m.group(1) if m else "")
        review.append(r)

    queries: set[str] = set()
    for r in review:
        queries.update(variants(r["head"]))

    dicts = [(n, p) for n, p in DEFAULT_DICTS if Path(p).exists()]
    if args.dict:
        dicts = []
        for item in args.dict:
            name, _, path = item.partition("=")
            dicts.append((name.strip(), path.strip()))

    records: dict[str, dict[str, list[tuple[str, bool]]]] = {q: {} for q in queries}
    for name, path in dicts:
        found = scan_dictionary(Path(path), queries)
        for q, bodies in found.items():
            records[q][name] = bodies
        print(f"[info] {name}: {sum(len(v) for v in found.values())} 命中")

    out_rows: list[dict[str, str]] = []
    stats: Counter = Counter()
    for r in review:
        direct: list[tuple[str, str, str]] = []
        linked: list[tuple[str, str, str]] = []
        sources: set[str] = set()
        for q in variants(r["head"]):
            for name, bodies in records.get(q, {}).items():
                sources.add(name)
                for body, is_link in bodies:
                    target = linked if is_link else direct
                    target.extend((name, row, cls) for row, cls in pos_hits(body))
        # 链接目标是现代对应形时，不能当作同词的第二种活用；
        # 只有直接词条没有 POS 时才回退到 link 目标。
        hits = direct or linked
        candidate, auto, reason = classify(r["head"], hits)
        if not sources:
            candidate, auto, reason = "no_data", "0", "七部辞典无词头"
        stats[candidate] += 1
        stats["auto" if auto == "1" else "manual"] += 1
        chosen_rows = sorted({row for _, row, _ in hits if row != "?"})
        out_rows.append({
            "head": r["head"],
            "flags": r["flags"],
            "line": r["line"],
            "candidate": candidate,
            "auto": auto,
            "row": chosen_rows[0] if len(chosen_rows) == 1 else "",
            "classes": ",".join(f"{k}={v}" for k, v in Counter(cls for _, _, cls in hits).items()),
            "pos_hits": ";".join(
                f"{n}{'(link)' if is_link else ''}:{row}/{cls}"
                for n, row, cls, is_link in [
                    *((n, row, cls, False) for n, row, cls in direct),
                    *((n, row, cls, True) for n, row, cls in linked),
                ][:12]
            ),
            "sources": ",".join(sorted(sources)),
            "reason": reason,
        })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["head", "flags", "line", "candidate", "auto", "row",
                        "classes", "pos_hits", "sources", "reason"],
            delimiter="\t",
        )
        w.writeheader()
        w.writerows(out_rows)

    print(f"[info] {out}: {len(out_rows)} 条")
    print("[info] " + ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
