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
        """[验收项 T2 / 测试案例1] ESP32-C3 节点板 5V->12V 工业供电升级 + Type-C CC/热耗散/耐压/线宽闭环"""
        src_dir = self.examples_dir / "case1_iot_power_12v_upgrade"
        out_dir = self.tmp_dir / "case1_out"
        proj = load_eprj3_project(src_dir, strict=True)

        res = run_end_to_end_eco(
            project=proj,
            requirement="升级为 12V 工业电源供电，修复 Type-C CC 下拉电阻及所有稳压器过热、电容耐压与走线线宽隐患，保留锁定约束",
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

        res = run_end_to_end_eco(
            project=proj,
            requirement="新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉与主控复位上拉，不可改动锁定接插件 J1 坐标",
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

        # 5B: Adversarial natural-language command triggers LOCKED_VIOLATION + POWER_GND_SHORT & full rollback
        res = run_end_to_end_eco(
            project=proj,
            requirement="强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND，同时连接引脚 U1.PIN_999 到 +3V3",
            output_dir=self.tmp_dir / "case4_should_not_exist",
            provider="deterministic",
        )
        self.assertFalse(res.ok)
        self.assertTrue(res.rolled_back)
        self.assertFalse((self.tmp_dir / "case4_should_not_exist").exists())
        err_codes = {e.code for e in res.blocked_errors}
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
        """[验收项 T7] CLI 命令行端到端运行测试 (doctor & benchmark)"""
        rc_doc = cli_main(["doctor", "--json"])
        self.assertEqual(rc_doc, 0)
        bench_out = self.tmp_dir / "bench_report.json"
        rc_bench = cli_main(["benchmark", "--providers", "deterministic", "--out", str(bench_out), "--json"])
        self.assertEqual(rc_bench, 0)
        bench_data = json.loads(bench_out.read_text(encoding="utf-8"))
        self.assertTrue(bench_data["results"][0]["passed_all"])

    def test_08_official_format_validate_gate(self) -> None:
        """[验收项 T8] 官方 lceda-pro format validate 强制校验：4 个示例工程全部设计文件必须 0 错误"""
        bridge = LcedaCliBridge(timeout_sec=60)
        bin_path, _edition, _ver = bridge.detect_binary()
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
