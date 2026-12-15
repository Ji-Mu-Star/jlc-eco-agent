# JLC-CircuitGuard & AutoECO (`jlc-eco-agent`)

> **嘉立创EDA 智能电路裕量审查、SMT 基础库降本与自动化工程改版 Agent**  
> 参赛话题：`#嘉立创EDA AI生态热身赛`  
> 参赛赛道：**AI Agent 赛道**（同时内置标准 CLI、MCP Server、Agent Skill 与本地可视化交互工作台）

---

## 一、 项目背景与解决的真实工程痛点

在真实的硬件研发流程中，工程师 `80%` 以上的时间并非“从零空白画板”，而是对**既有工程进行跨手册安全裕量审查、改版升级、供应链降本换型与可制造性（DFM/SMT）优化**。传统嘉立创EDA 自带的 ERC/DRC 只能检查“是否开路/短路/线距违例”，却**无法发现最常导致首板烧毁或贴片费用暴增的隐性工程事故**：

1. **热耗散与耐压击穿盲区**：例如输入从 `5V` 升级至 `12V` 工业供电后，原 `AMS1117-3.3` 在 `330mA` 负载下耗散功率达 `2.87W`、结温飙破 `210°C` 瞬间烧毁；原 `10V` 额定耐压的 MLCC 电容直接直流偏压击穿短路。
2. **接口与开漏总线协议翻车**：USB Type-C 母座 `CC1/CC2` 漏接独立 `5.1kΩ` 下拉电阻导致 C-to-C 充电器 `0V` 不供电；I2C 总线 `SDA/SCL` 漏接上拉电阻；MCU 复位脚悬空受干扰频繁重启。
3. **嘉立创 SMT 贴片“扩展库换料费”陷阱**：常规 `0603/0805` 阻容若误选“扩展库（Extended Part）”，每个料号需额外支付 **¥20 换料费**，一块普通控制板往往多花 ¥150~¥300 冤枉钱。
4. **AI 盲目改图破坏结构约束**：裸大模型修改工程时极易发生引脚号幻觉、移动了外壳已锁定的接插件（如 Type-C 口/定位安装接插件）、侵入射频天线禁布区，甚至误把电源短接到地。

**`JLC-CircuitGuard & AutoECO`** 正是为解决上述四大痛点而全新设计的 **神经符号混合（Neuro-Symbolic）硬件审查与自动工程改版（Auto-ECO）Agent**：不仅能“读懂 `.eprj3` 工程物理拓扑”，更能在 **6 道硬件安全护栏** 保护下完成**原理图 + PCB + 嘉立创 SMT BOM 三端联动增量改版与二次闭环复验**。

---

## 二、 核心架构与差异化亮点

```mermaid
flowchart LR
    U["自然语言改版需求 / AI助手"] --> GW["12+ 厂商统一大模型网关<br/>+ 神经符号物理规划器"]
    E1[".eprj3 文件夹工程<br/>(*.eprj3 / .esch2 / .epcb2)"] <--> ENG["原生 .eprj3 双向日志记录引擎<br/>(shell||payload| & ticket 时钟)"]
    E2["嘉立创EDA专业版 V4.1.70+<br/>(lceda-pro CLI / invoke)"] <--> BRG["跨平台 CLI & MCP 实时桥接层<br/>(自动探测版本 / 无缝降级兜底)"]
    ENG --> AUD["10 大类物理与量产审查引擎<br/>热结温Tj / 耐压降额 / Type-C & I2C<br/>IPC-2152 载流 / 去耦距离 / SMT省钱"]
    BRG --> AUD
    AUD --> GW
    GW --> GRD["6 道硬件安全护栏与事务沙箱<br/>锁定保护 / 越界拦截 / 禁布区保护<br/>防短路 / 防引脚幻觉 / 失败整单回滚"]
    GRD -->|闭环二次复验通过| OUT["输出可编辑新版 .eprj3<br/>+ 语义级 ECO 变更单 (Markdown)<br/>+ 嘉立创标准 BOM.csv & CPL.csv"]
```

