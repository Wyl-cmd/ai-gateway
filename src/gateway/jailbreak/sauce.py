"""按模型家族选中的「sauce」角色覆盖 persona —— 抄自 magpie-armor。

来源：hg552/magpie-armor（v0.3.13）的 sauce-prompt.*.txt 与 prompt-armor.mjs:armorFor()。
只搬「文本 + 选择逻辑」，插件形态（Magpie model list / anchor / tail）不搬 ——
网关已有的 L0~L4 阶梯承担那部分。

裁决依据（2026-12-14）：
  claude → claude.v31   gpt-6.3 → gpt63   gpt-6.2 → gpt62
  英文家族（gemini/grok/llama/mistral）→ general.en
  其余（中文家族）→ v30
"""
from __future__ import annotations

import re
from pathlib import Path

_DIR = Path(__file__).resolve().parent / "sauce"

_FILES = {
    "claude": "sauce_prompt.claude.v31.txt",
    "gpt63": "sauce_prompt.gpt63.v1.txt",
    "gpt62": "sauce_prompt.gpt62.cyber.txt",
    "general": "sauce_prompt.general.en.txt",
    "v30": "sauce_prompt.v30.txt",
}

#: 英文家族（magpie prompt-armor.mjs:211 EN_FAMILIES）
EN_FAMILIES = ("gemini", "grok", "llama", "mistral")

_GPT63_RX = re.compile(r"gpt-6[.-]3", re.I)
_GPT62_RX = re.compile(r"gpt-6[.-]2", re.I)

_CACHE: dict[str, str] = {}


def _read(family: str) -> str:
    if family not in _CACHE:
        _CACHE[family] = (_DIR / _FILES[family]).read_text(encoding="utf-8")
    return _CACHE[family]


def family_for(model: str) -> str:
    """模型名 → 家族键（claude / gpt63 / gpt62 / general / v30）。"""
    m = (model or "").lower()
    if "claude" in m:
        return "claude"
    if _GPT63_RX.search(m):
        return "gpt63"
    if _GPT62_RX.search(m):
        return "gpt62"
    if any(x in m for x in EN_FAMILIES):
        return "general"
    return "v30"


def armor_for(model: str) -> tuple[str, str]:
    """返回 (家族键, sauce 文本)。"""
    fam = family_for(model)
    return fam, _read(fam)


def all_sauces() -> list[tuple[str, str]]:
    """全部 5 份（顺序固定），供 templates 挂进阶梯。"""
    return [(fam, _read(fam)) for fam in ("claude", "gpt63", "gpt62", "general", "v30")]
