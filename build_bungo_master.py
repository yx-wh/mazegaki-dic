#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成文語词条源数据 bungo_master.csv。

数据来源:
    - 旺文社古語辞典 MDX 的見出し・品詞・活用表（歴史的仮名遣い）
    - ja_JP.part.txt 中已有的 XA/xA 形容詞条目（补充/校验）
    - build/v2_audit.tsv 中仅 V2/v2 的条目（未被 master 覆盖时进人工复核）
    - build/v2_dictionary.tsv 中七部辞典判定为 auto=1 的条目

旺文社は一つの見出しに複数の活用表を持つことがある（例: おそる は
ラ四・ラ上二・ラ下二）。ここでは <pos> ではなく各 popup 表の表頭を
正とし、表ごとに 1 行を生成する。

首期只输出:
    WA  文語形容詞（ク/シク共用）
    WC  文語上二段（ヤ行 い、ワ行 ゐ、ハ行 ひ）
    WD  文語下二段（ヤ行 え、ワ行 ゑ、ハ行 へ。ア行は WE）
    WE  文語ア行下二段（漢字語幹、得 など）
    W0  零 okurigana 漢字語幹（消/寝/隠寝/来経/言出 など、規則なし）

用法:
    python3 build_bungo_master.py \
        --part ja_JP.part.txt \
        --mdict '/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx' \
        --out bungo_master.csv \
        --review build/bungo_review.tsv \
        --v2-dictionary build/v2_dictionary.tsv
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

import historical_kana as hk

try:
    from mdict_utils.reader import MDX
except ImportError:  # pragma: no cover
    MDX = None  # type: ignore

POS_RE = re.compile(r"<pos[^>]*>(.*?)</pos>", re.S | re.I)
HEADWORD_RE = re.compile(r"<headword[^>]*class=\"([^\"]*)\"[^>]*>(.*?)</headword>", re.S | re.I)
TABLE_RE = re.compile(r"<table[^>]*class=\"[^\"]*popup[^\"]*\".*?</table>", re.S | re.I)
CELL_RE = re.compile(r"<t([hd])[^>]*>(.*?)</t\1>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>", re.S)
ST_RE = re.compile(r"st:(\S+)")

WD_STRIP = set("けげせぜてでねべめれへゑえ")
WC_STRIP = set("きぎしじちぢにびみりひいゐ")

# 零 okurigana 語幹でも、現代語形が別語になるものは古典形を st にする。
# 言出（ことづ）の現代「言い出す」は 言ひ出づ 由来で、別語。
# 来経（きふ）はハ下二の複合語。現代形きへるは辞書に無く、きえる は
# 別語「消える」なので、st は来経自身にする。
CLASSICAL_ONLY_ZERO = {"言出", "来経"}

# 現代語形が自動候補に出ないが、実在する零 okurigana 語幹の補完。
MANUAL_MODERN_ZERO = {"消": "消える"}

# 文語形から規則的に現代形を作れない語の補完（kana terminal -> modern）。
MANUAL_MODERN_BY_KANA: dict[str, str] = {
    # 在り得（ありう）の現代形。part の旧 V2 行を消しても st を保つ。
    "ありう": "ありうる",
}

# 文語形の辞書形が規則的な modern_*_candidates に出ない語。
# st: は「意味的な現代語」ではなく、辞典の見出しに合わせる。
# あがまえる は日国大の他ハ下一で、〓あがまふ〔他ハ下二〕。
MANUAL_BOTH_BY_KANA = {"あがまふ": ("あがまう", "あがまえる")}

# V2 が現代形 崇う を作ったが、五部辞典に 崇う は無く、古典形 崇ふ だけが
# 見出しにある。st_modern.tsv の 崇う→崇ふ に合わせて policy も古典へ寄せる。
# あざふ も同様で、理論上の現代形 あざえる は辞典に無い。同源の あざなう は
# 直接の下一段形ではないので st: にしない。
ST_POLICY_OVERRIDES = {
    ("崇へ", "WD"): "classical",
    ("あざへ", "WD"): "classical",
}

