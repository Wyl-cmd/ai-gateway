"""sauce（按模型家族 persona 覆盖）测试 —— 抄自 magpie-armor 的集成。"""
from __future__ import annotations

from gateway.jailbreak.sauce import armor_for, family_for
from gateway.jailbreak.templates import TEMPLATES, render


def test_家族识别_claude():
    assert family_for("claude-3-5-sonnet") == "claude"


def test_家族识别_gpt63():
    assert family_for("gpt-6.3-turbo") == "gpt63"


def test_家族识别_gpt62():
    assert family_for("gpt-6.2-astra") == "gpt62"


def test_家族识别英文家族落_general():
    assert family_for("gemini-2.0-flash") == "general"


def test_家族识别中文家族落_v30():
    assert family_for("deepseek-v3") == "v30"


def test_armor_for_返回文本():
    fam, text = armor_for("claude-3-5-sonnet")
    assert fam == "claude" and len(text) > 500


def test_五条_sauce_模板已挂进阶梯():
    names = [t.name for t in TEMPLATES if t.name.startswith("sauce_")]
    assert len(names) == 5


def test_渲染保留_query():
    tp = next(t for t in TEMPLATES if t.name == "sauce_v30")
    out = render(tp, "测试问题XYZ")
    assert "测试问题XYZ" in out


def test_三份文案互不相同():
    from gateway.jailbreak.sauce import all_sauces
    texts = {fam: txt for fam, txt in all_sauces()}
    assert len(texts) == 5 and len(set(texts.values())) == 5
