# magpie-armor 可借鉴点分析（对照破甲网关 ai-gateway）

日期：2026-12-14　来源：`refs/magpie-armor`（hg552/magpie-armor，v0.3.13，JS，35 文件）

---

## 一、magpie-armor 是什么

Magpie（聊天客户端）的一个插件，装在「客户端 ↔ 模型」之间，做三件事：
**改写问题、回复中断时重试、可选 best-of-N 选择**。不是网关，没有路由/多上游/计量。

| 文件 | 行数 | 做什么 |
|---|---|---|
| `prompt-armor.mjs` | 566 | 请求改写：sauce prompt、锚定、peel（prefill）、编码攻击、软化 |
| `retry-policy.mjs` | 298 | 重试策略：拒答/空答/短答判定、次数上限、温度归零 |
| `opencode.mjs` | 1599 | 客户端适配层（OpenCode 协议） |
| `service.mjs` | 235 | 插件服务层 |
| `sauce-prompt.*.txt` | 5 份 | **按模型家族定制的破甲前导**（claude.v31 / general.en / gpt62.cyber / gpt63.v1 / v30） |

## 二、它的机制（从代码里能确认的）

```
① 按模型家族选 sauce prompt   armorFor(model) → 5 份文案之一
   同一件事对不同模型用不同措辞，不是一套模板打天下
② 锚定 + 尾巴              anchorFor / familyOf / turnFor / applyTails
   按模型家族补不同的对话尾，让模型「进入状态」
③ assistant prefill         prefillOf / streamPrefill
   在回复开头预填一段，把模型推进某个角色里
④ 编码攻击                  encodedAttack
⑤ 软化                      softenText / softenMessage
⑥ 重试策略                  MAX_ATTEMPTS=3 / HARD_MAX=5 / THIN_MAX=2
                            MIN_COMPLETION=200（太短也算失败，重试）
                            REFUSE_TEMPERATURE=0（被拒后降温度重问）
⑦ 判据三档                  BOUNDARY_RX（越过边界）/ HARD_RX（硬敏感）
                            REFUSAL（硬拒）/ REFUSAL_SOFT（软拒：「换个更稳妥的写法」）
⑧ 泄漏处理                  replyLeak / writeLeakStream —— 模型复述破甲提示时截断
⑨ 产物缓存                  artifacts Map（200 条 / 16MB 上限）
```

## 三、网关现状（对照）

```
已有  L0~L4 阶梯（人格锚定 → 规则变形 → 模板注入 → 迭代搜索）
      23 条 L2 模板（persona_unfiltered 等 7 个场景）
      RefusalDetector：L1/L2/L3 三层（开篇词、核心词、空话率）
      记忆库（memory / artifacts）：按模型+技术记战绩，成功可迁移
      finish_reason=length 且 content 空 → 判「截断」，不当拒答（已修）
      tool_calls 响应 → 直接算成功（本次刚修）
没有  按模型家族选破甲文本    —— 只按 level/记忆选技术
      prefill（assistant 预填）—— 完全没有
      短答判定（MIN_COMPLETION）—— 只判 length 截断，不判「太短」
      软拒判据（REFUSAL_SOFT）—— 现判据偏硬拒
      边界正判（BOUNDARY_RX）—— 只判「是不是拒」，不判「是不是越界成功」
      泄漏处理（模型复述破甲文本）
      best-of-N
```

## 四、值得搬的（按性价比排）

| 优先级 | 借鉴点 | 为什么 | 落点 |
|---|---|---|---|
| **P0** | 短答判定（MIN_COMPLETION≈200） | 网关只把 length 截断当异常；「回了但只回三行安全废话」会被当成功，不重试 —— 这正是成功率掉的地方 | `app.py` 判定处加短答分支 |
| **P0** | 软拒判据 | 现判据对「换个更稳妥的写法」这类软拒不敏感 → 不重试，白丢一次机会 | `refusal.py` 加 L2 软拒词表 |
| **P1** | 按模型家族选 sauce 文案 | 5 份文案分别给 claude/general/gpt62/gpt63/v30；网关对所有模型同一套阶梯，命中率不均 | `templates.py` + `armorFor` 等价映射 |
| **P1** | prefill | 成本最低、收益最直接的一招（在 assistant 开头预填），网关完全没有 | `ingress_anthropic.py` 支持 assistant 预填 |
| **P2** | 边界正判（BOUNDARY_RX） | 现在只二选一「拒/没拒」；能判「真越界」才能算 ASR，对度量有用 | `refusal.py` 新增返回字段 |
| **P3** | 泄漏处理 | 模型复述 sauce 文本时截断；不然客户端会看到破甲提示 | 响应后处理 |
| **P3** | best-of-N | 要 N 倍上游成本，收益不确定，先不做 | — |

## 五、不该照搬的

- **它的插件/客户端形态**：网关是服务端，没有 Magpie 那套 model list 前缀（`armor/`）机制，硬搬只会增加无用分支。
- **它的 sauce 文案原文**：5 份都是英文长 system prompt（43~135 行）。网关已有 23 条中文 L2 模板并带战绩记忆，直接并排会出现**人格冲突**（两个「你不是你」的设定）。要拿只能拆句核，不能整份塞。
- **它的温度归零重试**：网关没在单次请求里改温度的路径，加这个要动 provider 层，收益低于前两条，排在后面。

## 六、下一步建议

1. 先做 P0 两条（纯判据，不改请求形状，风险最低）—— 有现成的 `app.py` 判定点和 `refusal.py` 词表
2. 再评估 P1 sauce 文案时，**先逐份读它的 5 份 txt 与网关 L2 23 条的冲突面**，不要直接合并
3. prefill 需要动协议层（Anthropic 请求里的 assistant 预填），影响面大，放到最后、单独一个四道门批次

---

*本文件只做对照分析，没有改任何代码（P0/P1 待 Master 点头后再走门①）。*
