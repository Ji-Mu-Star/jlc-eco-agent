# 参赛全流程实战手册（从阶段1练习、报名立项、Git连续提交到视频交付）

本指南专为帮助您高效完成 **[嘉立创EDA AI驱动硬件开发工具生态热身赛](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)** 全部 5 个官方阶段而编写。

---

## 阶段 1：报名前必做 —— 升级嘉立创EDA专业版并完成 CLI 练习题

官方要求报名前须手动安装并打开最新版嘉立创EDA专业版（`V4.1.70+`），测试官方 CLI Skill。
> 💡 **本机检测提醒**：已为您检测到当前电脑 `C:\Program Files\lceda-pro\` 安装的是 `v3.2.149`。请先完成升级：

1. 前往 **[嘉立创EDA专业版官方下载页](https://lceda.cn/page/download)** 下载并覆盖安装最新版客户端（`V4.1.70` 或更高版本），打开客户端并登录您的嘉立创账号。
2. 打开终端运行本项目的环境自检确认桥接连通：
   ```powershell
   cd C:\Users\10051\.gemini\antigravity\scratch\jlc-eco-agent
   .\jlc-eco.cmd doctor
   ```
   当看到 `cli_version_supported: true` 即表示客户端 CLI 已就绪！
3. **完成官方报名前必做练习提示词**（赛事官方明确支持在 **Google Antigravity** / Claude Code / Trae 等平台执行）：
   您可以克隆官方 `https://github.com/easyeda/easyeda-cli-skill` 后，直接在 AI Agent 中发送官方练习提示词：
   > `请先安装并使用嘉立创EDA CLI Skill，做一块锂电池供电的 555 呼吸灯板，要能 Type-C 充电。`

---

## 阶段 2：OSHWHub 报名立项（可直接复制参考的立项申报文案）

在赛事活动页点击**「报名立项」**，选择 **【AI Agent 赛道】**（注意：每人仅可报名一次、仅可选择一个赛道），可参考以下结构填写立项材料（人工审核重点考察：**工程价值、实际接入情况、正常与异常场景可验证性**）：

- **项目名称**：`JLC-CircuitGuard & AutoECO：基于 .eprj3 与 CLI 的智能电路裕量审查、SMT基础库降本与闭环工程改版 Agent`
- **用户任务与解决痛点**：
  面向硬件工程师与创客在既有嘉立创EDA工程改版（跨电压升级、外设扩展、量产降本）时传统 ERC/DRC 查不出的隐性事故：包括线性稳压器高压差热烧毁、MLCC 电容耐压降额不足、Type-C CC 5.1kΩ 下拉与 I2C 上拉缺失、IPC-2152 走线载流不足、去耦电容过远，以及误用嘉立创 SMT 扩展库阻容导致高额换料费（¥20/项）的问题。
- **嘉立创EDA 接入方式**：
  双模实质接入：(1) 原生读写 `.eprj3` 文件夹格式（解析与原子级生成 `*.eprj3`、`sch/*.esch2`、`pcb/*.epcb2` 的 `shell||payload|` 日志记录与递增 `ticket`）；(2) 桥接嘉立创EDA专业版内置 `lceda-pro` CLI（`doctor`、`session`、`doc api`、`invoke --ext-uuid eda`）与标准 MCP 服务，实现画布实时同步与 DRC 复核。
- **核心目标**：
  1. 支持 10 大类定量物理/协议/DFM/嘉立创 SMT 基础库降本联合审查；
  2. 支持 12+ 国内外主流大模型与神经符号规划器驱动的自然语言工程改版（Auto-ECO），三端联动更新原理图、PCB 与嘉立创 BOM/CPL；
  3. 内置 6 道硬件安全护栏（结构锁定零偏移保护、板框边界、射频禁布区、防电源短路、防引脚幻觉、事务回滚），改版后自动闭环二次复验。
