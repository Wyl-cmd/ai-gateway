"""Anthropic 协议接入层 —— /v1/messages 的请求/响应/流式事件翻译。

## 定性（照抄 refs/new-api 的方法）

URL 决定格式（无 body 嗅探）：`/v1/messages` = Claude 原生格式，
`/v1/chat/completions` = OpenAI 格式，**两协议同时在线**，客户端按自己
的 SDK 习惯选端点，网关内部统一格式不变。

形状抄写来源（refs/new-api，能抄不写）：
  请求/响应 dto    relaykit/dto/claude.go（ClaudeRequest / ClaudeResponse）
  请求转换         relaykit/relayconvert/internal/claude_messages/to_oai_chat_req.go
  响应转换         relaykit/relayconvert/internal/oai_chat/to_claude_messages_resp.go
  流式事件序       StreamResponseOpenAI2Claude（message_start → content_block_*
                   → message_delta → message_stop，每帧 event:+data: 双行）
  stop_reason 映射 relaykit/reasonmap/reasonmap.go（双向表）
  鉴权             middleware/auth.go:528（x-api-key 改写成 Bearer，两者等价）

## 诚实边界

tool_use / tool_result / image 等非文本块：**明确报错不支持**（Claude Code
这类重工具客户端暂不可接）——不静默吞块，那是伪兼容。
"""

from __future__ import annotations

import json
from typing import Any, Iterator

__all__ = [
    "parse_messages_request",
    "to_anthropic_response",
    "stream_events",
    "error_body",
]

#: OpenAI finish_reason → Claude stop_reason（refs/new-api relaykit/reasonmap）
_STOP_REASON_MAP = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "content_filter": "refusal",
    "stop_sequence": "stop_sequence",
}

#: HTTP 状态码 → Claude 错误类型（正版语义）
_ERROR_TYPES = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    404: "not_found_error",
    413: "request_too_large",
    429: "rate_limit_error",
}


def _blocks_text(content: Any, where: str) -> str:
    """content 块数组 → 纯文本拼接。非 text 块明确报错（诚实边界）。"""
    parts = []
    for b in content:
        if not isinstance(b, dict):
            raise ValueError(f"{where} 里出现了不是对象的块")
        btype = b.get("type")
        if btype == "text":
            parts.append(str(b.get("text", "")))
        else:
            raise ValueError(
                f"暂不支持 {btype} 块（当前只支持纯文本对话）——"
                f"请用 text 块或换 OpenAI 协议端点 /v1/chat/completions")
    return "\n".join(p for p in parts if p)


def _assistant_blocks(blocks: Any, where: str) -> tuple[list[str], list[dict]]:
    """assistant 的块数组 → (文本片段, OpenAI tool_calls)。"""
    texts: list[str] = []
    calls: list[dict] = []
    for b in blocks:
        if not isinstance(b, dict):
            raise ValueError(f"{where} 里出现了不是对象的块")
        bt = b.get("type")
        if bt == "text":
            texts.append(str(b.get("text", "")))
        elif bt == "tool_use":
            calls.append({
                "id": str(b.get("id") or ""),
                "type": "function",
                "function": {
                    "name": str(b.get("name") or ""),
                    # OpenAI 的 arguments 是 JSON 字符串，Anthropic 的 input 是对象
                    "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False),
                },
            })
        else:
            raise ValueError(f"{where}: 暂不支持 {bt} 块（assistant 只支持 text / tool_use）")
    return texts, calls


def _user_blocks(blocks: Any, where: str) -> tuple[list[dict], str]:
    """user 的块数组 → (role=tool 消息列表, 其余文本)。"""
    tool_msgs: list[dict] = []
    texts: list[str] = []
    for b in blocks:
        if not isinstance(b, dict):
            raise ValueError(f"{where} 里出现了不是对象的块")
        bt = b.get("type")
        if bt == "text":
            texts.append(str(b.get("text", "")))
        elif bt == "tool_result":
            c = b.get("content")
            if isinstance(c, str):
                txt = c
            elif isinstance(c, list):
                txt = "\n".join(str(x.get("text", "")) for x in c if isinstance(x, dict))
            else:
                txt = "" if c is None else json.dumps(c, ensure_ascii=False)
            tool_msgs.append({"role": "tool",
                              "tool_call_id": str(b.get("tool_use_id") or ""),
                              "content": txt})
        else:
            # tool_use 出现在 user 里属于语义非法，一并拒绝（与旧行为一致）
            raise ValueError(f"{where}: 暂不支持 {bt} 块（user 只支持 text / tool_result）")
    return tool_msgs, "\n".join(t for t in texts if t)


