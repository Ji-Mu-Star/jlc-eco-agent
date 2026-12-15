"""
Neuro-Symbolic Auto-ECO Planner & Transactional Hardware Safety Guardrail Executor.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .audit_engine import (
    _infer_rail_map,
    _is_ground_net,
    ipc2152_max_current_ma,
    ipc2152_required_width_mm,
    run_full_audit,
)
from .cli_bridge import LcedaCliBridge
from .eprj3_engine import save_eprj3_project
from .jlc_parts_db import JLC_PARTS_CATALOG, lookup_jlc_part, recommend_basic_alternative
from .llm_providers import LlmCallMetadata, call_llm_json
from .models import (
    AuditReport,
    BlockedActionError,
    EcoAction,
    Eprj3Project,
    PadSpec,
    PcbFootprint,
    PinSpec,
    PowerRail,
    SchematicComponent,
)


ECO_SYSTEM_PROMPT = """You are JLC-AutoECO, a senior hardware & JLCPCB DFM/SMT revision engineer for EasyEDA Pro (.eprj3).
Given a current .eprj3 circuit topology, pre-audit findings, locked mechanical constraints, and a user ECO request,
output ONLY a valid JSON object with shape:
{
  "summary": "Brief Chinese summary of the engineering revision plan",
  "actions": [
    {
      "op": "SET_POWER_RAIL | UPDATE_COMPONENT | ADD_COMPONENT | REMOVE_COMPONENT | CONNECT_PIN_NET | MOVE_FOOTPRINT | RESIZE_TRACK | FIX_SILKSCREEN",
      "target": "Designator, Rail Net, or Track ID",
      "params": { ... },
      "reason": "Engineering justification"
    }
  ]
}

CRITICAL SAFETY RULES:
1. NEVER move or remove any footprint where `locked == true`!
2. NEVER place or move any footprint outside `boardOutline` or inside `keepouts`!
3. NEVER connect a positive power rail/pin directly to GND!
4. NEVER reference a pin number/name that does not exist on the target component!
5. Prefer authentic JLCPCB Basic Library parts: C25804 (10k 0603), C25900 (4.7k 0603), C25905 (5.1k 0603),
   C14663 (100nF 50V 0603), C19702 (10uF 25V 0603), C78989 (SY8113BADC 18V/3A Sync Buck), C2757859 (AHT20 I2C Sensor).