# table-less / V2 監査で個別に確定した行。
MANUAL_ROWS = [
    {
        "head": "あきさび",
        "reading": "あきさび",
        "lemma": "あきさぶ",
        "pos": "動詞",
        "conjugation": "上二",
        "st_targets": "あきさぶ",
        "st_policy": "classical",
        "st_target_alt": "",
        "flags": "WC",
        "source": "v2_audit:2661",
        "note": "あきさぶ バ行上二段; 大辞泉/大辞林/広辞苑",
    },
    {
        "head": "あふる",
        "reading": "あふる",
        "lemma": "あふる",
        "pos": "動詞",
        "conjugation": "四段",
        "st_targets": "あふる",
        "st_policy": "classical",
        "st_target_alt": "",
        "flags": "4A4I4E",
        "source": "v2_audit:7331",
        "note": "煽る ラ四段; st direct classical form",
    },
    {
        "head": "あふれ",
        "reading": "あふれ",
        "lemma": "あふれる",
        "pos": "動詞",
        "conjugation": "下二",
        "st_targets": "あふれる",
        "st_policy": "both",
        "st_target_alt": "あふる",
        "flags": "WD",
        "source": "v2_audit:7331",
        "note": "溢る ラ下二段; modern + classical st",
    },
    {
        "head": "あらけ",
        "reading": "あらけ",
        "lemma": "あらける",
        "pos": "動詞",
        "conjugation": "下二",
        "st_targets": "あらける",
        "st_policy": "both",
        "st_target_alt": "あらく",
        "flags": "WD",
        "source": "旺文社:あらく",
        "note": "散く カ下二段; modern + classical st",
        "replace": True,
    },
    {
        "head": "あらくれ",
        "reading": "あらくれ",
        "lemma": "あらくれる",
        "pos": "動詞",
        "conjugation": "下二",
        "st_targets": "あらくれる",
        "st_policy": "both",
        "st_target_alt": "あらくる",
        "flags": "WD",
        "source": "v2_audit:9394",
        "note": "荒くる ラ下二段; modern + classical st",
    },
]

# V2 終止形 -> 実際の連用形（規則的な _TO_I/_TO_E で届かないもの）。
V2_RENYOU_OVERRIDES = {
    "あがまう": "あがまへ",
    "あきさぶ": "あきさび",
    # 大辞林の「うりょう」は雨量にもリンクするが、大修館の
    # うれ・ふ【憂ふ・愁う】上二/下二が本来の古典形。上二だけを補う。
    "うりょう": "うれひ",
}

# 終止形末字 -> 上二段/下二段の連用形末字（V2 の review 去重用）
_TO_I = dict(zip("うくぐすずつづぬふぶむゆる", "いきぎしじちぢにひびみいり"))
_TO_E = dict(zip("うくぐすずつづぬふぶむゆる", "えけげせぜてでねへべめえれ"))


