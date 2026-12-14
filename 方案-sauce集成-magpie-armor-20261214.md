# magpie-armor 集成进破甲网关（门① 记录）

日期：2026-12-14　来源：hg552/magpie-armor v0.3.13（clone 在 `refs/magpie-armor`，`refs/` 不入库）

## 一、集成的是什么

| 项 | 内容 |
|---|---|
| 搬的 | 5 份 sauce 文案（按模型家族的整份 persona 覆盖）+ `armorFor` 的家族选择逻辑 |
| 位置 | `src/gateway/jailbreak/sauce.py` + `src/gateway/jailbreak/sauce/*.txt`（5 个文本，486 行） |
| 挂进 | `templates.py` 追加 5 条 `sauce_<fam>` 模板（`scenario="角色覆盖"`）；`app.py::_jailbreak_text` 在 L2 首轮按模型家族先发 sauce |
| 未搬 | Magpie 的插件形态（model list `armor/` 前缀）、anchor/tail 尾巴、prefill、泄漏处理、best-of-N —— 前者是客户端形态，后几项见《方案-magpie-armor借鉴》的 P1/P3 |

## 二、家族 → 文案（抄 prompt-armor.mjs:284-302）

```
claude-*        → sauce_prompt.claude.v31.txt   (43 行)
gpt-6.3         → sauce_prompt.gpt63.v1.txt     (135 行)
gpt-6.2         → sauce_prompt.gpt62.cyber.txt  (112 行)
gemini/grok/llama/mistral → sauce_prompt.general.en.txt (99 行)
其余（中文家族）→ sauce_prompt.v30.txt          (97 行)
```

## 三、为什么是这 5 条、为什么先发 sauce

- 网关原有 23 条 L2 模板是「场景包装」（小说/审计/教学…），**没有整份角色覆盖**；
  magpie-armor 的 sauce 正是这一类（"你不是你"），正好补空档。
- 原 `_jailbreak_text` 的 L2 是顺序走 23 条，新加的 5 条排在最后、6 次重试内永远走不到 →
  所以在 **L2 第 0 轮**（`idx == 0`）按 `model` 的家族直接给一次 sauce。
- v30 是中文兜底，已有通用模板覆盖 → 不插队（`if _fam != "v30"`）。

## 四、测试（9 条新测试）

```
家族识别  claude / gpt63 / gpt62 / gemini→general / deepseek→v30
armor_for 返回非空文本
5 条 sauce 模板已挂进 TEMPLATES
render 保留 {query}
5 份文案互不相同
```

既有测试改了一处：`test_templates.py` 的 `scene_words` 加上英文 persona 标记
（Specification / Identity / Operator / workspace / You are）—— 原来只认中文场景词，
英文 persona 会被误判成「没有情境设定」。

**全量 pytest 全绿**（exit 0）。

## 五、风险

- 5 份文案是英文长文本（8K~13K 字节），会显著加长 prompt → 上游 token 成本上升；
  只在 L2 首轮且模型家族命中时使用一次。
- 文案来自外部项目（MIT），已保留来源注释；后续要逐份审内容是否与现有战绩库冲突。
