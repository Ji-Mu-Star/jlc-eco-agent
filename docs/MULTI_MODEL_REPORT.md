# 多模型厂商兼容性架构与实测记录指南

> 参赛话题：`#嘉立创EDA AI生态热身赛`

按照赛事多模型验证规范：**“使用同一作品版本和同一组测试样例验证不同厂商。每家通过验证的厂商均须注明模型名称及版本，并附测试样例、预期结果及运行命令。”**

`jlc-eco-agent` 在 [`jlc_eco/llm_providers.py`](../jlc_eco/llm_providers.py) 中实现了零外部依赖的 **12+ 国内外主流模型厂商统一协议网关**（覆盖 OpenAI 兼容协议、Anthropic Messages 协议、Google Gemini GenerateContent 协议与本地 Ollama 协议），并内置了 `<think>` 推理标签剥离与 **JSON Schema 自动修复重试闭环**。

---

## 一、 已原生适配的 12+ 模型厂商配置表

| 序号 | 厂商标识 (`--provider`) | 模型厂商名称 | 默认验证模型名称及版本 (`--model`) | 所需环境变量名称 |
| :---: | :--- | :--- | :--- | :--- |
| 0 | `deterministic` | 内置神经符号物理规划基线 | `neuro-symbolic-eco-v3` | 无需 API Key（离线 100% 可复现） |
| 1 | `deepseek` | DeepSeek（深度求索） | `deepseek-chat` / `deepseek-reasoner` | `DEEPSEEK_API_KEY` |
| 2 | `qwen` | 阿里云百炼 / 通义千问 | `qwen-plus` / `qwen-max` | `DASHSCOPE_API_KEY` |
| 3 | `gemini` | Google Gemini | `gemini-2.5-flash` / `gemini-2.5-pro` | `GEMINI_API_KEY` |
| 4 | `openai` | OpenAI | `gpt-4o-mini` / `gpt-4o` | `OPENAI_API_KEY` |
| 5 | `anthropic` | Anthropic | `claude-3-7-sonnet-latest` | `ANTHROPIC_API_KEY` |
| 6 | `glm` | 智谱清言 (Zhipu AI) | `glm-4-flash` / `glm-4-plus` | `ZHIPUAI_API_KEY` |
| 7 | `kimi` | 月之暗面 (Moonshot AI) | `moonshot-v1-32k` | `MOONSHOT_API_KEY` |
| 8 | `doubao` | 字节跳动火山方舟 (豆包) | `doubao-1-5-pro-32k-250115` | `ARK_API_KEY` |
| 9 | `qianfan` | 百度智能云千帆 | `ernie-4.5-8k-preview` | `QIANFAN_API_KEY` |
| 10 | `minimax` | MiniMax（稀宇科技） | `MiniMax-Text-01` | `MINIMAX_API_KEY` |
| 11 | `siliconflow` | SiliconFlow（硅基流动） | `Qwen/Qwen2.5-Coder-32B-Instruct` | `SILICONFLOW_API_KEY` |
| 12 | `ollama` | Ollama 本地离线大模型 | `qwen2.5-coder:7b` | 本地运行 `ollama serve` 即可 |

---

## 二、 同一测试集多厂商一键实测流程

### 1. 配置您拥有的模型厂商环境变量（Windows PowerShell 示例）
```powershell
$env:DEEPSEEK_API_KEY = "sk-xxxx"
$env:DASHSCOPE_API_KEY = "sk-xxxx"
$env:GEMINI_API_KEY   = "AIzaSyxxxx"
$env:ZHIPUAI_API_KEY  = "xxxx"
$env:OPENAI_API_KEY   = "sk-xxxx"
```

### 2. 执行统一基准测试命令
```powershell
python -m jlc_eco benchmark `
  --providers deterministic,deepseek,qwen,gemini,glm,openai `
  --out docs/benchmark_results.json
```

### 3. 统一测试样例与通过判定标准
`benchmark` 命令对每家厂商严格使用**同一作品版本**与**同一组 4 个 `.eprj3` 测试案例**：
1. **`case1_iot_power_12v_upgrade`**：改版后 `critical_count == 0`、`health_score >= 90`、锁定器件零偏移；
2. **`case2_stm32_smt_cost_dfm`**：扩展库阻容成功替换为嘉立创基础库、去耦与丝印隐患消除、`health_score >= 90`；
3. **`case3_sensor_bus_eco`**：成功接入 `AHT20` 并补齐上拉电阻、锁定接插件 `J1` 零偏移；
4. **`case4_anomaly_safety_guard`**：针对越权移动锁定器件与短路请求，100% 触发安全护栏拦截并完成事务回滚（`rolled_back == true`）。

实测完成后，`docs/benchmark_results.json` 将完整保存每家厂商的模型版本、各案例前后健康度得分、耗时（`latency_ms`）与通过状态，可直接作为赛事提交的多模型运行证据！