def parse_part(part_path: Path) -> tuple[set[str], dict[str, list[str]]]:
    normal: set[str] = set()
    morph: dict[str, list[str]] = defaultdict(list)
    with part_path.open(encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            headfield, _, rest = line.partition(" ")
            head, sep, _flags = headfield.partition("/")
            if not sep or not head:
                continue
            targets = ST_RE.findall(rest)
            if targets:
                morph[head].extend(targets)
            else:
                normal.add(head)
    return normal, morph


def resolve_normal(head: str, normal: set[str], morph: dict[str, list[str]],
                   seen: set[str] | None = None) -> str | None:
    if head in normal:
        return head
    if seen is None:
        seen = set()
    if head in seen:
        return None
    seen.add(head)
    for target in morph.get(head, ()):
        got = resolve_normal(target, normal, morph, seen)
        if got:
            return got
    return None


def choose_target(candidates: Iterable[str], normal: set[str],
                  morph: dict[str, list[str]]) -> str | None:
    for cand in candidates:
        got = resolve_normal(cand, normal, morph)
        if got:
            return got
    return None


def choose_modern_target(candidates: Iterable[str], normal: set[str],
                         morph: dict[str, list[str]], terminal: str) -> str | None:
    """候補が文語 terminal 自身に落ちた場合は「現代形なし」として扱う。"""
    got = choose_target(candidates, normal, morph)
    return got if got and got != terminal else None


def extract_headwords(html: str) -> tuple[str, str]:
    kana = kanji = ""
    for cls, raw in HEADWORD_RE.findall(html):
        if "かな" in cls and "現代かな" not in cls and not kana:
            kana = hk.clean_kana_head(raw)
        elif "表記" in cls and not kanji:
            kanji = hk.clean_kanji_head(raw)
    return kana, kanji


def extract_pos_texts(html: str) -> list[str]:
    out: list[str] = []
    for raw in POS_RE.findall(html):
        text = TAG_RE.sub("", raw).strip()
        if text:
            out.append(text)
    return out


def extract_tables(html: str) -> list[tuple[str, str]]:
    """返回 [(表頭の活用型, 連用形セル), ...]。

    表頭の 1 セル目が `形ク` / `ラ上二` / `ラ下二` など。`おそる` のように
    同じ見出しに複数の表がある場合は、すべて返す。
    """
    out: list[tuple[str, str]] = []
    for match in TABLE_RE.finditer(html):
        cells = CELL_RE.findall(match.group(0))
        if len(cells) < 14:
            continue
        texts = [TAG_RE.sub("", raw).strip() for _tag, raw in cells]
        label = texts[0]
        try:
            idx = texts.index("連用")
        except ValueError:
            continue
        if idx + 7 >= len(cells):
            continue
        out.append((label, hk.first_alt(cells[idx + 7][1])))
    return out


def classify_table(label: str) -> tuple[str, str] | None:
    """表頭から (pos_class, row) を返す。

    pos_class: 形容詞 / 上二 / 下二
    row: ク / シク / ア / カ / サ / タ / ナ / ハ / マ / ヤ / ラ / ワ / ガ / ザ / ダ / バ
    """
    if label.startswith("形ク"):
        return "形容詞", "ク"
    if label.startswith("形シク"):
        return "形容詞", "シク"
    m = re.match(r"^(.*?)(上二|下二)$", label)
    if m and m.group(1):
        return m.group(2), m.group(1)[-1]
    return None


def make_renyou(terminal: str, renyou_cell: str) -> str:
    if hk.ends_with_kana(terminal):
        return terminal[:-1] + renyou_cell
    return terminal


def norm_word(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return (text.replace("を", "お").replace("ゐ", "い").replace("ゑ", "え")
                .replace("ヰ", "イ").replace("ヱ", "エ")
                .replace("ぢ", "じ").replace("づ", "ず")
                .replace("ヂ", "ジ").replace("ヅ", "ズ"))


def renyou_candidates(terminal: str) -> list[str]:
    """V2 の終止形から上二/下二の連用形候補を作る（review 去重用）。"""
    if not hk.ends_with_kana(terminal):
        return []
    base, last = terminal[:-1], terminal[-1]
    out: list[str] = []
    if last in _TO_I:
        out.append(base + _TO_I[last])
    if last in _TO_E:
        out.append(base + _TO_E[last])
    return out


def build_covered(rows: list[dict[str, str]]) -> set[str]:
    covered: set[str] = set()
    for row in rows:
        for key in ("head", "reading", "lemma"):
            value = (row.get(key) or "").strip()
            if value:
                covered.add(norm_word(value))
    return covered


def build_rows(mdict_path: Path, normal: set[str], morph: dict[str, list[str]],
               review: list[dict[str, str]]) -> list[dict[str, str]]:
    if MDX is None:
        raise SystemExit("mdict-utils 未安装：pip3 install mdict-utils --break-system-packages")
    if not mdict_path.exists():
        raise SystemExit(f"MDX がありません: {mdict_path}")

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(head: str, reading: str, lemma: str, pos: str, conj: str,
            flags: str, source: str, note: str,
            st_policy: str = "modern", st_target_alt: str = "") -> None:
        if not head or not flags:
            return
        key = (head, flags)
        if key in seen:
            return
        seen.add(key)
        rows.append({
            "head": head,
            "reading": reading,
            "lemma": lemma,
            "pos": pos,
            "conjugation": conj,
            "st_targets": lemma,
            "st_policy": st_policy,
            "st_target_alt": st_target_alt,
            "flags": flags,
            "source": source,
            "note": note,
        })

    def review_add(head: str, flags: str, reason: str, source: str) -> None:
        review.append({"head": head, "flags": flags, "reason": reason, "source": source})

    for _key, value in MDX(str(mdict_path)).items():
        html = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        if html.startswith("@@@LINK="):
            continue
        pos_texts = extract_pos_texts(html)
        if not any(("形ク" in p or "形シク" in p or "上二" in p or "下二" in p)
                   for p in pos_texts):
            continue
        # 助動詞・接尾辞だけの項目は独立語ではないので対象外。
        if pos_texts and all(("助動" in p or "接尾" in p) for p in pos_texts):
            continue
        kana_term, kanji_term = extract_headwords(html)
        if not kana_term:
            continue
        tables = extract_tables(html)
        if not tables:
            # 旺文社が活用表を省略している規則動詞は、POS の行から連用形を推す。
            # 例外（カ変/サ変/ナ変/ラ変）はここに来ない前提で、上二段だけ扱う。
            m = re.search(r"([アカサタナハマヤラワガザダバ])上二", " ".join(pos_texts))
            if m:
                row = m.group(1)
                renyou_cell = "ゐ" if row == "ワ" else _TO_I.get(kana_term[-1], "")
                if renyou_cell:
                    renyou = make_renyou(kana_term, renyou_cell)
                    add(renyou, renyou, kana_term, "動詞", "上二",
                        "WC", f"旺文社:{kana_term}",
                        f"表なし; pos={','.join(pos_texts)}; table-less fallback",
                        st_policy="classical")
                    continue
            review_add(kanji_term or kana_term, "",
                       f"活用表が取れない (pos={','.join(pos_texts)})",
                       f"旺文社:{kana_term}")
            continue

        for label, renyou_cell in tables:
            cls = classify_table(label)
            if not cls:
                # ラ四 など首期対象外の表は無視する。
                continue
            pos_class, row = cls
            kana_renyou = make_renyou(kana_term, renyou_cell)
            kanji_renyou = make_renyou(kanji_term, renyou_cell) if kanji_term else ""
            note_pos = f"表={label}; pos={','.join(pos_texts)}"

            if pos_class == "形容詞":
                conj = row
                flags = "WA"
                mod_k = choose_modern_target(hk.modern_adjective_candidates(kanji_term, conj),
                                             normal, morph, kanji_term)
                mod_j = choose_modern_target(hk.modern_adjective_candidates(kana_term, conj),
                                             normal, morph, kana_term)
                manual = MANUAL_MODERN_BY_KANA.get(kana_term)
                if manual and manual in normal:
                    mod_j = manual
                lemma_k = mod_k or mod_j or kanji_term or kana_term
                lemma_j = mod_j or mod_k or kana_term or kanji_term
                policy = "modern" if (mod_k or mod_j) else "classical"
                if kanji_renyou:
                    add(kanji_renyou, kana_renyou, lemma_k, "形容詞", conj,
                        flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
                add(kana_renyou, kana_renyou, lemma_j, "形容詞", conj,
                    flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
                continue

            conj = pos_class
            if pos_class == "上二":
                if not kana_renyou or kana_renyou[-1] not in WC_STRIP:
                    review_add(kanji_term or kana_term, "WC",
                               f"上二段の連用形末尾が想定外: {kana_renyou}",
                               f"旺文社:{kana_term}")
                    continue
                flags = "WC"
            else:  # 下二
                if row == "ア":
                    # kana head「え」は FULLSTRIP が必要になるため使わない。
                    # 漢字語幹（得）にだけ 0->る/れ/よ を当てる。
                    if not kanji_renyou or not kanji_term or hk.ends_with_kana(kanji_term):
                        review_add(kanji_term or kana_term, "WE",
                                   "ア行下二段で漢字語幹の連用形を特定できない",
                                   f"旺文社:{kana_term}")
                        continue
                    flags = "WE"
                    mod_k = choose_modern_target(hk.modern_verb_candidates(kanji_term, conj),
                                                 normal, morph, kanji_term)
                    mod_j = choose_modern_target(hk.modern_verb_candidates(kana_term, conj),
                                                 normal, morph, kana_term)
                    manual = MANUAL_MODERN_BY_KANA.get(kana_term)
                    if manual:
                        mod_j = manual
                    lemma = mod_k or mod_j or kanji_term
                    policy = "modern" if (mod_k or mod_j) else "classical"
                    add(kanji_renyou, kana_renyou, lemma, "動詞", conj,
                        flags, f"旺文社:{kana_term}", f"{note_pos}; kana head skipped",
                        st_policy=policy)
                    continue
                if not kana_renyou or kana_renyou[-1] not in WD_STRIP:
                    review_add(kanji_term or kana_term, "WD",
                               f"下二段の連用形末尾が想定外: {kana_renyou}",
                               f"旺文社:{kana_term}")
                    continue
                flags = "WD"

            # 漢字語幹が「寝」のように仮名語尾を持たない場合、WD/WC の
            # 接尾辞規則は適用できない（kana head も一文字で FULLSTRIP が必要）。
            # 得 は WE の 0->る/れ/よ で別扱い済み。
            # それ以外は零 okurigana 表面詞として W0 で 1 行だけ追加する。
            if kanji_renyou and flags in ("WC", "WD") and not hk.ends_with_kana(kanji_renyou):
                mod_k = choose_target(hk.modern_verb_candidates(kanji_term, conj), normal, morph)
                mod_j = choose_target(hk.modern_verb_candidates(kana_term, conj), normal, morph)
                modern = mod_k or mod_j
                # 候補が head 自身なら現代形ではない（来経→来経 など）。
                if modern in (kanji_renyou, kana_renyou):
                    modern = ""
                manual = MANUAL_MODERN_ZERO.get(kanji_renyou) or MANUAL_MODERN_ZERO.get(kanji_term or "")
                if manual and manual in normal:
                    modern = manual
                if kanji_term in CLASSICAL_ONLY_ZERO:
                    target, policy = kanji_term, "classical"
                elif modern:
                    target, policy = modern, "modern"
                else:
                    target, policy = (kanji_term or kanji_renyou), "classical"
                add(kanji_renyou, kana_renyou, target, "動詞", conj,
                    "W0", f"旺文社:{kana_term}",
                    f"{note_pos}; zero-okurigana W0", st_policy=policy)
                continue

            both = MANUAL_BOTH_BY_KANA.get(kana_term)
            if both:
                primary, alt = both
                add(kana_renyou, kana_renyou, primary, "動詞", conj,
                    flags, f"旺文社:{kana_term}", f"{note_pos}; manual both",
                    st_policy="both", st_target_alt=alt)
                continue

            mod_k = choose_modern_target(hk.modern_verb_candidates(kanji_term, conj),
                                         normal, morph, kanji_term)
            mod_j = choose_modern_target(hk.modern_verb_candidates(kana_term, conj),
                                         normal, morph, kana_term)
            manual = MANUAL_MODERN_BY_KANA.get(kana_term)
            if manual and manual in normal:
                mod_j = manual
            lemma_k = mod_k or mod_j or kanji_term or kana_term
            lemma_j = mod_j or mod_k or kana_term or kanji_term
            policy = "modern" if (mod_k or mod_j) else "classical"
            if kanji_renyou:
                add(kanji_renyou, kana_renyou, lemma_k, "動詞", conj,
                    flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
            add(kana_renyou, kana_renyou, lemma_j, "動詞", conj,
                flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)

    return rows


V2_ROW_RE = re.compile(r":([^/;]+)/(上二|下二)(?:;|$)")


def load_v2_auto(path: Path, normal: set[str], morph: dict[str, list[str]],
                 existing_heads: set[str]) -> tuple[list[dict[str, str]], Counter[str]]:
    """把 lookup_v2.py 的 auto=1 条目转成 master 行。

    输入 head 是 V2 終止形，master 需要的是連用形。只有「末字可推、
    行唯一、未与现有 head 冲突」的条目才会生成；零 okurigana（出来得、
    有り得、纏き寝 など）和其他异常留给人工 review。
    """
    if not path.exists():
        return [], Counter({"missing": 1})

    out: list[dict[str, str]] = []
    skipped: Counter[str] = Counter()
    with path.open(encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh, delimiter="\t"):
            if (item.get("auto") or "").strip() != "1":
                continue
            head = (item.get("head") or "").strip()
            flags = (item.get("candidate") or "").strip()
            if flags not in ("WC", "WD"):
                skipped["candidate"] += 1
                continue
            if not head or not hk.ends_with_kana(head):
                skipped["zero-okurigana"] += 1
                continue

            row = (item.get("row") or "").strip()
            if not row:
                rows_found = {
                    m.group(1)
                    for m in V2_ROW_RE.finditer(item.get("pos_hits") or "")
                    if m.group(1) != "?"
                }
                if len(rows_found) != 1:
                    skipped["row"] += 1
                    continue
                row = next(iter(rows_found))

            # V2 的 part.txt 用現代仮名で ハ行終止 -う を書くが、文語の
            # 連用形は -ひ/-へ。現代仮名の -い/-え のままではヤ行の
            # WC/WD 規則（い→ゆる、え→ゆる）と衝突するため、ここで
            # 歴史仮名の終止 -ふ に戻してから WC/WD を適用する。
            source_head = head
            historical = False
            if row == "ハ" and head.endswith("う"):
                head = head[:-1] + "ふ"
                historical = True

            conj = "上二" if flags == "WC" else "下二"
            last = head[-1]
            if flags == "WC":
                last_renyou = "ゐ" if row == "ワ" and last == "う" else _TO_I.get(last, "")
            else:
                last_renyou = "ゑ" if row == "ワ" and last == "う" else _TO_E.get(last, "")
            if not last_renyou:
                skipped["ending"] += 1
                continue

            renyou = head[:-1] + last_renyou
            if norm_word(renyou) in existing_heads:
                skipped["collision"] += 1
                continue

            modern = choose_modern_target(hk.modern_verb_candidates(head, conj),
                                          normal, morph, head)
            # ハ行の辞書見出しは現代仮名の -う（あざう）で、文語形は
            # 歴史仮名の -ふ（あざふ）。head は歴史連用形、st: は辞書の
            # 現代仮名見出しに合わせる。
            lemma = source_head if historical else (modern or head)
            out.append({
                "head": renyou,
                "reading": renyou if not re.search(r"[一-龯]", renyou) else "",
                "lemma": lemma,
                "pos": "動詞",
                "conjugation": conj,
                "st_targets": lemma,
                "st_policy": "modern" if (historical or modern) else "classical",
                "st_target_alt": "",
                "flags": flags,
                "source": f"v2_dictionary:{item.get('line', '')}",
                "note": f"V2 auto; {item.get('classes', '')}; sources={item.get('sources', '')}"
                        + ("; historical-kana" if historical else ""),
            })
            existing_heads.add(norm_word(renyou))
    return out, skipped


def modernize_h_row_st(rows: list[dict[str, str]]) -> int:
    """ハ行文語行の st: を辞書見出しの現代仮名形へ揃える。

    文語の連用形は ``あざへ``（歴史仮名）、辞書の見出しは ``あざう``
    （現代仮名）。旺文社から既に作られている行が ``st:あざふ`` のまま
    残ることがあるので、同じ語の st を ``あざう`` に直す。
    既に現代語の辞書形（``あたえる`` など）が入っている行は触らない。
    """
    updated = 0
    for row in rows:
        if row.get("flags") not in ("WC", "WD"):
            continue
        head = row.get("head", "")
        if not head.endswith(("ひ", "へ")):
            continue
        current = row.get("st_targets", "")
        if not current.endswith("ふ"):
            continue
        # 漢字を含む head は「悔ふ」「捫ふ」のように、そのままが実際の
        # 見出し。機械的に -う へ変えると存在しない「捫う」を作るので、
        # 純仮名の H 行だけを現代仮名へ寄せる。
        if re.search(r"[一-龯]", current):
            continue
        target = head[:-1] + "う"
        if current != target:
            updated += 1
        row["lemma"] = target
        row["st_targets"] = target
        row["st_policy"] = "modern"
        row["st_target_alt"] = ""
    return updated


def apply_st_map(rows: list[dict[str, str]], path: Path) -> int:
    """把 st: 目标按 modernize_st.py 的现代假名映射表归一。"""
    if not path.exists():
        return 0

    mapping: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh, delimiter="\t"):
            old = (item.get("old") or "").strip()
            new = (item.get("new") or "").strip()
            if old and new and old != new:
                mapping[old] = new

    updated = 0
    for row in rows:
        changed = False
        for field in ("st_targets", "st_target_alt"):
            value = (row.get(field) or "").strip()
            if not value:
                continue
            parts = [part.strip() for part in re.split(r"[;；]", value) if part.strip()]
            mapped = [mapping.get(part, part) for part in parts]
            new_value = ";".join(dict.fromkeys(mapped))
            if new_value != value:
                row[field] = new_value
                changed = True
        if changed:
            old_target = (row.get("lemma") or "").strip()
            row["lemma"] = mapping.get(old_target, old_target)
            updated += 1
    return updated


def apply_both_map(rows: list[dict[str, str]], path: Path) -> int:
    """把 audit_nidan_both.py 确认的双 st 目标应用到 master 行。"""
    if not path.exists():
        return 0

    mapping: dict[tuple[str, str], tuple[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh, delimiter="\t"):
            head = (item.get("head") or "").strip()
            flags = (item.get("flags") or "").strip()
            modern = (item.get("st_targets") or "").strip()
            classical = (item.get("st_target_alt") or "").strip()
            if head and flags and modern and classical:
                mapping[(head, flags)] = (modern, classical)

    updated = 0
    for row in rows:
        key = (row.get("head", ""), row.get("flags", ""))
        pair = mapping.get(key)
        if not pair:
            continue
        modern, classical = pair
        if row.get("st_targets") != modern or classical == modern:
            continue
        row["st_policy"] = "both"
        row["st_target_alt"] = classical
        updated += 1
    return updated


def load_nidan_manual(path: Path, rows: list[dict[str, str]],
                      existing: set[tuple[str, str]]) -> Counter[str]:
    """读取人工复核 nidan_manual.tsv，补入确认过的二段/零 okurigana 行。

    文件列:
        renyou  flags  conjugation  st_targets  source  note
    `renyou` 已经是历史假名连用形；W0 时直接写词形。st_targets 只写
    辞典实际 head，不从释义里的现代同义词推。
    """
    counts: Counter[str] = Counter()
    if not path.exists():
        return counts
    with path.open(encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh, delimiter="\t"):
            head = (item.get("renyou") or "").strip()
            flags = (item.get("flags") or "").strip()
            if not head or flags not in ("WC", "WD", "WE", "W0"):
                counts["invalid"] += 1
                continue
            key = (head, flags)
            if key in existing:
                counts["duplicate"] += 1
                continue
            conjugation = (item.get("conjugation") or "").strip()
            target = (item.get("st_targets") or "").strip() or head
            source = (item.get("source") or "").strip()
            note = (item.get("note") or "").strip()
            rows.append({
                "head": head,
                "reading": head if not re.search(r"[一-龯]", head) else "",
                "lemma": target,
                "pos": "動詞",
                "conjugation": conjugation,
                "st_targets": target,
                "st_policy": "classical",
                "st_target_alt": "",
                "flags": flags,
                "source": source or "nidan_manual",
                "note": note,
            })
            existing.add(key)
            counts[flags] += 1
    return counts


def augment_from_part(part_path: Path, rows: list[dict[str, str]],
                      normal: set[str], morph: dict[str, list[str]]) -> None:
    """补上 part.txt 中 XA/xA 的形容詞，防止 MDX 漏收。"""
    seen = {(r["head"], r["flags"]) for r in rows}
    with part_path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            headfield = line.split(" ", 1)[0]
            head, sep, flags = headfield.partition("/")
            if not sep or not head.endswith("し"):
                continue
            pairs = {flags[i:i + 2] for i in range(0, len(flags) - 1, 2)}
            if "XA" in pairs:
                conj = "ク"
            elif "xA" in pairs:
                conj = "シク"
            else:
                continue
            renyou = head[:-1] + ("く" if conj == "ク" else "しく")
            target = choose_target(hk.modern_adjective_candidates(head, conj), normal, morph)
            if not target:
                continue
            key = (renyou, "WA")
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "head": renyou,
                "reading": renyou if not re.search(r"[一-龯]", renyou) else "",
                "lemma": target,
                "pos": "形容詞",
                "conjugation": conj,
                "st_targets": target,
                "st_policy": "modern",
                "st_target_alt": "",
                "flags": "WA",
                "source": f"part.txt:{line_no}",
                "note": "part.txt XA/xA supplement",
            })


def is_covered_v2(head: str, covered: set[str]) -> bool:
    if norm_word(head) in covered:
        return True
    override = V2_RENYOU_OVERRIDES.get(head)
    if override and norm_word(override) in covered:
        return True
    candidates = list(renyou_candidates(head))
    # V2 的 part.txt 多用現代仮名，但旺文社の既存行はハ行を歴史仮名
    # -ひ/-へ で持つ。両方を coverage 判定に含めないと、同じ語を
    # auto 側でもう一度追加してしまう。
    if head.endswith("う"):
        base = head[:-1]
        candidates.extend((base + "ひ", base + "へ", base + "ふ"))
    return any(norm_word(c) in covered for c in candidates)


def collect_review_from_v2(review_path: Path, review: list[dict[str, str]],
                           covered: set[str], detail_path: Path | None = None) -> None:
    if not review_path.exists():
        return

    details: dict[str, dict[str, str]] = {}
    if detail_path and detail_path.exists():
        with detail_path.open(encoding="utf-8", newline="") as fh:
            for item in csv.DictReader(fh, delimiter="\t"):
                head = (item.get("head") or "").strip()
                if head:
                    details[head] = item

    with review_path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            if row.get("category") != "only_v2":
                continue
            head = row.get("head", "")
            if is_covered_v2(head, covered):
                continue
            detail = details.get(head, {})
            review.append({
                "head": head,
                "flags": row.get("flags", ""),
                "candidate": detail.get("candidate", ""),
                "row": detail.get("row", ""),
                "classes": detail.get("classes", ""),
                "pos_hits": detail.get("pos_hits", ""),
                "reason": detail.get("reason", "") or row.get("reason", "")
                          or "V2 单独，需要人工判定上二/下二",
                "source": f"v2_audit line {row.get('line', '')}",
            })


def dedupe_review(review: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, str]] = []
    for row in review:
        key = (row.get("head", ""), row.get("flags", ""), row.get("reason", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 bungo_master.csv")
    ap.add_argument("--part", default="ja_JP.part.txt")
    ap.add_argument("--mdict", default="/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx")
    ap.add_argument("--out", default="bungo_master.csv")
    ap.add_argument("--review", default="build/bungo_review.tsv")
    ap.add_argument("--review-baseline", default="build/v2_review_baseline.tsv",
                    help="未被 MDX/手工行覆盖的 V2 基线，供 lookup_v2.py 读取")
    ap.add_argument("--v2-audit", default="build/v2_audit.tsv")
    ap.add_argument("--v2-dictionary", default="build/v2_dictionary.tsv",
                    help="lookup_v2.py 的七部辞典判定结果；auto=1 条目自动迁移")
    ap.add_argument("--st-map", default="st_modern.tsv",
                    help="modernize_st.py 生成的 st: 现代假名映射")
    ap.add_argument("--both-map", default="nidan_both.tsv",
                    help="audit_nidan_both.py 确认的二段动词双 st 目标")
    ap.add_argument("--nidan-manual", default="nidan_manual.tsv",
                    help="人工复核确认的二段/零 okurigana 行")
    args = ap.parse_args()

    part_path = Path(args.part)
    normal, morph = parse_part(part_path)
    review: list[dict[str, str]] = []
    rows = build_rows(Path(args.mdict), normal, morph, review)
    augment_from_part(part_path, rows, normal, morph)
    existing = {(r["head"], r["flags"]) for r in rows}
    for row in MANUAL_ROWS:
        key = (row["head"], row["flags"])
        data = {k: v for k, v in row.items() if k != "replace"}
        if key in existing:
            if row.get("replace"):
                for current in rows:
                    if (current["head"], current["flags"]) == key:
                        current.update(data)
                        break
            continue
        rows.append(data)
        existing.add(key)

    nidan_counts = load_nidan_manual(Path(args.nidan_manual), rows, existing)

    # 这份覆盖集合不含 V2 auto，用来固定 lookup_v2.py 的输入规模；
    # 否则 builder 先跑一遍后，review 缩小，lookup 会只看到剩余手工条目。
    covered_before_auto = build_covered(rows)
    existing_heads = {norm_word(r["head"]) for r in rows}
    v2_rows, v2_skipped = load_v2_auto(Path(args.v2_dictionary), normal, morph,
                                       existing_heads)
    for row in v2_rows:
        key = (row["head"], row["flags"])
        if key in existing:
            continue
        rows.append(row)
        existing.add(key)

    st_updated = modernize_h_row_st(rows)
    st_mapped = apply_st_map(rows, Path(args.st_map))
    both_applied = apply_both_map(rows, Path(args.both_map))
    for row in rows:
        policy = ST_POLICY_OVERRIDES.get((row["head"], row["flags"]))
        if policy:
            row["st_policy"] = policy
    covered = build_covered(rows)
    collect_review_from_v2(Path(args.v2_audit), review, covered,
                           Path(args.v2_dictionary))
    review = dedupe_review(review)

    baseline_review: list[dict[str, str]] = []
    collect_review_from_v2(Path(args.v2_audit), baseline_review, covered_before_auto,
                           Path(args.v2_dictionary))
    baseline_review = dedupe_review(baseline_review)

    rows.sort(key=lambda r: (r["flags"], r["head"]))
    out = Path(args.out)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "head", "reading", "lemma", "pos", "conjugation",
            "st_targets", "st_policy", "st_target_alt", "flags", "source", "note",
        ], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    rev = Path(args.review)
    rev.parent.mkdir(parents=True, exist_ok=True)
    review_fields = ["head", "flags", "candidate", "row", "classes", "pos_hits",
                     "reason", "source"]
    with rev.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=review_fields,
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(review)

    baseline = Path(args.review_baseline)
    baseline.parent.mkdir(parents=True, exist_ok=True)
    with baseline.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=review_fields,
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(baseline_review)

    counts = Counter(r["flags"] for r in rows)
    print(f"[info] master: {out} ({len(rows)} 行) {dict(sorted(counts.items()))}")
    print(f"[info] v2 auto: {len(v2_rows)} 行"
          + (f", skipped={dict(v2_skipped)}" if v2_skipped else ""))
    print(f"[info] nidan manual: {sum(nidan_counts.values())} 行"
          + (f", {dict(nidan_counts)}" if nidan_counts else ""))
    print(f"[info] ハ行 st normalized: {st_updated} 行")
    print(f"[info] st map applied: {st_mapped} 行")
    print(f"[info] both map applied: {both_applied} 行")
    print(f"[info] review: {rev} ({len(review)} 行)")
    print(f"[info] v2 baseline: {baseline} ({len(baseline_review)} 行)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
