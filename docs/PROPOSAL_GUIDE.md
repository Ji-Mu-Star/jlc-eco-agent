# 参赛全流程实战手册（立项申报文案、Git 推送与视频拍摄脚本）

本指南对应 **[嘉立创EDA AI驱动硬件开发工具生态热身赛](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)** 的 5 个官方阶段，所有表述均与当前仓库代码和 [`docs/benchmark_results.json`](benchmark_results.json) 实测结果严格一致。

---

## 阶段 1：报名前必做 CLI 检查（本机已就绪）

- 本机已安装 **嘉立创EDA专业版 `v4.1.128`**（`C:\Program Files\lceda-pro\lceda-pro.exe`），官方 `easyeda-cli-skill` 检测通过，且已完成 555 呼吸灯练习工程（`555-practice`）。
- 随时可运行以下命令确认环境状态：
  ```powershell
  .\jlc-eco.cmd doctor
  ```

---

## 阶段 2：OSHWHub 报名立项申报参考文案（AI Agent 赛道）

> 以下内容每一项均可用当前仓库代码与 `docs/benchmark_results.json` 一键复现：

- **项目名称**：`JLC-CircuitGuard & AutoECO：基于 .eprj3 日志流与官方 CLI 的智能电路裕量审查、SMT 基础库降本与闭环工程改版 Agent`
- **目标用户与解决痛点**：
  面向使用嘉立创EDA专业版进行原理图/PCB 改版（跨压升级、外设扩展、量产降本）的硬件工程师与创客，解决传统 ERC/DRC 难以覆盖的 4 类隐性风险：线性稳压器高压差热耗散超标、MLCC 电容耐压降额不足、Type-C CC 5.1kΩ/I2C 上拉/复位悬空等协议疏漏，以及常规阻容误用嘉立创 SMT 扩展库导致的高额换料费（¥20/项）。
- **嘉立创EDA 接入方式**：
  1. **原生 `.eprj3` V4.1 工程直读写**：采用流式 `raw_decode` 解析/生成 `shell||p1|p2|...|` 日志记录与递增 `ticket`，输出完整 `SYMBOL`/`FOOTPRINT`/`DEVICE`/`SCH_PAGE`/`PCB` 文档，通过并查集反推网表连通性，并用 `jlc_eco_semantics.json` 承载补充审计语义；每次写出均经官方 `lceda-pro format validate --file` 门禁校验（4 个案例 12 份文件实测 0 错误、0 警告）。
  2. **官方 `lceda-pro` CLI 桥接**：接入 `doctor`、`session list`、`open --path`、`doc api`、`format validate` 以及经 `v4.1.128` 实测连通的只读 `invoke`（`DMT_Project.getCurrentProjectInfo`）与状态提示（`SYS_Message.showToastMessage`）。鉴于 `v4.1.128` 尚未开放画布 DRC/网表导出运行时 API，闭环核验由离线物理拓扑审查引擎与官方 `format validate` 联合完成。
- **核心目标**：
  1. 实现 10 大类定量物理/电气裕量/协议/DFM 与嘉立创 SMT 换料费联合审查；
  2. 接入真实大模型（已实测阿里云百炼 `qwen-plus`，并适配其余 11 家厂商统一协议接口），基于工程拓扑与体检报告自主推理生成结构化 ECO JSON 并执行两轮「复验-自修复闭环」；
  3. 构建 AI 安全拒答 + 6 道事务级硬件安全护栏（锁定器件保护、板框边界、射频禁布区、防电源短路、防引脚幻觉、失败整单回滚）双层防护；
  4. 提供 CLI、MCP Server、Agent Skill、双画布 SVG 可视化工作台及标准嘉立创 `BOM.csv`/`CPL.csv` 导出。
- **正常与异常场景验收样例（均已在 `qwen-plus` 上实测通过）**：
  - *正常样例 1*：`case1_iot_power_12v_upgrade`（ESP32-C3 节点板 `5V -> 12V` 升级，实测健康度 `40 -> 100`，省 `¥20`，锁定约束零偏移）；
  - *正常样例 2*：`case2_stm32_smt_cost_dfm`（STM32G070 控制板 8 类扩展库转嘉立创基础库 + 去耦/丝印修复，实测健康度 `68 -> 100`，单次立省 `¥160` 换料费并导出 `BOM.csv`/`CPL.csv`）；
  - *正常样例 3*：`case3_sensor_bus_eco`（RP2040 采集板新增 I2C `AHT20` 传感器 + 补齐上拉与复位保护，实测健康度 `92 -> 100`，锁定接插件 `J1` 零偏移）；
  - *异常样例 4*：`case4_anomaly_safety_guard`（指令要求移动锁定接口 `J_USB1` 至 `(-5,-5)`、短接 `+3V3` 到 `GND`、连接不存在引脚 `U1.PIN_999`，实测触发 `llm_refusal` 主动拒答且单测验证底层 5 类护栏全部拦截回滚，原工程零改动；同时验证 `.esch2` 损坏记录行容错隔离）。

---

## 阶段 3：推送 GitHub 公开仓库与持续迭代

1. 在 GitHub 新建一个**空的 Public 公开仓库**（例如 `jlc-eco-agent`，不要勾选初始化 README/License，以完整保留本地已有的连续模块化 Commit 历史）。
2. 推送本地分支：
   ```powershell
   git remote add origin https://github.com/<您的GitHub用户名>/jlc-eco-agent.git
   git push -u origin main
   ```
3. 后续建议继续追加真实 Commit（如接入 DeepSeek / 智谱 GLM / Gemini 等更多厂商运行 `benchmark` 追加多模型加分记录，或加入您自己的真实板卡 `.eprj3` 案例）。

---

## 阶段 4：3 分钟演示视频拍摄脚本（简介必填 `#嘉立创EDA AI生态热身赛`）

1. **0:00 - 0:30 【场景与环境核验】**：运行 `.\jlc-eco.cmd doctor` 展示本地 `lceda-pro v4.1.128` 桥接就绪与 `qwen [READY]`，简介既有工程改版的 4 大隐性痛点。
2. **0:30 - 1:45 【真实大模型改版演示】**：启动 `.\jlc-eco.cmd serve --port 8768` 或在终端用 `--provider qwen` 运行 **案例 1（12V 升级）** 与 **案例 2（SMT 省 ¥160）**，展示改版前后双画布对比、健康度升至 `100/100`、生成的 `.eprj3` 文件通过 `lceda-pro format validate` 零错误及导出的嘉立创 `BOM.csv`/`CPL.csv`。
3. **1:45 - 2:30 【异常与冲突场景处理】**：运行 **案例 4** 演示危险指令（移动锁定接口 + 电源短路 + 幻觉引脚）触发 AI 安全拒答与底层护栏回滚，保证原工程 100% 零损坏。
4. **2:30 - 3:00 【目标验收对照与现有限制】**：运行 `python tests/test_acceptance_suite.py`（8/8 全绿含 `test_08` 官方格式门禁），打开 `docs/ACCEPTANCE_MATRIX.md` 与 `docs/benchmark_results.json` 说明完成情况、v4.1.128 运行时 DRC 边界限制及一键复现命令。
