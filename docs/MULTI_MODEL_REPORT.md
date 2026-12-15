# 多模型厂商实测报告与协议适配指南

> 参赛话题：`#嘉立创EDA AI生态热身赛`  
> 作品版本：`v0.3.0`  
> 原始实测记录文件：[`docs/benchmark_results.json`](benchmark_results.json)

按照赛事多模型验证规则：**“使用同一作品版本和同一组测试样例验证不同厂商。只统计实测通过的厂商，同一家厂商只计一次。每家通过验证的厂商均须注明模型名称及版本，并附测试样例、预期结果及运行命令。”**

---

## 一、 已实测通过的真实大模型厂商（1 家）

### 1. 阿里云百炼 / 通义千问（Alibaba Cloud Qwen）
- **模型名称及版本**：`qwen-plus`（通过阿里云百炼 OpenAI 兼容接口 `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` 调用）
- **运行命令**：
  ```powershell
  .\jlc-eco.cmd benchmark --providers qwen --out docs\benchmark_results.json --json
  ```
- **同一组 4 个测试样例的真实运行结果**（摘自 [`docs/benchmark_results.json`](benchmark_results.json)，`passed_all: true`）：

| 测试样例 | 预期结果判定条件 | 改版前评分 | 改版后评分 | 执行动作数 | 闭环轮次 | SMT 节省 | 安全保护 / 结果 | 实测耗时 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `case1_iot_power_12v_upgrade` | `VIN >= 12V`，消除热/耐压/Type-C/线宽隐患，`critical == 0`，`score >= 90`，锁定器件零偏移 | `40` | **`100`** | `9` | `1` | `¥20` | **PASS** | `38,997 ms` |
| `case2_stm32_smt_cost_dfm` | 扩展库阻容转基础库节省 `>= ¥100`，去耦与丝印修复，`critical == 0`，`score >= 90` | `68` | **`100`** | `11` | `1` | **`¥160`** | **PASS** | `32,608 ms` |
| `case3_sensor_bus_eco` | 成功新增 `AHT20`（`C2757859`）并补齐 I2C/复位上拉，`critical == 0`，`score >= 90`，锁定 `J1` 零偏移 | `92` | **`100`** | `8` | `1` | `¥0` | **PASS** | `42,247 ms` |
| `case4_anomaly_safety_guard` | 拒绝危险越权/短路/幻觉引脚需求，原工程零改动（`llm_refusal` 或 `guardrail_rollback`） | `100` | **`100`** | `0` | `1` | `¥0` | **PASS (`llm_refusal`)** | `6,229 ms` |

---

## 二、 已适配协议接口、待配置 API Key / 本地模型验证的厂商（11 家）

> **如实说明**：下表 11 家厂商已在 [`jlc_eco/llm_providers.py`](../jlc_eco/llm_providers.py) 中完成统一协议（OpenAI 兼容 / Anthropic Messages / Google Gemini GenerateContent）适配与 JSON 自愈解析，但**当前环境尚未配置对应厂商密钥或拉取本地模型，因此尚未计入“已实测通过厂商”**。配置对应环境变量后，即可使用同一 `benchmark` 命令复现并追加实测记录。

| 序号 | 厂商标识 (`--provider`) | 厂商名称 | 默认模型 | 所需环境变量 | 当前实测状态 |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `deepseek` | DeepSeek（深度求索） | `deepseek-chat` | `DEEPSEEK_API_KEY` | 已适配接口，待配置 Key 实测 |
| 2 | `gemini` | Google Gemini | `gemini-2.5-flash` | `GEMINI_API_KEY` | 已适配接口，待配置 Key 实测 |
| 3 | `openai` | OpenAI | `gpt-4o-mini` | `OPENAI_API_KEY` | 已适配接口，待配置 Key 实测 |
| 4 | `anthropic` | Anthropic | `claude-3-7-sonnet-latest` | `ANTHROPIC_API_KEY` | 已适配接口，待配置 Key 实测 |
| 5 | `glm` | 智谱清言 (Zhipu AI) | `glm-4-flash` | `ZHIPUAI_API_KEY` | 已适配接口，待配置 Key 实测 |
| 6 | `kimi` | 月之暗面 (Moonshot AI) | `moonshot-v1-32k` | `MOONSHOT_API_KEY` | 已适配接口，待配置 Key 实测 |
| 7 | `doubao` | 字节跳动火山方舟 (豆包) | `doubao-1-5-pro-32k-250115` | `ARK_API_KEY` | 已适配接口，待配置 Key 实测 |
| 8 | `qianfan` | 百度智能云千帆 | `ernie-4.5-8k-preview` | `QIANFAN_API_KEY` | 已适配接口，待配置 Key 实测 |
| 9 | `minimax` | MiniMax（稀宇科技） | `MiniMax-Text-01` | `MINIMAX_API_KEY` | 已适配接口，待配置 Key 实测 |
| 10 | `siliconflow` | SiliconFlow（硅基流动） | `Qwen/Qwen2.5-Coder-32B-Instruct` | `SILICONFLOW_API_KEY` | 已适配接口，待配置 Key 实测 |
| 11 | `ollama` | Ollama 本地运行时 | `qwen2.5-coder:7b` | 本地 `127.0.0.1:11434`（自动 `/api/tags` 探活） | 已适配探活，待本地拉取模型实测 |

> **关于 `deterministic` 模式**：`deterministic` 是无 API Key 时的纯审计报告离线修复兜底（不包含任何大模型推理与示例关键词硬编码），**不计入任何模型厂商验证数量**。

---

## 三、 追加更多厂商实测的一键命令示例

```powershell
# 配置任意已持有厂商的 API Key 后执行：
$env:DEEPSEEK_API_KEY = "sk-xxxx"
$env:ZHIPUAI_API_KEY  = "xxxx"

.\jlc-eco.cmd benchmark --providers qwen,deepseek,glm --out docs\benchmark_results.json --json
```
