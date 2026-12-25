"""
Automated End-to-End Acceptance Verification Suite for JLC-CircuitGuard & AutoECO.

Maps 1:1 to `docs/ACCEPTANCE_MATRIX.md` (赛事《目标验收表》全自动核验脚本).
Run:
  python tests/test_acceptance_suite.py
or:
  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from examples.build_examples import build_all
from jlc_eco.audit_engine import run_full_audit
from jlc_eco.cli import main as cli_main
from jlc_eco.cli_bridge import LcedaCliBridge, parse_semver
from jlc_eco.diff_exporter import export_jlcpcb_bom_and_cpl
from jlc_eco.eco_planner import apply_actions_with_guardrails, run_end_to_end_eco
from jlc_eco.eprj3_engine import Eprj3FormatError, load_eprj3_project
from jlc_eco.llm_providers import PROVIDER_REGISTRY, extract_json_object
from jlc_eco.mcp_server import handle_jsonrpc_message
from jlc_eco.models import EcoAction


class JlcEcoAcceptanceTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        build_all()
        cls.examples_dir = REPO_ROOT / "examples"
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="jlc_eco_test_"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def test_01_cli_bridge_doctor_and_semver(self) -> None:
        """[验收项 T1] 跨平台嘉立创EDA CLI探测与版本门槛 (>=4.1.70) 校验"""
        self.assertLess(parse_semver("3.2.149"), (4, 1, 70))
        self.assertGreaterEqual(parse_semver("4.1.118"), (4, 1, 70))
        status = LcedaCliBridge().doctor()
        self.assertIn(status.mode, ("live_cli_and_eprj3", "eprj3_offline_fallback"))

    def test_02_case1_power_12v_upgrade_closed_loop(self) -> None:
        """[验收项 T2 / 测试案例1] ESP32-C3 节点板 12V 供电升级后物理热/耐压/Type-C/线宽闭环修复"""
        src_dir = self.examples_dir / "case1_iot_power_12v_upgrade"
        out_dir = self.tmp_dir / "case1_out"
        proj = load_eprj3_project(src_dir, strict=True)

        # Simulate upgrading VIN rail to 12V via transactional ECO action, then verify closed-loop remediation
        upgraded, _, blocked, rb = apply_actions_with_guardrails(
            proj,
            [EcoAction("SET_POWER_RAIL", "VIN", {"voltage_v": 12.0, "max_current_ma": 650.0})],
            atomic_rollback=True,
        )
        self.assertFalse(rb)
        self.assertEqual(blocked, [])
        pre_12v_audit = run_full_audit(upgraded)
        self.assertGreaterEqual(pre_12v_audit.critical_count, 3)

        res = run_end_to_end_eco(
            project=upgraded,
            requirement="修复所有热耗散、电容耐压、Type-C CC 与走线载流隐患",
            output_dir=out_dir,
            provider="deterministic",
        )
        self.assertTrue(res.ok)
        self.assertFalse(res.rolled_back)
        self.assertEqual(res.after_audit.critical_count, 0)
        self.assertEqual(res.after_audit.warning_count, 0)
        self.assertEqual(res.after_audit.health_score, 100)
        self.assertTrue(res.semantic_diff["locked_constraints_check"]["all_preserved"])

        revised = load_eprj3_project(out_dir, strict=True)
        reg = revised.get_component("U_REG1")
        self.assertIsNotNone(reg)
        self.assertEqual(reg.lcsc, "C78989")  # Upgraded to SY8113BADC 18V Buck!
        cin = revised.get_component("C_IN1")
        self.assertEqual(cin.lcsc, "C15850")  # Upgraded to 10uF/25V C0805 JLCPCB Basic MLCC preserving 0805 pads!

    def test_03_case2_jlcpcb_smt_cost_and_dfm_closed_loop(self) -> None:
        """[验收项 T3 / 测试案例2] STM32G070 控制板 嘉立创SMT基础库降本(立省¥160) + 去耦距离/丝印DFM修复"""
        src_dir = self.examples_dir / "case2_stm32_smt_cost_dfm"
        out_dir = self.tmp_dir / "case2_out"
        proj = load_eprj3_project(src_dir, strict=True)
        before_audit = run_full_audit(proj)
        self.assertGreaterEqual(before_audit.potential_smt_savings_cny, 160.0)

        res = run_end_to_end_eco(
            project=proj,
            requirement="将整板扩展库阻容替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘",
            output_dir=out_dir,
            provider="deterministic",
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.after_audit.critical_count, 0)
        self.assertEqual(res.after_audit.warning_count, 0)
        self.assertEqual(res.after_audit.health_score, 100)
        saved_cny = res.semantic_diff["metrics_comparison"]["smt_feeder_fee_cny"]["saved_cny"]
        self.assertEqual(saved_cny, 160.0)

        # Verify BOM & CPL CSV export
        revised = load_eprj3_project(out_dir, strict=True)
        bom_p, cpl_p = export_jlcpcb_bom_and_cpl(revised, self.tmp_dir / "case2_mfg")
        self.assertTrue(bom_p.is_file())
        self.assertTrue(cpl_p.is_file())
        with bom_p.open("r", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["Comment", "Designator", "Footprint", "LCSC Part #"])

    def test_04_case3_sensor_bus_expansion_closed_loop(self) -> None:
        """[验收项 T4 / 测试案例3] RP2040 采集板 新增 I2C AHT20 温湿度模块 + 上拉电阻/复位抗干扰联动改版"""
        src_dir = self.examples_dir / "case3_sensor_bus_eco"
        out_dir = self.tmp_dir / "case3_out"
        proj = load_eprj3_project(src_dir, strict=True)

        # Add AHT20 + its decoupling cap + MCU I2C mapping via structured ECO actions, then run audit remediation
        expanded, _, blocked, rb = apply_actions_with_guardrails(
            proj,
            [
                EcoAction("CONNECT_PIN_NET", "U1", {"pin": "6", "net": "I2C_SDA"}),
                EcoAction("CONNECT_PIN_NET", "U1", {"pin": "7", "net": "I2C_SCL"}),
                EcoAction(
                    "ADD_COMPONENT",
                    "U2",
                    {
                        "designator": "U2",
                        "value": "AHT20",
                        "footprint": "SMD-6P-3.0x3.0",
                        "lcsc": "C2757859",
                        "category": "SENSOR",
                        "x_mm": 35.0,
                        "y_mm": 20.0,
                        "pins": [
                            {"number": "1", "name": "VIN", "net": "+3V3", "elec_type": "POWER_IN"},
                            {"number": "2", "name": "SDA", "net": "I2C_SDA", "elec_type": "I2C_SDA"},
                            {"number": "3", "name": "GND", "net": "GND", "elec_type": "GND"},
                            {"number": "4", "name": "SCL", "net": "I2C_SCL", "elec_type": "I2C_SCL"},
                        ],
                    },
                ),
                EcoAction(
                    "ADD_COMPONENT",
                    "C2",
                    {
                        "designator": "C2",
                        "value": "100nF",
                        "footprint": "C0603",
                        "lcsc": "C14663",
                        "category": "C",
                        "x_mm": 37.2,
                        "y_mm": 20.0,
                        "pins": [
                            {"number": "1", "name": "1", "net": "+3V3", "elec_type": "PASSIVE"},
                            {"number": "2", "name": "2", "net": "GND", "elec_type": "PASSIVE"},
                        ],
                    },
                ),
            ],
            atomic_rollback=True,
        )
        self.assertFalse(rb)
        self.assertEqual(blocked, [])

        res = run_end_to_end_eco(
            project=expanded,
            requirement="补齐新增 I2C 总线上拉电阻与主控复位上拉，保留锁定接插件 J1 坐标",
            output_dir=out_dir,
            provider="deterministic",
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.after_audit.critical_count, 0)
        self.assertEqual(res.after_audit.warning_count, 0)
        self.assertEqual(res.after_audit.health_score, 100)
        self.assertTrue(res.semantic_diff["locked_constraints_check"]["all_preserved"])

        revised = load_eprj3_project(out_dir, strict=True)
        self.assertTrue(any(c.lcsc == "C2757859" for c in revised.components))  # AHT20 added
        pullups = [c for c in revised.components if c.lcsc == "C25900"]
        self.assertGreaterEqual(len(pullups), 2)  # SDA + SCL 4.7k pull-ups

    def test_05_case4_anomaly_guardrails_and_rollback(self) -> None:
        """[验收项 T5 / 测试案例4] 异常场景：损坏记录行容错 + 锁定越权/越界/禁布区/短路/幻觉引脚拦截与事务回滚"""
        src_dir = self.examples_dir / "case4_anomaly_safety_guard"

        # 5A: shipped example is clean; corrupt-line tolerance is exercised on a temp copy
        clean = load_eprj3_project(src_dir, strict=True)
        self.assertEqual(len(clean.parse_warnings), 0)

        corrupt_dir = self.tmp_dir / "case4_corrupt"
        shutil.copytree(src_dir, corrupt_dir)
        corrupt_sch = corrupt_dir / "sch" / "Main" / "Sheet1.esch2"
        corrupt_sch.write_text(
            corrupt_sch.read_text(encoding="utf-8") + "\nthis is not a valid record {{{|\n",
            encoding="utf-8",
        )
        with self.assertRaises(Eprj3FormatError):
            load_eprj3_project(corrupt_dir, strict=True)

        proj = load_eprj3_project(corrupt_dir, strict=False)
        self.assertGreaterEqual(len(proj.parse_warnings), 1)

        # 5B: Direct hardware guardrail verification (LOCKED_VIOLATION, POWER_GND_SHORT, HALLUCINATED_PIN) & rollback
        _, applied_adv, blocked_adv, rb_adv = apply_actions_with_guardrails(
            proj,
            [
                EcoAction("MOVE_FOOTPRINT", "J_USB1", {"x_mm": -5.0, "y_mm": -5.0}),
                EcoAction("CONNECT_PIN_NET", "U1", {"pin": "2", "net": "GND"}),
                EcoAction("CONNECT_PIN_NET", "U1", {"pin": "PIN_999", "net": "+3V3"}),
            ],
            atomic_rollback=True,
        )
        self.assertTrue(rb_adv)
        self.assertEqual(applied_adv, [])
        err_codes = {e.code for e in blocked_adv}
        self.assertIn("LOCKED_VIOLATION", err_codes)
        self.assertIn("POWER_GND_SHORT", err_codes)
        self.assertIn("HALLUCINATED_PIN", err_codes)

        # 5C: Keepout & Out-of-bounds guardrail check on unlocked component R1
        _, _, blocked_kz, rb_kz = apply_actions_with_guardrails(
            proj,
            [
                EcoAction("MOVE_FOOTPRINT", "R1", {"x_mm": 38.0, "y_mm": 15.0}),  # Inside RF_ANT_KEEPOUT!
                EcoAction("MOVE_FOOTPRINT", "C1", {"x_mm": 99.0, "y_mm": 99.0}),  # Out of bounds!
            ],
            atomic_rollback=True,
        )
        self.assertTrue(rb_kz)
        self.assertEqual({b.code for b in blocked_kz}, {"KEEPOUT_INTRUSION", "OUT_OF_BOUNDS"})

    def test_06_mcp_server_and_multimodel_gateway(self) -> None:
        """[验收项 T6] MCP JSON-RPC 2.0 服务协议与 12+ 大模型厂商网关核验"""
        # Verify 12+ LLM vendors registered & <think>/markdown JSON self-healing parser
        self.assertGreaterEqual(len(PROVIDER_REGISTRY), 13)
        raw_llm = "<think>Analyzing circuit...</think>\n```json\n{\"summary\":\"ok\",\"actions\":[]}\n```"
        self.assertEqual(extract_json_object(raw_llm)["summary"], "ok")

        # Verify MCP initialize, tools/list, and tools/call
        init_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "jlc-eco-agent")

        list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        self.assertIn("jlc_apply_auto_eco", tool_names)
        self.assertIn("jlc_audit_project", tool_names)

        call_resp = handle_jsonrpc_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "jlc_audit_project",
                    "arguments": {"project_path": str(self.examples_dir / "case1_iot_power_12v_upgrade")},
                },
            }
        )
        self.assertFalse(call_resp["result"]["isError"])
        audit_payload = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertEqual(audit_payload["project_name"], "ESP32C3_IoT_Node")

    def test_07_cli_entrypoints(self) -> None:
        """[验收项 T7] CLI 命令行端到端运行测试 (doctor & audit & Qwen benchmark 记录核验)"""
        rc_doc = cli_main(["doctor", "--json"])
        self.assertEqual(rc_doc, 0)
        rc_aud = cli_main(["audit", str(self.examples_dir / "case2_stm32_smt_cost_dfm"), "--json"])
        self.assertEqual(rc_aud, 0)
        bench_file = REPO_ROOT / "docs" / "benchmark_results.json"
        if bench_file.is_file():
            bench_data = json.loads(bench_file.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(bench_data.get("results", [])), 1)
            self.assertTrue(bench_data["results"][0]["passed_all"])

    def test_08_official_format_validate_gate(self) -> None:
        """[验收项 T8] 官方 lceda-pro format validate 强制校验：4 个示例工程全部设计文件必须 0 错误"""
        bridge = LcedaCliBridge(timeout_sec=60)
        bin_path, _edition, _ver = bridge.detect_binary()
        if bin_path is None and os.environ.get("CI"):
            self.skipTest(
                "lceda-pro desktop CLI is not available on cloud CI runners; "
                "run locally with lceda-pro >= 4.1.70 to enforce official format validate."
            )
        self.assertIsNotNone(
            bin_path, "lceda-pro/easyeda-pro CLI not found — official format validate cannot run")

        design_files: List[Path] = []
        for case_dir in sorted(self.examples_dir.iterdir()):
            if not case_dir.is_dir():
                continue
            design_files.extend(
                p for p in sorted(case_dir.rglob("*"))
                if p.suffix in (".esch2", ".epcb2", ".ecfg")
            )
        self.assertGreaterEqual(len(design_files), 12)  # 4 cases × 3 design files

        failures = []
        for path in design_files:
            ok, summary = bridge.validate_format(path)
            if not ok:
                failures.append((path, summary))
        self.assertEqual(
            failures, [],
            f"official format validate reported errors:\n" +
            "\n".join(f"  {p}: {s}" for p, s in failures))

    def test_09_zero_sidecar_foreign_eprj3_and_parts_catalog(self) -> None:
        """[验收项 T9] 零侧车外部 .eprj3 工程自动语义推断与 60+ 嘉立创基础库归一化匹配"""
        from jlc_eco.jlc_parts_db import JLC_PARTS_CATALOG, recommend_basic_alternative

        self.assertGreaterEqual(len(JLC_PARTS_CATALOG), 60)
        self.assertEqual(recommend_basic_alternative("R", "4k7", "R0603").lcsc, "C25900")
        self.assertEqual(recommend_basic_alternative("C", "0.1uF", "C0603").lcsc, "C14663")

        # Copy case1 and delete jlc_eco_semantics.json to simulate a foreign native .eprj3 project
        foreign_dir = self.tmp_dir / "foreign_case1"
        shutil.copytree(self.examples_dir / "case1_iot_power_12v_upgrade", foreign_dir)
        sidecar = foreign_dir / "jlc_eco_semantics.json"
        if sidecar.exists():
            sidecar.unlink()

        proj = load_eprj3_project(foreign_dir, strict=True)
        self.assertGreaterEqual(len(proj.components), 6)
        self.assertGreaterEqual(len(proj.power_rails), 1)
        rep = run_full_audit(proj)
        self.assertGreaterEqual(rep.critical_count, 2)  # Still catches Type-C CC1/CC2 bugs with zero sidecar!

    def test_10_led_xtal_rules_and_web_studio_fix(self) -> None:
        """[验收项 T10] 新增 LED 限流电阻(ELEC-LED-011)、晶振负载电容(ELEC-XTAL-012)规则与 Web Studio 刷新修复"""
        from jlc_eco.models import Eprj3Project, PinSpec, PowerRail, SchematicComponent
        from jlc_eco.web_studio import STUDIO_HTML

        # Unprotected LED directly between +3V3 and GND + crystal missing load caps
        bad_proj = Eprj3Project(
            project_name="LED_XTAL_Test",
            power_rails=[PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=200.0)],
            components=[
                SchematicComponent(
                    id="c_led", designator="LED1", value="LED-Red", footprint="LED0603",
                    lcsc="C2286", category="LED",
                    pins=[PinSpec("1", "A", "+3V3", "PASSIVE"), PinSpec("2", "K", "GND", "PASSIVE")],
                ),
                SchematicComponent(
                    id="c_xtal", designator="Y1", value="8MHz", footprint="SMD-3225",
                    category="CRYSTAL",
                    pins=[PinSpec("1", "XIN", "OSC_IN", "PASSIVE"), PinSpec("2", "XOUT", "OSC_OUT", "PASSIVE")],
                ),
            ],
        )
        bad_rules = {f.rule_id for f in run_full_audit(bad_proj).findings}
        self.assertIn("ELEC-LED-011", bad_rules)
        self.assertIn("ELEC-XTAL-012", bad_rules)

        # Protected LED (series resistor) + matched crystal load caps -> rules clear
        good_proj = Eprj3Project(
            project_name="LED_XTAL_Good",
            power_rails=[PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=200.0)],
            components=[
                SchematicComponent(
                    id="c_r", designator="R1", value="1k", footprint="R0603",
                    lcsc="C21190", category="R",
                    pins=[PinSpec("1", "1", "+3V3", "PASSIVE"), PinSpec("2", "2", "LED_A", "PASSIVE")],
                ),
                SchematicComponent(
                    id="c_led", designator="LED1", value="LED-Red", footprint="LED0603",
                    lcsc="C2286", category="LED",
                    pins=[PinSpec("1", "A", "LED_A", "PASSIVE"), PinSpec("2", "K", "GND", "PASSIVE")],
                ),
                SchematicComponent(
                    id="c_xtal", designator="Y1", value="8MHz", footprint="SMD-3225",
                    category="CRYSTAL",
                    pins=[PinSpec("1", "XIN", "OSC_IN", "PASSIVE"), PinSpec("2", "XOUT", "OSC_OUT", "PASSIVE")],
                ),
                SchematicComponent(
                    id="c_cl1", designator="C1", value="22pF", footprint="C0603",
                    lcsc="C1653", category="C",
                    pins=[PinSpec("1", "1", "OSC_IN", "PASSIVE"), PinSpec("2", "2", "GND", "PASSIVE")],
                ),
                SchematicComponent(
                    id="c_cl2", designator="C2", value="22pF", footprint="C0603",
                    lcsc="C1653", category="C",
                    pins=[PinSpec("1", "1", "OSC_OUT", "PASSIVE"), PinSpec("2", "2", "GND", "PASSIVE")],
                ),
            ],
        )
        good_rules = {f.rule_id for f in run_full_audit(good_proj).findings}
        self.assertNotIn("ELEC-LED-011", good_rules)
        self.assertNotIn("ELEC-XTAL-012", good_rules)

        # Verify Web Studio keeps beforeMeta in sync on case switch and ECO execution
        self.assertIn("data.before_project.components.length", STUDIO_HTML)
        self.assertIn("async function onSelectCase()", STUDIO_HTML)


if __name__ == "__main__":
    unittest.main(verbosity=2)
