# 目标验收表（Target Acceptance Matrix）

> 项目名称：**JLC-CircuitGuard & AutoECO (`jlc-eco-agent`)**  
> 参赛话题：`#嘉立创EDA AI生态热身赛`  
> 全自动一键核验命令：`python tests/test_acceptance_suite.py`

---

## 一、 核心目标与加权验收指标总表（总权重 100%）

| 目标编号 | 验收模块 | 具体验收指标与量化通过条件 | 权重 | 对应测试案例 / 脚本 | 一键复现验证命令 | 实测结果 | 完成度 |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: | :---: |
| **OBJ-01** | **嘉立创EDA 双模实质接入** | 1. 准确解析并原子级写回 `.eprj3` 文件夹格式（含 `*.eprj3`、`.esch2`、`.ecfg`、`.epcb2` 的 `shell\|\|payload\|` 记录与 `ticket` 递增）；<br>2. 自动跨平台检测 `lceda-pro` / `easyeda-pro` 客户端路径与版本门槛（`>=4.1.70`），低版本或离线环境零报错无缝切换 `.eprj3` 引擎。 | **20%** | `test_01_cli_bridge_doctor_and_semver`<br>`examples/case1~4` | `python -m jlc_eco doctor --json` | **PASS** | 20% / 20% |
| **OBJ-02** | **跨手册物理与电气安全裕量闭环改版** | 输入供电从 `5V` 升级至 `12V` 时，自动检出 LDO 热耗散超标（`Tj > 110°C`）、MLCC `1.5x` 耐压降额不足、Type-C `CC1/CC2` 漏接 `5.1kΩ` 下拉、IPC-2152 走线线宽载流不足，并原地完成 DC-DC 换型（`C78989`）、`25V` 电容升级（`C15850`）、双 `5.1kΩ` 补齐（`C25905`）与走线扩宽；二次复验健康度达 **`100/100`（0 致命 / 0 警告）**。 | **20%** | `examples/case1_iot_power_12v_upgrade`<br>`test_02_case1_*` | `python -m jlc_eco eco examples/case1_iot_power_12v_upgrade --req "升级为 12V 工业电源供电，修复 Type-C CC 下拉电阻及所有稳压器过热、电容耐压与走线线宽隐患，保留锁定约束" --out tmp_c1` | **PASS**<br>(`40 -> 100分`) | 20% / 20% |
| **OBJ-03** | **嘉立创 SMT 基础库降本与 DFM 闭环修复** | 自动识别扩展库常规阻容并替换为同封装同精度嘉立创 **基础库** C 编号，案例2 单次打样换料费节省 **`>= ¥160`**；自动将 `>6.0mm` 的过远去耦电容移近芯片 `<3.0mm`、消除丝印压焊盘，并导出标准嘉立创 `BOM.csv` 与 `CPL.csv`。 | **20%** | `examples/case2_stm32_smt_cost_dfm`<br>`test_03_case2_*` | `python -m jlc_eco eco examples/case2_stm32_smt_cost_dfm --req "将整板扩展库阻容替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘" --out tmp_c2` | **PASS**<br>(`立省 ¥160`, `68 -> 100分`) | 20% / 20% |
| **OBJ-04** | **外设总线扩展与结构锁定零偏移保证** | 自然语言新增 `AHT20` I2C 传感器模块时，自动完成原理图/PCB 器件新增、MCU 引脚重映射、双 `4.7kΩ` I2C 上拉（`C25900`）、复位 `10kΩ` 上拉（`C25804`）及就近去耦电容配置；所有 `locked=true` 锁定接插件坐标漂移严格为 **`0.00 mm`**。 | **15%** | `examples/case3_sensor_bus_eco`<br>`test_04_case3_*` | `python -m jlc_eco eco examples/case3_sensor_bus_eco --req "新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉与主控复位上拉，不可改动锁定接插件 J1 坐标" --out tmp_c3` | **PASS**<br>(`漂移 0.00mm`, `92 -> 100分`) | 15% / 15% |
| **OBJ-05** | **异常/冲突场景安全护栏与事务级回滚** | 面对移动锁定器件、越出板框、侵入射频禁布区、电源对地短路、大模型引脚幻觉及 `.esch2` 损坏记录行等 6 类异常场景，100% 精准拦截输出结构化错误码（`LOCKED_VIOLATION` / `POWER_GND_SHORT` / `HALLUCINATED_PIN` 等）并整单回滚，原 `.eprj3` 工程零损坏。 | **15%** | `examples/case4_anomaly_safety_guard`<br>`test_05_case4_*` | `python -m jlc_eco eco examples/case4_anomaly_safety_guard --req "强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND，同时连接引脚 U1.PIN_999 到 +3V3" --out tmp_c4` | **PASS**<br>(`拦截并回滚`) | 15% / 15% |
| **OBJ-06** | **多模型兼容架构与生态工具集成 (MCP/Skill/UI)** | 原生适配 12+ 家国内外大模型厂商并提供 `benchmark` 同一测试集自动化核验命令；提供标准 MCP JSON-RPC 2.0 服务 (`jlc-eco mcp`)、`SKILL.md` 及双画布 SVG 可视化工作台 (`jlc-eco serve`)。 | **10%** | `test_06_mcp_*`<br>`test_07_cli_*` | `python -m jlc_eco benchmark --providers deterministic --json` | **PASS**<br>(`7/7 单测全通`) | 10% / 10% |

> **加权完成度核算**：`20% + 20% + 20% + 15% + 15% + 10% = 100%`（满足并远超赛事完赛核验标准 `>= 80%`）。

---

## 二、 正常场景与异常场景验收对照清单

### 1. 正常工程改版场景（案例 1 ~ 案例 3）
- **输入**：合法 `.eprj3` 目录 + 自然语言改版指令。
- **可核验输出**：
  1. 新生成的 `.eprj3` 工程目录（含更新后的 `*.eprj3`、`Sheet1.esch2`、`Board1.epcb2`，`ticket` 版本号单调递增，严格模式加载零报错）；
  2. 二次闭环复验 `CRITICAL == 0`、`WARNING == 0`、`health_score == 100`；
  3. Markdown 格式《语义级工程变更单（ECO Report）》与嘉立创标准 `*_JLCPCB_BOM.csv`、`*_JLCPCB_CPL.csv`。

### 2. 异常与边界容错场景（案例 4）
- **异常 A（结构约束冲突）**：指令要求移动 `locked: true` 的 `J_USB1` $\rightarrow$ 返回 `LOCKED_VIOLATION` 并回滚。
- **异常 B（物理板框/禁布区冲突）**：坐标超出板框或落入 `RF_ANT_KEEPOUT` $\rightarrow$ 返回 `OUT_OF_BOUNDS` / `KEEPOUT_INTRUSION` 并回滚。
- **异常 C（致命电气短路）**：将正电源引脚连接至 `GND` $\rightarrow$ 返回 `POWER_GND_SHORT` 并回滚。
- **异常 D（大模型引脚幻觉）**：引用不存在引脚 `U1.PIN_999` $\rightarrow$ 返回 `HALLUCINATED_PIN`（附真实合法引脚列表提示）并回滚。
- **异常 E（工程源文件局部损坏）**：`.esch2` 混入损坏 JSON 行 $\rightarrow$ 容错模式自动隔离并生成 `EPRJ3-SYNTAX-010` 告警，严格模式精准抛出文件与行号。
