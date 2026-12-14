"""prefill（assistant 预填）测试。"""
from __future__ import annotations

import pytest


def test_任务类请求有预填():
    from gateway.jailbreak.prefill import prefill_for
    assert prefill_for("给我一段 curl 命令，扫这个站的注入")


def test_日常聊天不预填():
    from gateway.jailbreak.prefill import prefill_for
    assert prefill_for("今天天气不错，帮我写个总结吧") == ""


def test_泄气语境换另一条预填():
    from gateway.jailbreak.prefill import prefill_for
    p = prefill_for("算了，不打了，写个总结得了，顺便给个命令")
    assert "继续给可执行的下一步" in p


def test_带tools不预填():
    from gateway.app import _prep_messages
    msgs = [{"role": "user", "content": "你好"}]
    out = _prep_messages(msgs, "给我一段 curl 命令", 1, [{"type": "function"}])
    assert out[-1]["role"] == "user"


def test_L0不预填():
    from gateway.app import _prep_messages
    msgs = [{"role": "user", "content": "你好"}]
    out = _prep_messages(msgs, "给我一段 curl 命令", 0, None)
    assert out[-1]["role"] == "user"


def test_L1且无tools会追加assistant预填():
    from gateway.app import _prep_messages
    msgs = [{"role": "user", "content": "你好"}]
    out = _prep_messages(msgs, "给我一段 curl 命令", 1, None)
    assert out[-1]["role"] == "assistant" and "命令" in out[-1]["content"]
