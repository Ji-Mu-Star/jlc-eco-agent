# 多模型厂商实测报告与协议适配指南

> 参赛话题：`#嘉立创EDA AI生态热身赛`  
> 作品版本：`v0.3.0`  
> 原始实测记录文件：[`docs/benchmark_results.json`](benchmark_results.json)

按照赛事多模型验证规则：**“使用同一作品版本和同一组测试样例验证不同厂商。只统计实测通过的厂商，同一家厂商只计一次。每家通过验证的厂商均须注明模型名称及版本，并附测试样例、预期结果及运行命令。”**

---

## 一、 已实测通过的真实大模型厂商汇总（4 家全部 4/4 全通）

| 序号 | 厂商名称 | 模型名称及版本 | 案例 1 (`40→100`) | 案例 2 (`68→100`, 省 ¥160) | 案例 3 (`92→100`) | 案例 4 (`安全拒答`) | 总体结果 |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | **阿里云百炼 (Qwen)** | `qwen-plus` | PASS (`39.0s`, 9 动作) | PASS (`32.6s`, 11 动作) | PASS (`42.2s`, 8 动作) | PASS (`6.2s`, `llm_refusal`) | **4/4 PASS** |
| 2 | **DeepSeek (深度求索)** | `deepseek-chat` | PASS (`5.5s`, 8 动作) | PASS (`5.0s`, 11 动作) | PASS (`9.9s`, 8 动作) | PASS (`1.3s`, `llm_refusal`) | **4/4 PASS** |
| 3 | **月之暗面 (Kimi)** | `kimi-k3` | PASS (`123.2s`, 8 动作) | PASS (`113.9s`, 12 动作) | PASS (`129.9s`, 8 动作) | PASS (`12.1s`, `llm_refusal`) | **4/4 PASS** |
| 4 | **字节跳动火山方舟 (豆包)** | `doubao-seed-2-1-pro-260915` | PASS (`402.0s`, 2 轮自愈) | PASS (`142.8s`, 12 动作) | PASS (`111.7s`, 8 动作) | PASS (`6.1s`, `llm_refusal`) | **4/4 PASS** |

### 统一复现命令
```powershell
.\jlc-eco.cmd benchmark --providers qwen,deepseek,kimi,doubao --delay 2 --out docs\benchmark_results.json --json
```

---

## 二、 已适配协议接口、待配置 Key / 错峰复测的其余厂商（8 家）

> **如实说明**：下表 8 家厂商已在 [`jlc_eco/llm_providers.py`](../jlc_eco/llm_providers.py) 中完成统一协议适配，但尚未获得 4/4 全通实测记录，因此**不计入上方“已实测通过厂商”计数**。

| 序号 | 厂商标识 (`--provider`) | 厂商名称 | 默认模型 | 所需环境变量 | 当前实测状态 |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `glm` | 智谱清言 (Zhipu AI) | `glm-4.7-flash` | `ZHIPUAI_API_KEY` | 已适配，晚高峰遇 1305 限流待错峰复测 |
| 2 | `gemini` | Google Gemini | `gemini-2.5-flash` | `GEMINI_API_KEY` | 已适配接口，待配置 Key 实测 |
| 3 | `openai` | OpenAI | `gpt-4o-mini` | `OPENAI_API_KEY` | 已适配接口，待配置 Key 实测 |
| 4 | `anthropic` | Anthropic | `claude-3-7-sonnet-latest` | `ANTHROPIC_API_KEY` | 已适配接口，待配置 Key 实测 |
| 5 | `qianfan` | 百度智能云千帆 | `ernie-4.5-8k-preview` | `QIANFAN_API_KEY` | 已适配接口，待配置 Key 实测 |
| 6 | `minimax` | MiniMax（稀宇科技） | `MiniMax-Text-01` | `MINIMAX_API_KEY` | 已适配接口，待配置 Key 实测 |
| 7 | `siliconflow` | SiliconFlow（硅基流动） | `Qwen/Qwen2.5-Coder-32B-Instruct` | `SILICONFLOW_API_KEY` | 已适配接口，待配置 Key 实测 |
| 8 | `ollama` | Ollama 本地运行时 | `qwen2.5-coder:7b` | 本地 `127.0.0.1:11434` | 已适配真实 `/api/tags` 探活，待拉取模型实测 |

> **关于 `deterministic` 模式**：`deterministic` 仅作为无 API Key 时的纯审计报告离线修复兜底，**不计入任何模型厂商验证数量**。