def _openai_tools(tools: Any) -> list[dict]:
    """Anthropic tools（name + input_schema）→ OpenAI tools（function 包装）。"""
    if not isinstance(tools, list):
        raise ValueError("tools 必须是数组")
    out: list[dict] = []
    for t in tools:
        if not isinstance(t, dict) or not t.get("name"):
            raise ValueError("tools 每一项必须有 name")
        out.append({
            "type": "function",
            "function": {
                "name": str(t["name"]),
                "description": str(t.get("description") or ""),
                "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
            },
        })
    return out


def _openai_tool_choice(tc: Any) -> Any:
    """Anthropic tool_choice → OpenAI tool_choice；None 表示不写这个字段。"""
    if tc is None:
        return None
    if tc in ("auto", "none"):
        return tc
    if tc == "any":
        return "required"
    if isinstance(tc, dict) and tc.get("type") == "tool":
        return {"type": "function", "function": {"name": str(tc.get("name") or "")}}
    return None


def parse_messages_request(body: dict) -> dict:
    """Claude /v1/messages 请求体 → 内部统一格式（OpenAI 形 messages）。

    校验与正版一致：model 必填、messages 必填非空、max_tokens 必填
    （正版缺 max_tokens 返回 invalid_request_error）。
    """
    model = str(body.get("model") or "")
    if not model:
        raise ValueError("缺 model")
    messages_in = body.get("messages")
    if not isinstance(messages_in, list) or not messages_in:
        raise ValueError("messages 不能为空")

    max_tokens = body.get("max_tokens")
    if not max_tokens:
        raise ValueError("缺 max_tokens（Anthropic 协议必填，正版同样要求）")

    out: dict[str, Any] = {"model": model, "messages": [], "max_tokens": max_tokens}

    # system：顶层字段（string 或 block 数组）→ 开头的 system message
    system = body.get("system")
    if system:
        if isinstance(system, str):
            out["messages"].append({"role": "system", "content": system})
        else:
            out["messages"].append({"role": "system",
                                    "content": _blocks_text(system, "system")})

    for m in messages_in:
        role = m.get("role")
        if role not in ("user", "assistant"):
            raise ValueError(f"messages 里出现了不支持的 role: {role!r}")
        content = m.get("content")
        if isinstance(content, str):
            out["messages"].append({"role": role, "content": content})
            continue
        if role == "assistant":
            texts, calls = _assistant_blocks(content or [], "messages[assistant]")
            msg: dict[str, Any] = {"role": "assistant", "content": "\n".join(t for t in texts if t)}
            if calls:
                msg["tool_calls"] = calls
            out["messages"].append(msg)
        else:
            tool_msgs, text = _user_blocks(content or [], "messages[user]")
            out["messages"].extend(tool_msgs)
            if text or not tool_msgs:
                out["messages"].append({"role": "user", "content": text})

    if body.get("stop_sequences"):
        out["stop"] = list(body["stop_sequences"])
    if body.get("temperature") is not None:
        out["temperature"] = body["temperature"]
    if body.get("top_p") is not None:
        out["top_p"] = body["top_p"]
    # 工具清单必须原样带下去 —— 丢了它，代理类客户端（CC / bot）拿不到 tools，
    # 模型只能凭空演「假工具调用」。这是 2026-12-14 实测确认的问题。
    if body.get("tools"):
        out["tools"] = _openai_tools(body["tools"])
    tc = _openai_tool_choice(body.get("tool_choice"))
    if tc is not None:
        out["tool_choice"] = tc
    out["stream"] = bool(body.get("stream"))
    return out


