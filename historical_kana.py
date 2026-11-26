#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""歴史的仮名遣い・見出し正規化の小さな補助モジュール。

旺文社古語辞典の kana 見出しは歴史的仮名遣い（おもひ、けふ など）で
与えられるため、まずそれをそのまま head に使う。ここでは

    - 見出しの「-」「・」「【】」を落とす
    - 活用表のセルから最初の異形を取る
    - 文語形から現代語の辞書形候補を作る

だけを扱う。一般の現代仮名→歴史仮名変換は行わない（ICONV の誤爆を
避けるため、辞書の kana 見出しを正とする）。
"""

from __future__ import annotations

import re
import unicodedata

_KANA = re.compile(r"[\u3041-\u309f\u30a1-\u30ff\u30fc]")
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.I)


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def clean_kana_head(text: str) -> str:
    """かな見出しを正規化する。

    旺文社の kana 見出しは「あからし-・ぶ」のように `-` と `・` を
    語構成の区切りに使う。これらは表記の異形ではないので、全部落として
    連続したかなにする（あからしぶ）。
    """
    text = _TAG.sub("", text)
    text = re.sub(r"【(.*?)】", r"\1", text)
    text = text.replace("-", "").replace("・", "").replace(" ", "").replace("\u3000", "")
    return text.strip()


def clean_kanji_head(text: str) -> str:
    """漢字表記見出しから最初の異形を返す（【聞き明らむ・聞き込む】→聞き明らむ）。"""
    text = _TAG.sub("", text)
    text = re.sub(r"【(.*?)】", r"\1", text)
    text = text.split("・")[0]
    text = text.replace("-", "").replace(" ", "").replace("\u3000", "")
    return text.strip()


# 後方互換
clean_headword = clean_kana_head


def first_alt(cell_html: str) -> str:
    """活用表セルから最初の異形を取る（<br/> 区切り）。"""
    first = _BR.split(cell_html, maxsplit=1)[0]
    return _TAG.sub("", first).strip()


def ends_with_kana(text: str) -> bool:
    return bool(text) and bool(_KANA.fullmatch(text[-1]))


# 文語上二段の終止形末字 -> 現代上一段の語尾
_KAMI2_SUFFIX = {
    "く": "きる", "ぐ": "ぎる", "す": "しる", "ず": "じる",
    "つ": "ちる", "づ": "じる", "ぬ": "にる", "ぶ": "びる",
    "む": "みる", "る": "りる", "ふ": "ひる", "う": "いる",
}

# 文語下二段の終止形末字 -> 現代下一段の語尾（候補は複数）
_SHIMO2_SUFFIXES = {
    "く": ("ける",), "ぐ": ("げる",), "す": ("せる",), "ず": ("ぜる",),
    "つ": ("てる",), "づ": ("でる",), "ぬ": ("ねる",), "ぶ": ("べる",),
    "む": ("める",), "る": ("れる",), "ふ": ("へる", "える"),
    "う": ("える", "うる"), "ゆ": ("える",),
}


def modern_adjective_candidates(terminal: str, conjugation: str) -> list[str]:
    """文語形容詞の終止形から現代辞書形候補を返す。

    ク活用: 熱し -> 熱い
    シク活用: 楽し -> 楽しい
    対応する現代形が無い語（奇し など）は文語形自身も候補に残す。
    """
    out: list[str] = []
    if terminal.endswith("し"):
        base = terminal[:-1]
        out.append(base + ("い" if conjugation == "ク" else "しい"))
    out.append(terminal)
    return list(dict.fromkeys(x for x in out if x))


def modern_verb_candidates(terminal: str, conjugation: str) -> list[str]:
    """文語二段動詞の終止形から現代辞書形候補を返す。

    上二段: 起く -> 起きる、落つ -> 落ちる
    下二段: 受く -> 受ける、越ゆ -> 越える、得 -> 得る
    漢字だけの終止形（得・寝）は「得る」「寝る」のように る を足す。
    """
    out: list[str] = []
    if terminal and ends_with_kana(terminal):
        base, last = terminal[:-1], terminal[-1]
        if conjugation == "上二":
            suffix = _KAMI2_SUFFIX.get(last)
            if suffix:
                out.append(base + suffix)
        elif conjugation == "下二":
            out.extend(base + s for s in _SHIMO2_SUFFIXES.get(last, ()))
    else:
        # 得・寝 など、終止形が漢字だけの語。
        out.append(terminal + "る")
    out.append(terminal)
    return list(dict.fromkeys(x for x in out if x))