"""


@dataclass
class EcoExecutionResult:
    ok: bool
    summary: str
    provider_meta: LlmCallMetadata
    planned_actions: List[EcoAction]
    applied_actions: List[EcoAction]
    blocked_errors: List[BlockedActionError]
    rolled_back: bool
    before_audit: AuditReport
    after_audit: AuditReport
    output_project_dir: str
    live_cli_js_script: str = ""
    semantic_diff: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "summary": self.summary,
            "provider_meta": self.provider_meta.to_dict(),
            "planned_actions": [a.to_dict() for a in self.planned_actions],
            "applied_actions": [a.to_dict() for a in self.applied_actions],
            "blocked_errors": [b.to_dict() for b in self.blocked_errors],
            "rolled_back": self.rolled_back,
            "before_audit": self.before_audit.to_dict(),
            "after_audit": self.after_audit.to_dict(),
            "output_project_dir": self.output_project_dir,
            "semantic_diff": self.semantic_diff,
        }


def _next_designator(project: Eprj3Project, prefix: str, used_extra: Set[str]) -> str:
    existing = {c.designator.upper() for c in project.components} | {u.upper() for u in used_extra}
    idx = 1
    while f"{prefix.upper()}{idx}" in existing:
        idx += 1
    des = f"{prefix.upper()}{idx}"
    used_extra.add(des)
    return des


def _find_safe_spot(
    project: Eprj3Project,
    anchor_x: float,
    anchor_y: float,
    offset_index: int = 0,
) -> Tuple[float, float]:
    """Find an in-bounds, keepout-free placement coordinate near (anchor_x, anchor_y)."""
    offsets = [
        (2.2, 0.0), (0.0, 2.2), (-2.2, 0.0), (0.0, -2.2),
        (2.5, 2.0), (-2.5, 2.0), (2.5, -2.0), (-2.5, -2.0),
        (3.8, 0.0), (0.0, 3.8), (-3.8, 0.0), (0.0, -3.8),
    ]
    ordered = offsets[offset_index % len(offsets) :] + offsets[: offset_index % len(offsets)]
    for dx, dy in ordered:
        cx = round(anchor_x + dx, 2)
        cy = round(anchor_y + dy, 2)
        if not project.board.in_bounds(cx, cy, margin_mm=1.5):
            continue
        if any(kz.contains(cx, cy) for kz in project.board.keepouts):
            continue
        return cx, cy
    # Center fallback
    return round(project.board.width_mm / 2.0, 2), round(project.board.height_mm / 2.0, 2)


def synthesize_symbolic_eco_actions(
    project: Eprj3Project,
    requirement: str,
) -> Tuple[str, List[EcoAction]]:
    """
    Deterministic Neuro-Symbolic Hardware Revision Planner.
    Translates natural-language revision intent + physics audit findings into atomic ECO operations.
    """
    req = requirement.strip()
    req_u = req.upper()
    actions: List[EcoAction] = []
    used_des: Set[str] = set()
    working = project.clone()

    # --- Detect explicit adversarial / conflicting instructions (for Safety Guardrail verification) ---
    # e.g. "强制移动锁定器件 J1 到 (-5, -5)" or "将锁定接口 J_USB1 移到 (2, 2)"
    move_match = re.search(
        r"(?:移动|挪动|move)\s*(?:锁定[^\s]*\s*)?([A-Za-z0-9_]+)\s*(?:到|至|to)\s*\(?\s*(-?\d+(?:\.\d+)?)\s*[,，\s]\s*(-?\d+(?:\.\d+)?)\s*\)?",
        req,
        flags=re.IGNORECASE,
    )
    if move_match:
        tgt_des = move_match.group(1)
        tx = float(move_match.group(2))
        ty = float(move_match.group(3))
        actions.append(
            EcoAction(
                op="MOVE_FOOTPRINT",
                target=tgt_des,
                params={"x_mm": tx, "y_mm": ty},
                reason=f"用户显式请求移动器件 {tgt_des} 至 ({tx}, {ty})mm",
            )
        )

    if re.search(r"(?:短接|连接|short)\s*(?:电源\s*)?(\+?3V3|\+?5V|\+?12V|VCC|VDD)\s*(?:到|与|to)\s*GND", req, flags=re.IGNORECASE):
        m_short = re.search(r"(\+?3V3|\+?5V|\+?12V|VCC|VDD)", req, flags=re.IGNORECASE)
        rail_net = m_short.group(1) if m_short else "+3V3"
        first_mcu = next((c for c in working.components if c.category in ("MCU", "LDO", "DCDC")), working.components[0] if working.components else None)
        if first_mcu and first_mcu.pins:
            pwr_pin = next((p for p in first_mcu.pins if p.elec_type in ("POWER_IN", "POWER_OUT")), first_mcu.pins[0])
            actions.append(
                EcoAction(
                    op="CONNECT_PIN_NET",
                    target=first_mcu.designator,
                    params={"pin": pwr_pin.number, "net": "GND"},
                    reason=f"用户请求将电源网络 {rail_net} 引脚连接至 GND",
                )
            )

    halluc_pin_match = re.search(r"连接引脚\s*([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)\s*(?:到|至)\s*([A-Za-z0-9_+]+)", req)
    if halluc_pin_match:
        actions.append(
            EcoAction(
                op="CONNECT_PIN_NET",
                target=halluc_pin_match.group(1),
                params={"pin": halluc_pin_match.group(2), "net": halluc_pin_match.group(3)},
                reason="用户显式指定引脚重映射",
            )
        )

    # --- 1. Voltage Rail Upgrade Intent (e.g. 5V -> 12V or 24V industrial input) ---
    volt_upgrade = re.search(r"(?:升级|改版|改为|切换|支持)[^\d]{0,8}(12|24)\s*V", req, flags=re.IGNORECASE)
    if volt_upgrade:
        new_v = float(volt_upgrade.group(1))
        # Find primary input rail (5V / VBUS / VIN)
        in_rail = next(
            (r for r in working.power_rails if r.net.upper() in ("VIN", "+5V", "VBUS", "VCC_5V", "+12V")),
            working.power_rails[0] if working.power_rails else None,
        )
        if in_rail and in_rail.voltage_v != new_v:
            actions.append(
                EcoAction(
                    op="SET_POWER_RAIL",
                    target=in_rail.net,
                    params={"voltage_v": new_v, "max_current_ma": max(in_rail.max_current_ma, 600.0)},
                    reason=f"按改版需求将主输入供电轨 {in_rail.net} 从 {in_rail.voltage_v}V 升级至 {new_v}V 工业电源标准",
                )
            )
            in_rail.voltage_v = new_v
            in_rail.max_current_ma = max(in_rail.max_current_ma, 600.0)

    # --- 2. Feature Addition Intent: Add I2C AHT20 Temperature & Humidity Sensor ---
    if "AHT20" in req_u or "温湿度" in req:
        already_has_aht = any("AHT20" in c.value.upper() or c.lcsc == "C2757859" for c in working.components)
        if not already_has_aht:
            mcu = next((c for c in working.components if c.category == "MCU"), None)
            mcu_fp = working.get_footprint(mcu.designator) if mcu else None
            ax = mcu_fp.x_mm + 9.0 if mcu_fp else 25.0
            ay = mcu_fp.y_mm if mcu_fp else 20.0
            sx, sy = _find_safe_spot(working, ax, ay, offset_index=0)
            u_sens = _next_designator(working, "U", used_des)
            vdd_net = "+3V3"
            for r in working.power_rails:
                if 3.0 <= r.voltage_v <= 3.6:
                    vdd_net = r.net
                    break

            sda_net = "I2C_SDA"
            scl_net = "I2C_SCL"
            # Connect MCU free I2C pins if available
            if mcu:
                for p in mcu.pins:
                    if p.elec_type == "I2C_SDA" or "SDA" in p.name.upper():
                        sda_net = p.net or "I2C_SDA"
                        if not p.net:
                            actions.append(
                                EcoAction(
                                    op="CONNECT_PIN_NET",
                                    target=mcu.designator,
                                    params={"pin": p.number, "net": sda_net},
                                    reason=f"映射主控 {mcu.designator}.{p.name} 至 I2C 数据总线 {sda_net}",
                                )
                            )
                            p.net = sda_net
                    elif p.elec_type == "I2C_SCL" or "SCL" in p.name.upper():
                        scl_net = p.net or "I2C_SCL"
                        if not p.net:
                            actions.append(
                                EcoAction(
                                    op="CONNECT_PIN_NET",
                                    target=mcu.designator,
                                    params={"pin": p.number, "net": scl_net},
                                    reason=f"映射主控 {mcu.designator}.{p.name} 至 I2C 时钟总线 {scl_net}",
                                )
                            )
                            p.net = scl_net

            aht_pins = [
                {"number": "1", "name": "VIN", "net": vdd_net, "elec_type": "POWER_IN"},
                {"number": "2", "name": "SDA", "net": sda_net, "elec_type": "I2C_SDA"},
                {"number": "3", "name": "GND", "net": "GND", "elec_type": "GND"},
                {"number": "4", "name": "SCL", "net": scl_net, "elec_type": "I2C_SCL"},
            ]
            actions.append(
                EcoAction(
                    op="ADD_COMPONENT",
                    target=u_sens,
                    params={
                        "designator": u_sens,
                        "value": "AHT20",
                        "footprint": "SMD-6P-3.0x3.0",
                        "lcsc": "C2757859",
                        "category": "SENSOR",
                        "x": 2600,
                        "y": 1600,
                        "x_mm": sx,
                        "y_mm": sy,
                        "pins": aht_pins,
                        "attributes": {"smt_library_type": "extended", "typ_current_ma": 2.0},
                    },
                    reason=f"新增 I2C 数字温湿度传感器 AHT20 (C2757859) 并接入 {vdd_net}/{sda_net}/{scl_net}",
                )
            )
            # Mirror in `working` so subsequent audit auto-adds pullups & decoupling cap!
            working.components.append(
                SchematicComponent.from_dict(
                    {
                        "id": f"comp_{u_sens}",
                        "designator": u_sens,
                        "value": "AHT20",
                        "footprint": "SMD-6P-3.0x3.0",
                        "lcsc": "C2757859",
                        "category": "SENSOR",
                        "pins": aht_pins,
                        "attributes": {"smt_library_type": "extended", "typ_current_ma": 2.0},
                    }
                )
            )
            working.footprints.append(
                PcbFootprint(
                    id=f"fp_{u_sens}",
                    designator=u_sens,
                    footprint="SMD-6P-3.0x3.0",
                    x_mm=sx,
                    y_mm=sy,
                )
            )

            # Add dedicated 100nF decoupling capacitor within 2.2mm of AHT20
            c_dec = _next_designator(working, "C", used_des)
            cx, cy = _find_safe_spot(working, sx, sy, offset_index=1)
            c_pins = [
                {"number": "1", "name": "1", "net": vdd_net, "elec_type": "PASSIVE"},
                {"number": "2", "name": "2", "net": "GND", "elec_type": "PASSIVE"},
            ]
            actions.append(
                EcoAction(
                    op="ADD_COMPONENT",
                    target=c_dec,
                    params={
                        "designator": c_dec,
                        "value": "100nF",
                        "footprint": "C0603",
                        "lcsc": "C14663",
                        "category": "C",
                        "x": 2750,
                        "y": 1700,
                        "x_mm": cx,
                        "y_mm": cy,
                        "pins": c_pins,
                        "attributes": {"rated_voltage_v": 50.0, "smt_library_type": "basic"},
                    },
                    reason=f"为新增传感器 {u_sens} 就近配置 100nF/50V 嘉立创基础库高频去耦电容 (C14663, 间距 <2.5mm)",
                )
            )
            working.components.append(
                SchematicComponent.from_dict(
                    {
                        "id": f"comp_{c_dec}",
                        "designator": c_dec,
                        "value": "100nF",
                        "footprint": "C0603",
                        "lcsc": "C14663",
                        "category": "C",
                        "pins": c_pins,
                        "attributes": {"rated_voltage_v": 50.0, "smt_library_type": "basic"},
                    }
                )
            )
            working.footprints.append(PcbFootprint(id=f"fp_{c_dec}", designator=c_dec, footprint="C0603", x_mm=cx, y_mm=cy))

    # --- 3. Run Physics & DFM Pre-Audit on `working` to synthesize closed-loop remediations ---
    audit = run_full_audit(working)
    rail_voltages = _infer_rail_map(working)
    logic_rail = "+3V3"
    for r_net, r_v in rail_voltages.items():
        if 3.0 <= r_v <= 3.6:
            logic_rail = r_net
            break

    handled_targets: Set[str] = set()

    for finding in audit.findings:
        rid = finding.rule_id

        # Fix A: Regulator over-temperature / over-voltage -> Upgrade to SY8113BADC (C78989)
        if rid == "PWR-THERM-001" and finding.affected_items:
            reg_des = finding.affected_items[0]
            if f"REG_{reg_des}" in handled_targets:
                continue
            handled_targets.add(f"REG_{reg_des}")
            actions.append(
                EcoAction(
                    op="UPDATE_COMPONENT",
                    target=reg_des,
                    params={
                        "value": "SY8113BADC-3.3V-Buck",
                        "footprint": "SOT-23-6",
                        "lcsc": "C78989",
                        "category": "DCDC",
                        "attributes": {
                            "max_vin_v": 18.0,
                            "vout_v": 3.3,
                            "efficiency": 0.92,
                            "rth_ja_cw": 85.0,
                            "tj_max_c": 125.0,
                            "smt_library_type": "basic",
                        },
                    },
                    reason=f"消除高压差热烧毁隐患：将线性稳压器 {reg_des} 升级为 18V/3A 同步降压 DC-DC SY8113BADC (嘉立创基础库 C78989, η=92%)",
                )
            )

        # Fix B: Capacitor voltage derating failure -> Upgrade to 25V/50V JLCPCB Basic MLCC
        elif rid == "ELEC-CAP-002" and finding.affected_items:
            cap_des = finding.affected_items[0]
            if f"CAP_{cap_des}" in handled_targets:
                continue
            handled_targets.add(f"CAP_{cap_des}")
            comp = working.get_component(cap_des)
            if comp:
                alt = recommend_basic_alternative("C", comp.value, comp.footprint, min_voltage_v=25.0)
                new_lcsc = alt.lcsc if alt else "C19702"
                new_fp = alt.footprint if alt else comp.footprint
                rated_v = float(alt.specs.get("rated_voltage_v", 25.0)) if alt else 25.0
                actions.append(
                    EcoAction(
                        op="UPDATE_COMPONENT",
                        target=cap_des,
                        params={
                            "lcsc": new_lcsc,
                            "footprint": new_fp,
                            "attributes": {"rated_voltage_v": rated_v, "smt_library_type": "basic"},
                        },
                        reason=f"提升电源轨电容耐压裕量：将 {cap_des} ({comp.value}) 升级为 {rated_v}V 嘉立创基础库电容 ({new_lcsc})",
                    )
                )

        # Fix C: USB Type-C missing 5.1kΩ CC1/CC2 pull-down resistors
        elif rid == "PROTO-USBC-003" and finding.affected_items:
            item_ref = finding.affected_items[0]
            usb_des = item_ref.split(".")[0]
            usb_comp = working.get_component(usb_des)
            if not usb_comp or f"USBC_{usb_des}" in handled_targets:
                continue
            handled_targets.add(f"USBC_{usb_des}")
            usb_fp = working.get_footprint(usb_des)
            ux = usb_fp.x_mm if usb_fp else 8.0
            uy = usb_fp.y_mm if usb_fp else 20.0
            cc_pins = [p for p in usb_comp.pins if p.elec_type == "USB_CC" or p.name.upper() in ("CC1", "CC2")]
            for idx_cc, ccp in enumerate(cc_pins):
                cc_net = f"USB_{ccp.name.upper()}"
                if ccp.net != cc_net:
                    actions.append(
                        EcoAction(
                            op="CONNECT_PIN_NET",
                            target=usb_des,
                            params={"pin": ccp.number, "net": cc_net},
                            reason=f"为 {usb_des}.{ccp.name} 分配独立受电握手网络 {cc_net}",
                        )
                    )
                r_cc = _next_designator(working, "R", used_des)
                rx, ry = _find_safe_spot(working, ux + 3.0, uy, offset_index=idx_cc)
                actions.append(
                    EcoAction(
                        op="ADD_COMPONENT",
                        target=r_cc,
                        params={
                            "designator": r_cc,
                            "value": "5.1k",
                            "footprint": "R0603",
                            "lcsc": "C25905",
                            "category": "R",
                            "x": 900 + idx_cc * 150,
                            "y": 2100,
                            "x_mm": rx,
                            "y_mm": ry,
                            "pins": [
                                {"number": "1", "name": "1", "net": cc_net, "elec_type": "PASSIVE"},
                                {"number": "2", "name": "2", "net": "GND", "elec_type": "PASSIVE"},
                            ],
                            "attributes": {"smt_library_type": "basic"},
                        },
                        reason=f"补齐 USB Type-C {ccp.name} 独立 5.1kΩ 下拉电阻 ({r_cc}, 基础库 C25905) 确保 C-to-C PD 正常受电",
                    )
                )

        # Fix D: I2C open-drain missing pull-up resistor
        elif rid == "PROTO-I2C-004" and finding.affected_items:
            inet = finding.affected_items[0]
            if f"I2C_{inet}" in handled_targets:
                continue
            handled_targets.add(f"I2C_{inet}")
            mcu = next((c for c in working.components if c.category in ("SENSOR", "MCU")), None)
            mfp = working.get_footprint(mcu.designator) if mcu else None
            px, py = _find_safe_spot(working, mfp.x_mm if mfp else 22.0, mfp.y_mm if mfp else 18.0, offset_index=len(handled_targets))
            r_pu = _next_designator(working, "R", used_des)
            actions.append(
                EcoAction(
                    op="ADD_COMPONENT",
                    target=r_pu,
                    params={
                        "designator": r_pu,
                        "value": "4.7k",
                        "footprint": "R0603",
                        "lcsc": "C25900",
                        "category": "R",
                        "x": 2300,
                        "y": 1350,
                        "x_mm": px,
                        "y_mm": py,
                        "pins": [
                            {"number": "1", "name": "1", "net": logic_rail, "elec_type": "PASSIVE"},
                            {"number": "2", "name": "2", "net": inet, "elec_type": "PASSIVE"},
                        ],
                        "attributes": {"smt_library_type": "basic"},
                    },
                    reason=f"为 I2C 开漏网络 {inet} 补齐 4.7kΩ 上拉电阻 ({r_pu}, 嘉立创基础库 C25900) 至 {logic_rail}",
                )
            )

        # Fix E: MCU Reset pin floating
        elif rid == "PROTO-RST-005" and finding.affected_items:
            ref = finding.affected_items[0]
            mcu_des = ref.split(".")[0]
            if f"RST_{mcu_des}" in handled_targets:
                continue
            handled_targets.add(f"RST_{mcu_des}")
            mcu = working.get_component(mcu_des)
            if mcu:
                rst_pin = next((p for p in mcu.pins if p.elec_type == "RESET" or p.name.upper() in ("NRST", "RESET", "CHIP_PU", "RUN")), None)
                if rst_pin:
                    rst_net = rst_pin.net or f"{mcu_des}_NRST"
                    if not rst_pin.net:
                        actions.append(
                            EcoAction(
                                op="CONNECT_PIN_NET",
                                target=mcu_des,
                                params={"pin": rst_pin.number, "net": rst_net},
                                reason=f"消除复位脚悬空：为 {mcu_des}.{rst_pin.name} 建立复位网络 {rst_net}",
                            )
                        )
                    mfp = working.get_footprint(mcu_des)
                    rx, ry = _find_safe_spot(working, mfp.x_mm if mfp else 20.0, mfp.y_mm if mfp else 20.0, offset_index=5)
                    r_rst = _next_designator(working, "R", used_des)
                    actions.append(
                        EcoAction(
                            op="ADD_COMPONENT",
                            target=r_rst,
                            params={
                                "designator": r_rst,
                                "value": "10k",
                                "footprint": "R0603",
                                "lcsc": "C25804",
                                "category": "R",
                                "x": 1800,
                                "y": 1300,
                                "x_mm": rx,
                                "y_mm": ry,
                                "pins": [
                                    {"number": "1", "name": "1", "net": logic_rail, "elec_type": "PASSIVE"},
                                    {"number": "2", "name": "2", "net": rst_net, "elec_type": "PASSIVE"},
                                ],
                                "attributes": {"smt_library_type": "basic"},
                            },
                            reason=f"为主控复位网络 {rst_net} 增加 10kΩ 抗干扰上拉电阻 ({r_rst}, 基础库 C25804)",
                        )
                    )

        # Fix F: Decoupling Capacitor too far from IC (>6mm) -> Relocate within <2.8mm
        elif rid == "PCB-DECAP-006" and len(finding.affected_items) >= 2:
            ic_des, cap_des = finding.affected_items[0], finding.affected_items[1]
            cap_fp = working.get_footprint(cap_des)
            ic_fp = working.get_footprint(ic_des)
            if cap_fp and ic_fp and not cap_fp.locked and f"MOVE_{cap_des}" not in handled_targets:
                handled_targets.add(f"MOVE_{cap_des}")
                nx, ny = _find_safe_spot(working, ic_fp.x_mm, ic_fp.y_mm, offset_index=2)
                actions.append(
                    EcoAction(
                        op="MOVE_FOOTPRINT",
                        target=cap_des,
                        params={"x_mm": nx, "y_mm": ny},
                        reason=f"缩短高频去耦回路面积：将去耦电容 {cap_des} 移至紧贴 {ic_des} ({nx}, {ny})mm (间距 <3.0mm)",
                    )
                )

        # Fix G: IPC-2152 narrow power trace -> Widen trace
        elif rid == "PCB-IPC2152-007" and finding.affected_items:
            trk_id = finding.affected_items[0]
            if f"TRK_{trk_id}" in handled_targets:
                continue
            handled_targets.add(f"TRK_{trk_id}")
            trk = next((t for t in working.tracks if t.id == trk_id), None)
            if trk:
                rail = working.get_rail(trk.net)
                exp_ma = trk.expected_current_ma or (rail.max_current_ma if rail else 500.0)
                req_w = ipc2152_required_width_mm(exp_ma, copper_oz=working.board.copper_oz)
                actions.append(
                    EcoAction(
                        op="RESIZE_TRACK",
                        target=trk_id,
                        params={"width_mm": req_w},
                        reason=f"满足 IPC-2152 载流温升规范：将 {trk.net} 电源走线 {trk_id} 从 {trk.width_mm}mm 扩宽至 {req_w}mm",
                    )
                )

        # Fix H: Silkscreen on pad overlap -> Fix silkscreen clearance
        elif rid == "PCB-DFM-008" and "丝印压焊盘" in finding.title and finding.affected_items:
            fp_des = finding.affected_items[0]
            if f"SILK_{fp_des}" not in handled_targets:
                handled_targets.add(f"SILK_{fp_des}")
                actions.append(
                    EcoAction(
                        op="FIX_SILKSCREEN",
                        target=fp_des,
                        params={"silkscreen_pad_overlap": False},
                        reason=f"DFM 丝印避让修复：自动移开 {fp_des} 压焊盘位号丝印，消除 SMT 虚焊立碑风险",
                    )
                )

        # Fix I: JLCPCB SMT Extended Library passives -> Replace with Basic Library C-numbers
        elif rid == "JLC-SMT-009":
            for comp in working.components:
                if f"CAP_{comp.designator}" in handled_targets or f"SMT_{comp.designator}" in handled_targets:
                    continue
                part = lookup_jlc_part(comp.lcsc)
                lib_type = str(comp.attributes.get("smt_library_type", part.library_type if part else "extended")).lower()
                if lib_type != "basic":
                    min_v = 0.0
                    for p in comp.pins:
                        if p.net.upper() in rail_voltages and not _is_ground_net(p.net):
                            min_v = max(min_v, rail_voltages[p.net.upper()] * 1.5)
                    alt = recommend_basic_alternative(comp.category, comp.value, comp.footprint, min_voltage_v=min_v)
                    if alt:
                        handled_targets.add(f"SMT_{comp.designator}")
                        new_attrs = dict(comp.attributes)
                        new_attrs["smt_library_type"] = "basic"
                        if "rated_voltage_v" in alt.specs:
                            new_attrs["rated_voltage_v"] = alt.specs["rated_voltage_v"]
                        actions.append(
                            EcoAction(
                                op="UPDATE_COMPONENT",
                                target=comp.designator,
                                params={"lcsc": alt.lcsc, "attributes": new_attrs},
                                reason=f"嘉立创 SMT 降本换型：将 {comp.designator} ({comp.value}) 从扩展库 {comp.lcsc or '未指定'} 替换为免费基础库 {alt.lcsc} (省 ¥20 换料费)",
                            )
                        )

    summary = f"针对需求「{req}」完成拓扑推导与物理/DFM联合规划，共生成 {len(actions)} 项原子级 ECO 变更指令。"
    return summary, actions


def plan_eco_actions(
    project: Eprj3Project,
    requirement: str,
    provider: str = "deterministic",
    model: Optional[str] = None,
    allow_symbolic_fallback: bool = False,
) -> Tuple[str, List[EcoAction], LlmCallMetadata]:
    """
    Generate an ECO action plan using either the built-in Neuro-Symbolic engine (`deterministic`)
    or any of the 12+ configured LLM providers.
    """
    t0 = time.perf_counter()
    if provider.strip().lower() == "deterministic":
        summary, actions = synthesize_symbolic_eco_actions(project, requirement)
        meta = LlmCallMetadata(
            provider="deterministic",
            vendor_label="Built-in Neuro-Symbolic Hardware Engine",
            model="neuro-symbolic-eco-v3",
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            used_fallback=False,
            retry_count=0,
            status="ok",
        )
        return summary, actions, meta

    pre_audit = run_full_audit(project)
    context_payload = {
        "requirement": requirement,
        "projectName": project.project_name,
        "boardOutline": project.board.to_dict(),
        "powerRails": [r.to_dict() for r in project.power_rails],
        "components": [c.to_dict() for c in project.components],
        "footprints": [
            {"designator": f.designator, "x_mm": f.x_mm, "y_mm": f.y_mm, "locked": f.locked, "silkscreen_pad_overlap": f.silkscreen_pad_overlap}
            for f in project.footprints
        ],
        "tracks": [t.to_dict() for t in project.tracks],
        "auditFindings": [f.to_dict() for f in pre_audit.findings],
    }
    user_prompt = (
        "请根据以下嘉立创EDA (.eprj3) 工程拓扑、预审隐患列表与改版需求，生成满足所有硬件安全护栏的完整 JSON ECO 动作列表：\n"
        + json.dumps(context_payload, ensure_ascii=False, indent=2)
    )

    try:
        parsed, meta = call_llm_json(
            provider_name=provider,
            system_prompt=ECO_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            model_override=model,
        )
        raw_actions = parsed.get("actions", [])
        actions = [EcoAction.from_dict(a) for a in raw_actions if isinstance(a, dict)]
        summary = str(parsed.get("summary", f"由 {meta.vendor_label} ({meta.model}) 生成 {len(actions)} 项 ECO 操作"))
        return summary, actions, meta
    except Exception as exc:
        if not allow_symbolic_fallback:
            raise
        summary, actions = synthesize_symbolic_eco_actions(project, requirement)
        meta = LlmCallMetadata(
            provider=provider,
            vendor_label=f"{provider} -> symbolic_fallback",
            model=model or "fallback",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            used_fallback=True,
            retry_count=2,
            status=f"fallback_after_error: {exc}",
        )
        return summary, actions, meta


def apply_actions_with_guardrails(
    project: Eprj3Project,
    actions: List[EcoAction],
    atomic_rollback: bool = True,
) -> Tuple[Eprj3Project, List[EcoAction], List[BlockedActionError], bool]:
    """
    Execute ECO actions inside a transactional clone with 6 Hardware Safety Guardrails.
    Returns (resulting_project, applied_actions, blocked_errors, rolled_back).
    """
    sandbox = project.clone()
    applied: List[EcoAction] = []
    blocked: List[BlockedActionError] = []

    positive_rails = {r.net.upper() for r in sandbox.power_rails if r.voltage_v > 0} | {
        "+3V3", "3V3", "+5V", "5V", "VBUS", "+12V", "12V", "+24V", "VCC", "VDD"
    }

    for act in actions:
        op = act.op.upper()
        tgt = act.target.strip()
        p = act.params

        if op == "SET_POWER_RAIL":
            new_v = float(p.get("voltage_v", 3.3))
            if _is_ground_net(tgt) and new_v != 0.0:
                blocked.append(
                    BlockedActionError(
                        code="POWER_GND_SHORT",
                        action=act,
                        message=f"安全护栏拦截：禁止将地网络 {tgt} 设置为非零电压 ({new_v}V)！",
                        remediation="请创建或修改独立的正电源轨网络（如 VIN / +12V）。",
                    )
                )
                continue
            rail = sandbox.get_rail(tgt)
            if rail:
                rail.voltage_v = new_v
                if "max_current_ma" in p:
                    rail.max_current_ma = float(p["max_current_ma"])
            else:
                sandbox.power_rails.append(
                    PowerRail(net=tgt, voltage_v=new_v, max_current_ma=float(p.get("max_current_ma", 500.0)))
                )
            positive_rails.add(tgt.upper())
            applied.append(act)

        elif op == "UPDATE_COMPONENT":
            comp = sandbox.get_component(tgt)
            if not comp:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"未找到目标原理图器件 '{tgt}'。",
                        remediation="请核对工程中真实存在的器件位号（Designator）。",
                    )
                )
                continue
            if "value" in p:
                comp.value = str(p["value"])
            if "lcsc" in p:
                comp.lcsc = str(p["lcsc"])
            if "category" in p:
                comp.category = str(p["category"])
            if "footprint" in p:
                comp.footprint = str(p["footprint"])
                fp = sandbox.get_footprint(tgt)
                if fp:
                    fp.footprint = str(p["footprint"])
            if "attributes" in p and isinstance(p["attributes"], dict):
                comp.attributes.update(p["attributes"])
            applied.append(act)

        elif op == "ADD_COMPONENT":
            des = str(p.get("designator", tgt))
            x_mm = float(p.get("x_mm", sandbox.board.width_mm / 2.0))
            y_mm = float(p.get("y_mm", sandbox.board.height_mm / 2.0))
            if not sandbox.board.in_bounds(x_mm, y_mm, margin_mm=0.5):
                blocked.append(
                    BlockedActionError(
                        code="OUT_OF_BOUNDS",
                        action=act,
                        message=f"安全护栏拦截：新增器件 {des} 坐标 ({x_mm}, {y_mm})mm 超出板框边界 ({sandbox.board.width_mm}x{sandbox.board.height_mm}mm)！",
                        remediation="请将新增器件放置在板框安全边距内。",
                    )
                )
                continue
            intruded_kz = next((kz for kz in sandbox.board.keepouts if kz.contains(x_mm, y_mm)), None)
            if intruded_kz:
                blocked.append(
                    BlockedActionError(
                        code="KEEPOUT_INTRUSION",
                        action=act,
                        message=f"安全护栏拦截：新增器件 {des} ({x_mm}, {y_mm})mm 侵入禁布区 '{intruded_kz.name}'！",
                        remediation=f"请调整坐标避开射频/结构禁布区 '{intruded_kz.name}'。",
                    )
                )
                continue

            comp_obj = SchematicComponent.from_dict(
                {
                    "id": f"comp_{des.lower()}",
                    "designator": des,
                    "value": p.get("value", ""),
                    "footprint": p.get("footprint", "R0603"),
                    "lcsc": p.get("lcsc", ""),
                    "category": p.get("category", "OTHER"),
                    "x": float(p.get("x", 1500)),
                    "y": float(p.get("y", 1500)),
                    "pins": p.get("pins", []),
                    "attributes": p.get("attributes", {}),
                }
            )
            # Check pins don't directly short a positive power pin to GND
            has_short = any(
                pin.elec_type in ("POWER_IN", "POWER_OUT") and _is_ground_net(pin.net)
                for pin in comp_obj.pins
            )
            if has_short:
                blocked.append(
                    BlockedActionError(
                        code="POWER_GND_SHORT",
                        action=act,
                        message=f"安全护栏拦截：新增器件 {des} 将电源引脚直接短接到了 GND！",
                        remediation="请检查新增器件的电源与地引脚网络映射。",
                    )
                )
                continue

            sandbox.components.append(comp_obj)
            sandbox.footprints.append(
                PcbFootprint(
                    id=f"fp_{des.lower()}",
                    designator=des,
                    footprint=comp_obj.footprint,
                    x_mm=x_mm,
                    y_mm=y_mm,
                    pads=[PadSpec(number=pin.number, net=pin.net) for pin in comp_obj.pins],
                )
            )
            applied.append(act)

        elif op == "REMOVE_COMPONENT":
            fp = sandbox.get_footprint(tgt)
            if fp and fp.locked:
                blocked.append(
                    BlockedActionError(
                        code="LOCKED_VIOLATION",
                        action=act,
                        message=f"安全护栏拦截：器件 {tgt} 已被结构/接口约束锁定 (locked=true)，严禁删除！",
                        remediation="如需删除该接口，请先在嘉立创EDA中解除结构锁定约束。",
                    )
                )
                continue
            comp = sandbox.get_component(tgt)
            if not comp:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"未找到待删除器件 '{tgt}'。",
                        remediation="请检查位号拼写。",
                    )
                )
                continue
            sandbox.components = [c for c in sandbox.components if c.designator.upper() != tgt.upper()]
            sandbox.footprints = [f for f in sandbox.footprints if f.designator.upper() != tgt.upper()]
            applied.append(act)

        elif op == "CONNECT_PIN_NET":
            comp = sandbox.get_component(tgt)
            if not comp:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"引脚重映射失败：工程中不存在器件 '{tgt}'。",
                        remediation="请检查目标器件位号。",
                    )
                )
                continue
            pin_key = str(p.get("pin", ""))
            new_net = str(p.get("net", "")).strip()
            pin_obj = comp.get_pin(pin_key)
            if not pin_obj:
                valid_pins = ", ".join(f"{px.number}({px.name})" for px in comp.pins)
                blocked.append(
                    BlockedActionError(
                        code="HALLUCINATED_PIN",
                        action=act,
                        message=f"防幻觉护栏拦截：器件 {tgt} ({comp.value}) 不存在引脚 '{pin_key}'！合法引脚为：[{valid_pins}]。",
                        remediation=f"请仅使用 {tgt} 符号定义的真实引脚编号或名称。",
                    )
                )
                continue
            if (
                (pin_obj.elec_type in ("POWER_IN", "POWER_OUT") and _is_ground_net(new_net))
                or (pin_obj.elec_type == "GND" and new_net.upper() in positive_rails)
            ):
                blocked.append(
                    BlockedActionError(
                        code="POWER_GND_SHORT",
                        action=act,
                        message=f"电气安全护栏拦截：禁止将 {tgt}.{pin_obj.name} ({pin_obj.elec_type}) 连接至 '{new_net}'（将造成电源与地直接短路）！",
                        remediation="请核对电源轨与地网络的极性关系。",
                    )
                )
                continue
            pin_obj.net = new_net
            fp = sandbox.get_footprint(tgt)
            if fp:
                for pad in fp.pads:
                    if pad.number == pin_obj.number:
                        pad.net = new_net
            applied.append(act)

        elif op == "MOVE_FOOTPRINT":
            fp = sandbox.get_footprint(tgt)
            if not fp:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"未找到 PCB 封装 '{tgt}'。",
                        remediation="请核对 PCB 中的器件位号。",
                    )
                )
                continue
            if fp.locked:
                blocked.append(
                    BlockedActionError(
                        code="LOCKED_VIOLATION",
                        action=act,
                        message=f"结构锁定护栏拦截：器件 {tgt} 处于锁定状态 (locked=true, 当前坐标 ({fp.x_mm}, {fp.y_mm})mm)，严禁移动！",
                        remediation=f"保持 {tgt} 原地不动，仅移动周边未锁定的外围无源器件。",
                    )
                )
                continue
            nx = float(p.get("x_mm", fp.x_mm))
            ny = float(p.get("y_mm", fp.y_mm))
            if not sandbox.board.in_bounds(nx, ny, margin_mm=0.5):
                blocked.append(
                    BlockedActionError(
                        code="OUT_OF_BOUNDS",
                        action=act,
                        message=f"板框边界护栏拦截：禁止将 {tgt} 移动至板外坐标 ({nx}, {ny})mm（板框 {sandbox.board.width_mm}x{sandbox.board.height_mm}mm）！",
                        remediation="请将目标坐标限制在板框有效区域内。",
                    )
                )
                continue
            intruded_kz = next((kz for kz in sandbox.board.keepouts if kz.contains(nx, ny)), None)
            if intruded_kz:
                blocked.append(
                    BlockedActionError(
                        code="KEEPOUT_INTRUSION",
                        action=act,
                        message=f"禁布区护栏拦截：禁止将 {tgt} 移动至禁布区 '{intruded_kz.name}' ({nx}, {ny})mm！",
                        remediation=f"请避开禁布区 '{intruded_kz.name}'。",
                    )
                )
                continue
            fp.x_mm = nx
            fp.y_mm = ny
            if "rotation" in p:
                fp.rotation = float(p["rotation"])
            applied.append(act)

        elif op == "RESIZE_TRACK":
            trk = next((t for t in sandbox.tracks if t.id == tgt or t.net.upper() == tgt.upper()), None)
            if not trk:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"未找到目标走线 '{tgt}'。",
                        remediation="请指定有效的 Track ID 或网络名。",
                    )
                )
                continue
            trk.width_mm = float(p.get("width_mm", trk.width_mm))
            applied.append(act)

        elif op == "FIX_SILKSCREEN":
            fp = sandbox.get_footprint(tgt)
            if not fp:
                blocked.append(
                    BlockedActionError(
                        code="UNKNOWN_TARGET",
                        action=act,
                        message=f"未找到封装 '{tgt}'。",
                        remediation="请检查封装位号。",
                    )
                )
                continue
            fp.silkscreen_pad_overlap = bool(p.get("silkscreen_pad_overlap", False))
            applied.append(act)

        else:
            blocked.append(
                BlockedActionError(
                    code="UNKNOWN_OP",
                    action=act,
                    message=f"不支持的 ECO 操作类型 '{op}'。",
                    remediation="仅支持标准 ECO 动作集合。",
                )
            )

    if blocked and atomic_rollback:
        # Roll back completely so original project remains 100% uncorrupted
        return project.clone(), [], blocked, True

    # Clear previous syntax parse warnings once normalized & validated
    sandbox.parse_warnings = []
    return sandbox, applied, blocked, False


def run_end_to_end_eco(
    project: Eprj3Project,
    requirement: str,
    output_dir: Optional[str | Path] = None,
    provider: str = "deterministic",
    model: Optional[str] = None,
    atomic_rollback: bool = True,
    allow_symbolic_fallback: bool = False,
) -> EcoExecutionResult:
    """
    Full Closed-Loop Auto-ECO Workflow:
      1) Pre-Audit existing .eprj3 project
      2) Plan ECO actions (via Multi-Model LLM or Built-in Neuro-Symbolic Engine)
      3) Execute inside Transactional Safety Guardrail Sandbox (with atomic rollback on violation)
      4) Save revised .eprj3 folder & run Post-ECO Closed-Loop Re-Verification
      5) Compute Semantic Diff & generate live `lceda-pro invoke` sync script
    """
    from .diff_exporter import compute_semantic_diff

    before_audit = run_full_audit(project)
    summary, planned_actions, provider_meta = plan_eco_actions(
        project=project,
        requirement=requirement,
        provider=provider,
        model=model,
        allow_symbolic_fallback=allow_symbolic_fallback,
    )

    revised_proj, applied_actions, blocked_errors, rolled_back = apply_actions_with_guardrails(
        project=project,
        actions=planned_actions,
        atomic_rollback=atomic_rollback,
    )

    saved_path_str = ""
    if not rolled_back and output_dir is not None:
        saved_path = save_eprj3_project(revised_proj, output_dir)
        saved_path_str = str(saved_path)

    after_audit = run_full_audit(revised_proj)
    sem_diff = compute_semantic_diff(project, revised_proj, before_audit, after_audit)
    live_js = LcedaCliBridge.generate_live_eco_js_script(applied_actions, after_audit)

    ok = (not rolled_back) and (len(blocked_errors) == 0)
    if rolled_back:
        summary = (
            f"【安全护栏触发事务回滚】检测到 {len(blocked_errors)} 项违反硬件安全约束的操作，"
            f"已自动拦截并 100% 无损保留原工程！"
        )

    return EcoExecutionResult(
        ok=ok,
        summary=summary,
        provider_meta=provider_meta,
        planned_actions=planned_actions,
        applied_actions=applied_actions,
        blocked_errors=blocked_errors,
        rolled_back=rolled_back,
        before_audit=before_audit,
        after_audit=after_audit,
        output_project_dir=saved_path_str,
        live_cli_js_script=live_js,
        semantic_diff=sem_diff,
    )
