---
name: jlc-eco-skill
description: 嘉立创EDA (.eprj3 & lceda-pro CLI) 智能电路裕量审查、嘉立创SMT基础库降本与自动化工程改版(Auto-ECO) AI Agent Skill。当用户需要审查嘉立创EDA工程电气/热/DFM风险、自然语言增量改版、替换SMT基础库料号或导出BOM/CPL时激活。
---

# JLC-CircuitGuard & AutoECO Skill (`jlc-eco-skill`)

本 Skill 让 AI 编程助手（Claude Code、Google Antigravity、Cursor、Trae、QwenCode、Codex 等）能够以资深硬件与 DFM 工程师的工作流，安全地对 **嘉立创EDA专业版 (`.eprj3` 工程与 `lceda-pro` CLI)** 执行深度审查与闭环工程改版。

## 标准闭环执行规程 (Discover -> Audit -> Safe ECO -> Re-verify -> Export)

### 第 1 步：检测环境与 EDA 桥接状态
```bash
python -m jlc_eco doctor --json
```
- 若 `cli_version_supported == true` 且 `bridge_connected == true`，可结合 `lceda-pro session list` 与 `lceda-pro invoke --ext-uuid eda` 实时联动画布；
- 否则自动使用原生 `.eprj3` 无头引擎对工程目录进行原子级读写。

### 第 2 步：执行 10 大类物理与量产预审 (Pre-Audit)
```bash
python -m jlc_eco audit "<path_to_eprj3_dir>" --json
```
重点关注：
- `PWR-THERM-001`（稳压器结温 $T_J$ 与输入耐压）
- `ELEC-CAP-002`（MLCC 1.5 倍耐压降额裕量）
- `PROTO-USBC-003` / `PROTO-I2C-004` / `PROTO-RST-005`（Type-C CC 5.1kΩ、I2C 上拉、复位抗干扰）
- `PCB-DECAP-006` / `PCB-IPC2152-007` / `PCB-DFM-008`（去耦欧氏距离、IPC-2152 载流线宽、丝印压焊盘）
- `JLC-SMT-009`（嘉立创 SMT 扩展库换料费 ¥20/项 免费基础库替代方案）

### 第 3 步：执行带 6 道硬件安全护栏的事务级工程改版 (Auto-ECO)
```bash
python -m jlc_eco eco "<path_to_eprj3_dir>" \
  --req "<用户的自然语言改版需求>" \
  --out "<output_eprj3_dir>" \
  --report "<output_eco_report.md>"
```
- **铁律**：严禁绕过锁定约束（`locked == true`）、严禁越过板框或侵入射频禁布区、严禁虚构不存在的器件引脚。若触发 `GUARDRAIL_BLOCKED`，向用户报告具体错误码（如 `LOCKED_VIOLATION`、`POWER_GND_SHORT`、`HALLUCINATED_PIN`）及修复建议。

### 第 4 步：导出嘉立创 SMT 制造文件
```bash
python -m jlc_eco export-jlc "<output_eprj3_dir>" --out "<manufacturing_dir>"
```
生成可直接上传嘉立创下单助手的标准 `*_JLCPCB_BOM.csv` 与 `*_JLCPCB_CPL.csv`。