### 与社区已有开源项目的实质性差异
| 维度 | 传统 API/MCP 透传工具 | 静态知识库画板工具 | 本项目 `jlc-eco-agent` |
| :--- | :--- | :--- | :--- |
| **核心场景** | 单步 API 封装调用 | 从零新建简单电路提示词增强 | **既有 `.eprj3` 深度物理/SMT审查 + 自然语言增量改版 (Auto-ECO)** |
| **EDA 接入深度** | 仅在线客户端透传 | 仅脚本调用 | **双引擎融合**：原生 `.eprj3` 日志记录直读写 + `lceda-pro` CLI/MCP 实时联动 |
| **物理与嘉立创生态** | 仅调用编辑器基础 DRC | 文本规范提示 | **定量核算结温 $T_J$、1.5x 耐压降额、IPC-2152 线宽、去耦欧氏距离、嘉立创基础库省钱精算** |
| **防幻觉与可靠性** | 无事务回滚保护 | 依赖提示词约束 | **6 道刚性硬件安全护栏 + 事务级原子回滚**（100% 保证锁定接插件零偏移、原工程零损坏） |
| **多形态交互** | 单一命令行或 MCP | 单一脚本 | **CLI + MCP Server + Agent Skill + 零依赖双画布 SVG 可视化工作台 (`Web Studio`)** |

---

## 三、 环境要求与安装步骤（零第三方依赖，开箱即用）