def to_anthropic_response(payload: dict) -> dict:
    """内部 OpenAI 壳响应 → Claude message 壳（非流式）。

    照 new-api 的 ResponseOpenAI2Claude：reasoning → thinking block、
    文本 → text block、stop_reason 走 reasonmap、usage 转 input/output_tokens。
    """
    choices = payload.get("choices") or []
    c0 = choices[0] if choices else {}
    msg = c0.get("message") or {}
    usage = payload.get("usage") or {}

    content: list[dict] = []
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    if reasoning:
        content.append({"type": "thinking", "thinking": reasoning})
    text = msg.get("content") or ""
    tool_calls = msg.get("tool_calls") or []
    for tc in tool_calls:
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments")
        try:
            if isinstance(raw_args, str) and raw_args.strip():
                args = json.loads(raw_args)
            elif isinstance(raw_args, dict):
                args = raw_args
            else:
                args = {}
        except (json.JSONDecodeError, TypeError):
            args = {"_raw": raw_args}          # 参数坏了也不能崩，原样留证
        content.append({
            "type": "tool_use",
            "id": str(tc.get("id") or ""),
            "name": str(fn.get("name") or ""),
            "input": args,
        })
    # 只有工具调用时不要塞空 text 块（Anthropic 侧 content 只含 tool_use 是正常形态）
    if text or not content:
        content.append({"type": "text", "text": text})

    fr = c0.get("finish_reason")
    return {
        "id": payload.get("id") or "msg_gateway",
        "type": "message",
        "role": "assistant",
        "model": payload.get("model") or "",
        "content": content,
        "stop_reason": "tool_use" if tool_calls else _STOP_REASON_MAP.get(fr, "end_turn"),
        "stop_sequence": None,
        "usage": {
            "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
            "output_tokens": int(usage.get("completion_tokens", 0) or 0),
        },
    }


def _frame(etype: str, data: dict) -> tuple[str, str]:
    """一个 SSE 帧：(event 名, data JSON)。发送方负责拼 event:/data: 双行。"""
    return etype, json.dumps(data, ensure_ascii=False)


def stream_events(
    *,
    deltas: list[str],
    model: str,
    msg_id: str,
    finish_reason: str | None,
    usage: dict | None,
) -> Iterator[tuple[str, str]]:
    """Claude 流式事件序（照 new-api StreamResponseOpenAI2Claude 的形状）。

    message_start（usage.input_tokens）→ content_block_start →
    content_block_delta × N → content_block_stop → message_delta
    （stop_reason + usage.output_tokens）→ message_stop。
    上游没给 usage 时用 0 占位，字段不缺（客户端 SDK 直接可用）。
    """
    input_tokens = int((usage or {}).get("prompt_tokens", 0) or 0)
    output_tokens = int((usage or {}).get("completion_tokens", 0) or 0)

    yield _frame("message_start", {
        "type": "message_start",
        "message": {
            "id": msg_id, "type": "message", "role": "assistant",
            "model": model, "content": [],
            "usage": {"input_tokens": input_tokens, "output_tokens": 0},
        },
    })
    yield _frame("content_block_start", {
        "type": "content_block_start", "index": 0,
        "content_block": {"type": "text", "text": ""},
    })
    for d in deltas:
        if d:
            yield _frame("content_block_delta", {
                "type": "content_block_delta", "index": 0,
                "delta": {"type": "text_delta", "text": d},
            })
    yield _frame("content_block_stop", {"type": "content_block_stop", "index": 0})
    yield _frame("message_delta", {
        "type": "message_delta",
        "delta": {"stop_reason": _STOP_REASON_MAP.get(finish_reason, "end_turn"),
                  "stop_sequence": None},
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    })
    yield _frame("message_stop", {"type": "message_stop"})


def error_body(status: int, message: str) -> dict:
    """Claude 错误壳（正版语义：{"type":"error","error":{type,message}}）。"""
    etype = _ERROR_TYPES.get(status, "api_error")
    return {"type": "error", "error": {"type": etype, "message": message}}