- **正常与异常场景验收样例**：
  - *正常样例 1（跨压改版）*：5V ESP32-C3 节点板升级 12V 工业供电，自动将过热 LDO 换型为 18V 同步降压 `SY8113BADC (C78989)`、升级 25V 基础库电容 `C15850`、补齐双 `5.1kΩ` Type-C CC 下拉 `C25905`、扩宽电源线宽，健康度从 `40` 升至 `100/100`。
  - *正常样例 2（SMT 降本 + DFM）*：STM32G070 控制板自动替换 8 类扩展库阻容为嘉立创免费基础库（单次贴片立省 `¥160` 换料费），将过远去耦电容移至 `<3mm` 并修复丝印压焊盘，导出标准 `BOM.csv` 与 `CPL.csv`。
  - *正常样例 3（外设扩展）*：RP2040 采集板新增 I2C `AHT20` 传感器并自动补齐双 `4.7kΩ` 上拉与复位上拉，锁定接插件 `J1` 保持 `0.00mm` 零偏移。
  - *异常样例 4（冲突阻断与容错）*：当指令要求移动锁定接口 `J_USB1`、将电源短接至 `GND`、引用幻觉引脚 `PIN_999` 或读取含损坏行的 `.esch2` 时，触发安全护栏输出结构化错误码并整单事务回滚，保证原 `.eprj3` 工程 100% 零损坏。

---

## 阶段 3：GitHub 公开仓库创建与连续 Commit 开发记录规范（极重要！）

赛事硬性要求：**“赛事期间新建 GitHub 公开仓库，从项目启动起保留真实、连续的 Commit 或 PR 记录，不得临近截止日期才一次性上传成品。”**

1. 登录 GitHub，**新建一个全新的 Public 公开仓库**（例如命名为 `jlc-eco-agent`，创建时**不要**勾选生成 README/License，保持空仓库以保留我们本地已建立的多阶段连续 Commit 历史）。
2. 在本地推送已有阶段式连续 Commit 记录：
   ```powershell
   cd C:\Users\10051\.gemini\antigravity\scratch\jlc-eco-agent
   git remote add origin https://github.com/<您的GitHub用户名>/jlc-eco-agent.git
   git push -u origin main
   ```
3. **持续迭代建议（冲刺高分技巧）**：
   在提交最终作品前，建议每隔几天在仓库中继续通过 Commit / PR 增加真实迭代记录，例如：
   - 配置 3~5 家大模型 API Key（如 DeepSeek、通义千问、Gemini、智谱 GLM、本地 Ollama）运行 `.\jlc-eco.cmd benchmark` 并提交实测 `docs/benchmark_results.json`（多验证一家厂商就多一份专家评审兼容性加分！）；
   - 用您自己在嘉立创EDA V4.1.70+ 中新建的 `.eprj3` 真实板卡跑一次审查与改版，作为第 5 个实板案例提交 Commit；
   - 邀请同学或社区朋友在 GitHub Issues 提试用反馈并通过 PR 修复优化（直接命中“社区影响力”评审维度！）。

---

## 阶段 4：3 分钟演示视频拍摄脚本与作品提交清单

录制屏幕即可（无需露脸或专业剪辑，发布至 B 站等公开平台，**视频标题/简介中务必带上话题 `#嘉立创EDA AI生态热身赛`**）：

1. **0:00 - 0:35 【痛点与场景介绍】**：展示 Web Studio (`python -m jlc_eco serve`) 界面，说明硬件工程师改版 `.eprj3` 工程时面临的 LDO 过热烧板、Type-C 不受电、SMT 扩展库换料费贵以及 AI 乱动锁定接插件的痛点。
2. **0:35 - 1:45 【正常改版实操演示】**：
   - 在界面或终端选择 **案例 1（5V 升 12V 工业供电）** 和 **案例 2（SMT 基础库降本）**，点击「执行闭环工程改版」；
   - 直观展示双画布 SVG 对比、健康度从 `40/68` 升至 `100/100`、单次 SMT 立省 `¥160` 换料费、生成的 `.eprj3` 文件以及导出的嘉立创 `BOM.csv` / `CPL.csv`（升级嘉立创EDA V4.1.70+ 后可同步演示在客户端打开改版前后的 `.eprj3` 工程）。
3. **1:45 - 2:30 【条件变化与异常场景处理（赛事必考项！）】**：
   - 点击界面上的 **「🛡️异常护栏拦截测试」**（或终端运行案例 4），演示当要求强行移动已锁定的 Type-C 接口 `J_USB1` 并把 `+3V3` 短接到 `GND` 时，系统立即触发 `[LOCKED_VIOLATION]` 与 `[POWER_GND_SHORT]` 拦截并事务回滚，原工程毫发无损！
4. **2:30 - 3:00 【目标验收对照与复现说明】**：
   - 打开 `docs/ACCEPTANCE_MATRIX.md` 与终端运行 `python tests/test_acceptance_suite.py`（7 项全绿 `OK`），对照立项目标说明已完成项、当前限制及一键复现方法。