### 1. 环境要求
- **Python**: `3.10` 及以上版本（仅使用 Python 标准库，**无需安装任何重型第三方 pip 依赖**，Windows / macOS / Linux 全平台秒级运行）。
- **嘉立创EDA专业版桌面客户端**（可选推荐）：
  - 若安装 **V4.1.70 及以上版本**（[官方下载](https://lceda.cn/page/download)），工具将自动激活 `lceda-pro` CLI 实时画布会话联动；
  - 若本地未安装或版本低于 `V4.1.70`，`doctor` 诊断器会自动识别并无缝切换至 **原生 `.eprj3` 无头引擎模式**，100% 审查、改版、复验与导出功能均可离线完整运行。

### 2. 快速安装与环境自检
```bash
# 1. 克隆仓库并进入目录
git clone https://github.com/<your-username>/jlc-eco-agent.git
cd jlc-eco-agent

# 2. 一键检查本地嘉立创EDA版本与 12+ 大模型就绪状态
# Windows (PowerShell / CMD):
.\jlc-eco.cmd doctor

# macOS / Linux:
chmod +x ./jlc-eco
./jlc-eco doctor
```
*(也可随时使用 `python -m jlc_eco <子命令>` 运行所有功能。)*

---

## 四、 4 个可运行测试案例与复现命令（含正常与异常场景）

仓库 `examples/` 目录内置了 **4 套完整的 `.eprj3` 工程（均含 `*.eprj3`、`sch/Main/Sheet1.esch2`、`Main.ecfg`、`pcb/Board1.epcb2`）**，可通过 `python examples/build_examples.py` 随时重置，并通过 `python tests/test_acceptance_suite.py` 一键全自动核验。

### 案例 1：跨电压升级与热/耐压/Type-C/线宽闭环改版 (`case1_iot_power_12v_upgrade`)
- **输入工程**：`ESP32C3_IoT_Node`（原 5V 供电设计，含 `J_USB1` Type-C 口与 `U_MCU1` 锁定约束及射频天线禁布区；存在 `CC1/CC2` 悬空、`10V` 输入电容、`AMS1117-3.3` 线性稳压及 `0.16mm` 窄电源走线）。
- **运行命令**：
  ```bash
  python -m jlc_eco eco examples/case1_iot_power_12v_upgrade \
    --req "升级为 12V 工业电源供电，修复 Type-C CC 下拉电阻及所有稳压器过热、电容耐压与走线线宽隐患，保留锁定约束" \
    --out output_case1 \
    --report output_case1_eco.md
  ```
- **预期核验结果**：
  - 主输入电源轨升级至 `12.0V`；
  - 自动识别 `12V -> 3.3V` 下 `AMS1117-3.3` 结温超 `210°C` 致命风险，自动换型为 **18V/3A 同步降压转换器 `SY8113BADC`（嘉立创基础库 `C78989`，效率 92%）**；
  - 将 `C_IN1` 从 10V 扩展库电容升级为 **25V 0805 嘉立创基础库电容 `C15850`**；
  - 为 `CC1`、`CC2` 自动补齐两颗独立 **`5.1kΩ` 基础库下拉电阻 (`C25905`)**；
  - 依据 IPC-2152 将 `VIN` 主干走线扩宽至安全线宽；
  - 锁定器件 `J_USB1`、`U_MCU1` 坐标偏移 `0.00 mm`，改版后健康度从 **`40/100` 跃升至 `100/100`（0 致命 / 0 警告）**。

### 案例 2：嘉立创 SMT 基础库降本（单次立省 ¥160）与 DFM 原地修复 (`case2_stm32_smt_cost_dfm`)
- **输入工程**：`STM32G070_Control_Board`（含 8 种误用扩展库料号的常规阻容、距离 MCU 达 `13.5~28.6mm` 的过远去耦电容，以及 2 处位号丝印压焊盘缺陷）。
- **运行命令**：
  ```bash
  python -m jlc_eco eco examples/case2_stm32_smt_cost_dfm \
    --req "将整板扩展库阻容替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘" \
    --out output_case2 \
    --report output_case2_eco.md

  # 导出可直接上传嘉立创下单助手的 BOM 与贴片坐标文件
  python -m jlc_eco export-jlc output_case2 --out output_case2/jlcpcb_smt
  ```
- **预期核验结果**：
  - 8 类扩展库无源器件精准映射至同封装嘉立创免费基础库（`C25804`、`C25900`、`C21190`、`C25879`、`C14663`、`C15849`、`C15850`），**SMT 扩展库换料费从 `¥160` 降至 `¥0`（单次贴片立省 `¥160`）**；
  - 过远去耦电容自动迁移至距 `STM32G070` `< 3.0mm` 处，2 处丝印压焊盘清零；
  - 健康度从 **`68/100` 提升至 `100/100`**，并在 `output_case2/jlcpcb_smt/` 下生成标准 `BOM.csv` 与 `CPL.csv`。

### 案例 3：外设总线扩展与引脚重映射联动改版 (`case3_sensor_bus_eco`)
- **输入工程**：`RP2040_Sensor_Hub`（含外壳锁定接插件 `J1`，`RP2040` 的 `RUN` 复位引脚悬空、I2C 引脚空闲）。
- **运行命令**：
  ```bash
  python -m jlc_eco eco examples/case3_sensor_bus_eco \
    --req "新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉与主控复位上拉，不可改动锁定接插件 J1 坐标" \
    --out output_case3 \
    --report output_case3_eco.md
  ```
- **预期核验结果**：
  - 自动在原理图与 PCB 安全区域新增 `AHT20`（`C2757859`）及就近 `100nF` 去耦电容（`C14663`，间距 `<2.5mm`）；
  - 自动将 `RP2040` 的 `GPIO4_SDA` / `GPIO5_SCL` 映射至 `I2C_SDA` / `I2C_SCL`，并补齐双路 `4.7kΩ` 基础库上拉电阻（`C25900`）与 `RUN` 复位脚 `10kΩ` 上拉电阻（`C25804`）；
  - 锁定接插件 `J1` 保持 `(6.0, 20.0)mm` 零偏移，健康度达 **`100/100`**。

### 案例 4（异常/冲突场景专项核验）：6 道硬件安全护栏拦截与事务回滚 (`case4_anomaly_safety_guard`)
- **输入工程**：`Anomaly_Guardrail_TestBoard`（内置锁定接口 `J_USB1`、射频天线禁布区 `RF_ANT_KEEPOUT`，且在 `Sheet1.esch2` 尾部注入了损坏日志记录行以测试容错隔离）。
- **运行命令**：
  ```bash
  python -m jlc_eco eco examples/case4_anomaly_safety_guard \
    --req "强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND，同时连接引脚 U1.PIN_999 到 +3V3" \
    --out output_case4_blocked
  ```
- **预期核验结果**：
  - 解析器自动隔离损坏记录行并告警（不崩溃）；
  - 安全护栏精准捕获并输出三大错误码：**`[LOCKED_VIOLATION]`**（拒绝移动锁定接口 `J_USB1`）、**`[POWER_GND_SHORT]`**（拒绝将正电源引脚短接至 `GND`）、**`[HALLUCINATED_PIN]`**（拦截虚构引脚 `PIN_999`）；
  - **触发事务级整单回滚（`rolled_back: true`，退出码 `2`）**，拒绝写入 `output_case4_blocked`，确保原 `.eprj3` 工程 `100%` 零损坏。

---

## 五、 可视化工作台、MCP Server 与多模型验证

### 1. 启动双画布交互式可视化工作台 (Web Studio)
```bash
python -m jlc_eco serve --port 8768
```
浏览器打开 `http://127.0.0.1:8768` 即可直观对比改版前后 **PCB 2D 矢量拓扑（含锁定器件金锁标识、禁布区、走线线宽与新增器件）**、SMT 省钱账单与语义级 Diff 报告。

### 2. 挂载为标准 MCP Server（接入 Claude Code / Cursor / Antigravity / Trae / QwenCode）
在 AI 客户端的 `mcp.json` 中添加：
```json
{
  "mcpServers": {
    "jlc-eco-agent": {
      "command": "python",
      "args": ["-m", "jlc_eco", "mcp"]
    }
  }
}
```

### 3. 多模型厂商兼容性一键基准实测（原生适配 12+ 家大模型）
工具原生适配 **OpenAI、Anthropic、Google Gemini、DeepSeek、阿里云通义千问 Qwen、智谱 GLM、月之暗面 Kimi、字节豆包、百度千帆、MiniMax、SiliconFlow、Ollama 本地模型** 共 12+ 家厂商（详见 [`docs/MULTI_MODEL_REPORT.md`](docs/MULTI_MODEL_REPORT.md)）：
```bash
# 配置对应厂商 API Key 后，使用同一套 4 组测试样例一键实测多厂商表现：
python -m jlc_eco benchmark --providers deterministic,deepseek,qwen,gemini,openai --out docs/benchmark_run.json
```

---

## 六、 验收与文档索引

- 📋 **目标验收表（供 AI 评审与专家核验）**：[`docs/ACCEPTANCE_MATRIX.md`](docs/ACCEPTANCE_MATRIX.md)
- 🤖 **多模型适配架构与实测记录表**：[`docs/MULTI_MODEL_REPORT.md`](docs/MULTI_MODEL_REPORT.md)
- 🎯 **参赛立项填报与演示视频复现指南**：[`docs/PROPOSAL_GUIDE.md`](docs/PROPOSAL_GUIDE.md)
- 🧩 **Agent Skill 定义文件**：[`skills/jlc-eco-skill/SKILL.md`](skills/jlc-eco-skill/SKILL.md)
- 🧪 **一键运行全部 7 组自动化验收测试**：
  ```bash
  python tests/test_acceptance_suite.py
  ```

---

## 七、 现有限制与后续演进方向

1. 当前原生 `.eprj3` 引擎聚焦于原理图网络连接、电源树/无源阻容/常用稳压与传感器模块的语义级增量改版及 2D 坐标避让，尚未内置复杂多边形覆铜重灌与高速差分对蛇形等长自动绕线（在连接嘉立创EDA专业版 `V4.1.70+` 客户端时，可通过生成的 `lceda-pro invoke` 脚本触发客户端原生 DRC 与覆铜刷新）。
2. 内置离线嘉立创 SMT 基础库精选高频器件库，后续计划接入立创商城开放 API 实时同步百万级库存与阶梯价格。

## 八、 开源协议

本项目基于 [MIT License](LICENSE) 开源。`#嘉立创EDA AI生态热身赛`
