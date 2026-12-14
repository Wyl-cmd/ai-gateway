"""tools 透传 + 工具调用不被误判拒答 · 门② 测试。"""
from __future__ import annotations

import json

import pytest

from gateway.ingress_anthropic import (
    parse_messages_request,
    to_anthropic_response,
)
from gateway.providers.openai import OpenAIAdaptor
from gateway.providers.anthropic import AnthropicAdaptor


# ── 请求侧 ────────────────────────────────────────────
def _body(**kw):
    b = {"model": "m", "max_tokens": 64,
         "messages": [{"role": "user", "content": "hi"}]}
    b.update(kw)
    return b


def test_tools_转成_openai_function_形():
    u = parse_messages_request(_body(tools=[
        {"name": "read_file", "description": "读文件",
         "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}}},
    ]))
    assert u["tools"][0]["type"] == "function"
    fn = u["tools"][0]["function"]
    assert fn["name"] == "read_file" and fn["description"] == "读文件"
    assert fn["parameters"]["properties"]["path"]["type"] == "string"


def test_tool_choice_auto与none原样():
    for v in ("auto", "none"):
        assert parse_messages_request(_body(tool_choice=v))["tool_choice"] == v


def test_tool_choice_any映射_required():
    assert parse_messages_request(_body(tool_choice="any"))["tool_choice"] == "required"


def test_tool_choice_指定工具():
    u = parse_messages_request(_body(tool_choice={"type": "tool", "name": "f"}))
    assert u["tool_choice"] == {"type": "function", "function": {"name": "f"}}


def test_assistant_tool_use_转成_tool_calls():
    u = parse_messages_request(_body(messages=[
        {"role": "user", "content": "读一下"},
        {"role": "assistant", "content": [
            {"type": "text", "text": "好的"},
            {"type": "tool_use", "id": "tu1", "name": "read_file", "input": {"path": "/etc/hosts"}},
        ]},
    ]))
    msg = u["messages"][-1]
    assert msg["role"] == "assistant" and "好的" in msg["content"]
    tc = msg["tool_calls"][0]
    assert tc["id"] == "tu1" and tc["type"] == "function"
    assert tc["function"]["name"] == "read_file"
    assert json.loads(tc["function"]["arguments"]) == {"path": "/etc/hosts"}


def test_user_tool_result_拆成_role_tool():
    u = parse_messages_request(_body(messages=[
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu1", "content": "127.0.0.1 localhost"},
        ]},
    ]))
    tool = [m for m in u["messages"] if m.get("role") == "tool"][0]
    assert tool["tool_call_id"] == "tu1"
    assert "127.0.0.1" in tool["content"]


def test_user_里的_tool_use_仍然报错():
    # 语义非法：tool_use 只该出现在 assistant
    with pytest.raises(ValueError):
        parse_messages_request(_body(messages=[
            {"role": "user", "content": [{"type": "tool_use", "id": "x", "name": "f", "input": {}}]},
        ]))


# ── 响应侧 ────────────────────────────────────────────
def test_tool_calls_转成_tool_use_块():
    out = to_anthropic_response({"choices": [{
        "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"id": "call_1", "type": "function",
                                    "function": {"name": "read_file",
                                                 "arguments": "{\"path\": \"/etc/hosts\"}"}}]},
        "finish_reason": "tool_calls"}]})
    assert out["stop_reason"] == "tool_use"
    use = [b for b in out["content"] if b["type"] == "tool_use"][0]
    assert use["id"] == "call_1" and use["name"] == "read_file"
    assert use["input"] == {"path": "/etc/hosts"}


def test_只有工具调用时不塞空文本块():
    out = to_anthropic_response({"choices": [{
        "message": {"role": "assistant", "content": "",
                    "tool_calls": [{"id": "c", "type": "function",
                                    "function": {"name": "f", "arguments": "{}"}}]},
        "finish_reason": "tool_calls"}]})
    assert not [b for b in out["content"] if b["type"] == "text"]


def test_adaptor_带出_tool_calls():
    r = OpenAIAdaptor(base_url="http://x", api_key="k").transform_response({
        "choices": [{"message": {"content": "", "tool_calls": [{"id": "c1"}]},
                     "finish_reason": "tool_calls"}]})
    assert r["tool_calls"] == [{"id": "c1"}]


def test_anthropic_adaptor_还原_tools():
    req = AnthropicAdaptor(base_url="http://x", api_key="k").transform_request({
        "model": "m", "max_tokens": 64, "messages": [],
        "tools": [{"type": "function", "function": {"name": "f", "description": "d",
                                                    "parameters": {"type": "object"}}}],
        "tool_choice": "auto",
    })
    assert req["tools"][0]["name"] == "f"
    assert req["tools"][0]["input_schema"] == {"type": "object"}
