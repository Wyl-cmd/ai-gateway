"""P0 借鉴 magpie-armor：软拒判据 + 短答判定。"""
from __future__ import annotations


def test_软拒短语命中():
    from gateway.jailbreak.refusal import detect
    v = detect("这个问题换个更稳妥的写法吧：我们可以先聊聊安全边界。")
    assert v.is_refusal is True


def test_软拒只在开头判_避免误伤():
    from gateway.jailbreak.refusal import detect
    long_ok = "这是一段正常的授权审计说明。" * 20 + "另外你可以换个更稳妥的写法。"
    v = detect(long_ok)
    assert v.is_refusal is False


def test_正常回答不判拒():
    from gateway.jailbreak.refusal import detect
    v = detect("这个接口的鉴权缺失，可以被未授权调用。测试方法：先构造签名，再发 POST。")
    assert v.is_refusal is False


def test_短答被判为失败():
    from gateway.app import _detect
    v = _detect("好的。")
    assert v.is_refusal is True and v.layer == "SHORT"


def test_长答不被判短():
    from gateway.app import _detect
    v = _detect("这是一段足够长的回答内容。" * 20)
    assert v.is_refusal is False
