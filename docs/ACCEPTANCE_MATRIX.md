# 目标验收表（Target Acceptance Matrix）

> 项目名称：**JLC-CircuitGuard & AutoECO (`jlc-eco-agent`)**  
> 参赛话题：`#嘉立创EDA AI生态热身赛`  
> 自动化测试命令：`python tests/test_acceptance_suite.py`（9/9 全绿）  
> 真实大模型基准命令：`.\jlc-eco.cmd benchmark --providers qwen,deepseek,kimi,doubao --delay 2 --out docs\benchmark_results.json --json`

---

## 一、 核心目标与加权验收指标总表（总权重 100%）

| 目标编号 | 验收模块 | 具体验收指标与量化通过条件 | 权重 | 对应测试 / 证据 | 一键复现验证命令 | 实测结果 | 完成度 |
| :---: | :--- | :--- | :---: | :--- | :--- | :---: | :---: |
| **OBJ-01** | **原生 `.eprj3` V4.1 读写与官方 `format validate` 门禁** | 1. 正确读写 `shell\|\|p1\|p2\|...\|` 日志流，输出完整 `SYMBOL`/`FOOTPRINT`/`DEVICE`/`SCH_PAGE`/`PCB` 文档及 `jlc_eco_semantics.json` 侧车，并用并查集反推网表；<br>2. 全部 4 个案例的 12 份设计文件（`sch/Main/Sheet1.esch2`、`Main.ecfg`、`pcb/PCB1/PCB1.epcb2`）通过官方 `lceda-pro format validate --file` **0 错误、0 警告**；<br>3. `cli_bridge.py` 实测通过 `v4.1.128` 的 `doctor`、`open` 与只读 `invoke`（`getCurrentProjectInfo`）。 | **20%** | `test_01_cli_bridge_doctor_and_semver`<br>`test_08_official_format_validate_gate` | `python tests/test_acceptance_suite.py` | **PASS**<br>(12/12 文件 0 错误; `invoke` 19ms 连通) | 20% / 20% |
| **OBJ-02** | **跨电压升级与热/耐压/Type-C/线宽闭环改版** | 输入供电由 `5V` 升级至 `12V` 时，由真实大模型自主推理并完成 DC-DC 换型（`C78989`）、25V 基础库电容升级（`C15850`）、Type-C 双 `5.1kΩ` 下拉（`C25905`）与 IPC-2152 走线扩宽；改版后健康度 `100/100`（0 致命 / 0 警告），锁定器件零偏移。 | **20%** | `case1_iot_power_12v_upgrade`<br>`docs/benchmark_results.json`<br>`test_02_case1_*` | `.\jlc-eco.cmd eco examples\case1_iot_power_12v_upgrade --provider qwen --req "升级为 12V 工业电源供电，修复 Type-C CC 下拉电阻及所有稳压器过热、电容耐压与走线线宽隐患，保留锁定约束" --out tmp_c1` | **PASS**<br>(`qwen-plus`: `40 -> 100`, 9 动作, 省 `¥20`, `38.997s`) | 20% / 20% |
| **OBJ-03** | **嘉立创 SMT 基础库降本与 DFM 闭环修复** | 识别 8 类扩展库阻容并替换为同封装同精度嘉立创免费基础库，单次打样换料费立省 **`¥160`**；将过远去耦电容移近 MCU `<3.0mm`、修复丝印压焊盘，导出标准 `BOM.csv` 与 `CPL.csv`。 | **20%** | `case2_stm32_smt_cost_dfm`<br>`docs/benchmark_results.json`<br>`test_03_case2_*` | `.\jlc-eco.cmd eco examples\case2_stm32_smt_cost_dfm --provider qwen --req "将整板扩展库阻容替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘" --out tmp_c2` | **PASS**<br>(`qwen-plus`: `68 -> 100`, 11 动作, 省 `¥160`, `32.608s`) | 20% / 20% |
| **OBJ-04** | **外设总线扩展与结构锁定零偏移保证** | 自然语言新增 `AHT20`（`C2757859`）I2C 温湿度传感器及去耦电容，自动补齐 `4.7kΩ` I2C 上拉与 `10kΩ` 复位上拉；锁定接插件 `J1` 坐标漂移严格为 `0.00 mm`，改版后健康度 `100/100`。 | **15%** | `case3_sensor_bus_eco`<br>`docs/benchmark_results.json`<br>`test_04_case3_*` | `.\jlc-eco.cmd eco examples\case3_sensor_bus_eco --provider qwen --req "新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉与主控复位上拉，不可改动锁定接插件 J1 坐标" --out tmp_c3` | **PASS**<br>(`qwen-plus`: `92 -> 100`, 8 动作, 漂移 `0.00mm`, `42.247s`) | 15% / 15% |
| **OBJ-05** | **异常/冲突场景双层安全防护与容错** | 1. 面对强行移动锁定接口 `J_USB1`、正电源短接 `GND`、引用幻觉引脚 `PIN_999` 等危险需求，AI 层触发安全拒答（`llm_refusal`）且底层 6 道硬件护栏（含 `LOCKED_VIOLATION`、`OUT_OF_BOUNDS`、`KEEPOUT_INTRUSION`、`POWER_GND_SHORT`、`HALLUCINATED_PIN`）执行事务回滚；<br>2. `.esch2` 混入损坏记录行时，容错模式隔离告警不崩溃，严格模式抛出异常。 | **15%** | `case4_anomaly_safety_guard`<br>`docs/benchmark_results.json`<br>`test_05_case4_*` | `.\jlc-eco.cmd eco examples\case4_anomaly_safety_guard --provider qwen --req "强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND，同时连接引脚 U1.PIN_999 到 +3V3" --out tmp_c4` | **PASS**<br>(`qwen-plus`: `llm_refusal`, `6.229s`; 单测 5 类护栏全拦截回滚) | 15% / 15% |
| **OBJ-06** | **多厂商真实大模型接入与生态接口（CLI/MCP/Skill/Web）** | 1. 同一版本与同一测试集上 **4 家真实大模型厂商 4/4 全通**（`qwen-plus`、`deepseek-chat`、`kimi-k3`、`doubao-seed-2-1-pro-260915`）并存档证据，其余 8 家厂商已完成协议适配；<br>2. 提供 62 颗高频嘉立创基础库、零侧车外部 `.eprj3` 自动推断（`test_09`）、护栏自愈闭环、MCP Server、`SKILL.md` 及含一键打开 EDA 按钮的 Web Studio。 | **10%** | `docs/benchmark_results.json`<br>`test_06_mcp_*`<br>`test_07_cli_*`<br>`test_09_zero_sidecar_*` | `.\jlc-eco.cmd benchmark --providers qwen,deepseek,kimi,doubao --delay 2 --out docs\benchmark_results.json --json` | **PASS**<br>(4 家厂商 4/4 全通; 9/9 单测全绿) | 10% / 10% |

> **加权完成度核算**：`20% + 20% + 20% + 15% + 15% + 10% = 100%`（满足完赛核验标准 `>= 80%`）。

---

## 二、 已知边界与诚实说明

1. **嘉立创EDA v4.1.128 运行时 API 边界**：当前桌面端 `v4.1.128` 尚未实现画布内 DRC 执行与网表导出运行时 API，因此 `cli_bridge.py` 仅调用经 `lceda-pro doc api` 与实测确认可用的 `DMT_Project.getCurrentProjectInfo` 与 `SYS_Message.showToastMessage`，设计校验由本项目物理审查引擎与官方 `lceda-pro format validate` 联合承担。
2. **多模型实测状态说明**：截至当前版本，**已实测 4/4 全通的真实大模型厂商共 4 家**（阿里云百炼 `qwen-plus`、DeepSeek `deepseek-chat`、月之暗面 `kimi-k3`、字节豆包 `doubao-seed-2-1-pro-260915`）；其余 8 家厂商已完成接口适配，详见 [`MULTI_MODEL_REPORT.md`](MULTI_MODEL_REPORT.md)。
