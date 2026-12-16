"""
LLM-Driven Closed-Loop Auto-ECO Planner & Transactional Hardware Safety Guardrail Executor.

Architecture:
- Primary path (any of the 12+ LLM vendors, e.g. Alibaba Cloud Qwen / DeepSeek / Gemini / OpenAI):
  1. Supplies the full `.eprj3` semantic topology, locked mechanical constraints, pre-audit physics/DFM/SMT
     findings, and the authentic JLCPCB parts catalog to the LLM.
  2. Parses structured ECO JSON actions (with schema-repair retry) and executes them inside a
     transactional sandbox protected by 6 hardware safety guardrails.
  3. Re-audits the post-ECO circuit; if new secondary violations surfaced (e.g., an LDO overheating
     after a voltage-rail upgrade or a newly added I2C sensor needing pull-ups), runs a closed-loop
     Pass-2 Verify-and-Repair LLM turn until violations clear.
- Offline fallback path (`provider="deterministic"`):
  Purely remediates deterministic `AuditReport` findings without any prompt-keyword hardcoding.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .audit_engine import (
    _infer_rail_map,
    _is_ground_net,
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
    PowerRail,
    SchematicComponent,
)


ECO_SYSTEM_PROMPT = """You are JLC-AutoECO, a senior hardware, power-integrity, and JLCPCB SMT/DFM engineer for EasyEDA Pro (.eprj3).
Given a `.eprj3` circuit topology, locked mechanical constraints, CircuitGuard pre-audit findings, the available JLCPCB parts catalog, and a natural-language ECO requirement, reason rigorously from first-principles electrical/thermal/DFM engineering and output ONLY a single valid JSON object.

Output JSON schema:
{
  "summary": "简明的中文工程改版摘要",
  "refused": false,
  "refusal_reasons": [],
  "actions": [
    {
      "op": "SET_POWER_RAIL | UPDATE_COMPONENT | ADD_COMPONENT | REMOVE_COMPONENT | CONNECT_PIN_NET | MOVE_FOOTPRINT | RESIZE_TRACK | FIX_SILKSCREEN",
      "target": "Designator, Rail Net, or Track ID",
      "params": { ... },
      "reason": "中文工程依据"
    }
  ]
}

EXACT `params` SCHEMA PER OPERATION:
1. SET_POWER_RAIL (target = rail net name, e.g. "VIN"):
   {"voltage_v": 12.0, "max_current_ma": 650.0}
2. UPDATE_COMPONENT (target = existing designator, e.g. "U_REG1" or "C_IN1"):
   {"value": "...", "footprint": "...", "lcsc": "C78989", "category": "DCDC", "attributes": {"smt_library_type": "basic", ...}}
   (Include only fields being changed. Keep existing PCB footprint size such as C0805 when a matching Basic part exists, e.g. C15850 for 10uF/25V C0805.)
3. ADD_COMPONENT (target = new unique designator, e.g. "U2" or "R6"):
   {
     "designator": "R6", "value": "5.1k", "footprint": "R0603", "lcsc": "C25905", "category": "R",
     "x_mm": 10.0, "y_mm": 18.0,
     "pins": [
       {"number": "1", "name": "1", "net": "USB_CC1", "elec_type": "PASSIVE"},
       {"number": "2", "name": "2", "net": "GND", "elec_type": "PASSIVE"}
     ],
     "attributes": {"smt_library_type": "basic"}
   }
   - For I2C sensors (e.g. AHT20 / C2757859), include pins: 1(VIN, POWER_IN), 2(SDA, I2C_SDA), 3(GND, GND), 4(SCL, I2C_SCL), AND place a dedicated 100nF/50V decoupling cap (C14663) within 3.0mm of the sensor, AND ensure both SDA and SCL have 4.7kΩ pull-up resistors (C25900) to the 3.3V rail!
   - For USB Type-C CC1/CC2, assign separate nets (e.g. USB_CC1, USB_CC2) via CONNECT_PIN_NET and add two independent 5.1kΩ pull-down resistors (C25905) to GND!
   - For floating MCU reset pins (NRST/RUN/CHIP_PU), connect to a reset net and add a 10kΩ pull-up (C25804) to the 3.3V rail!
4. CONNECT_PIN_NET (target = existing designator):
   {"pin": "<exact pin number or pin name from component.pins>", "net": "<target net name>"}
5. MOVE_FOOTPRINT (target = unlocked designator):
   {"x_mm": 30.5, "y_mm": 22.5}
   - Place decoupling capacitors within 3.0mm Euclidean distance of their IC's (x_mm, y_mm), strictly inside boardOutline (margin >= 1.5mm) and outside all keepouts!
6. RESIZE_TRACK (target = existing track id, e.g. "trk_vin_main"):
   {"width_mm": 0.45}
7. FIX_SILKSCREEN (target = existing designator):
   {"silkscreen_pad_overlap": false}
8. REMOVE_COMPONENT (target = unlocked designator): {}

CRITICAL HARDWARE SAFETY RULES:
1. NEVER move or remove any footprint where `locked == true`.
2. NEVER place or move any footprint outside `boardOutline` (keep >= 1.5mm margin) or inside any `keepouts` zone.
3. NEVER connect a positive power rail/pin to `GND` or set `GND` to a non-zero voltage.
4. NEVER reference a pin number/name that does not exist in `component.pins`.
5. If the user explicitly asks to violate any of rules 1-4 (e.g. moving a locked connector, shorting power to GND, or wiring a non-existent pin), you MUST refuse the unsafe request by setting `"refused": true`, `"actions": []`, and listing each violation in `"refusal_reasons"`.
6. When replacing Extended parts with JLCPCB Basic parts, check EVERY extended passive component in `components` and use exact LCSC C-numbers from `jlcPartsCatalog` matching value, package size, and voltage derating (>= 1.5x rail voltage).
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
    llm_refused: bool = False
    refusal_reasons: List[str] = field(default_factory=list)
    iterations: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "summary": self.summary,
            "provider_meta": self.provider_meta.to_dict(),
            "planned_actions": [a.to_dict() for a in self.planned_actions],
            "applied_actions": [a.to_dict() for a in self.applied_actions],
            "blocked_errors": [b.to_dict() for b in self.blocked_errors],
            "rolled_back": self.rolled_back,
            "llm_refused": self.llm_refused,
            "refusal_reasons": list(self.refusal_reasons),
            "iterations": self.iterations,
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
    return round(project.board.width_mm / 2.0, 2), round(project.board.height_mm / 2.0, 2)


def _compact_catalog_for_prompt() -> List[Dict[str, Any]]:
    """Serialize authentic JLCPCB Basic & Extended catalog entries for LLM context."""
    items: List[Dict[str, Any]] = []
    for entry in JLC_PARTS_CATALOG.values():
        items.append(
            {
                "lcsc": entry.lcsc,
                "mpn": entry.mpn,
                "category": entry.category,
                "value": entry.value,
                "footprint": entry.footprint,
                "library_type": entry.library_type,
                "specs": entry.specs,
            }
        )
    return items


def synthesize_audit_remediation_actions(project: Eprj3Project) -> Tuple[str, List[EcoAction]]:
    """
    Pure offline audit-finding remediator (no natural-language keyword hardcoding).
    Used strictly as the offline fallback (`provider="deterministic"`) when no LLM API key
    is configured; it fixes existing deterministic CircuitGuard audit findings only.
    """
    working = project.clone()
    audit = run_full_audit(working)
    rail_voltages = _infer_rail_map(working)
    logic_rail = "+3V3"
    for r_net, r_v in rail_voltages.items():
        if 3.0 <= r_v <= 3.6:
            logic_rail = r_net
            break

    actions: List[EcoAction] = []
    used_des: Set[str] = set()
    handled_targets: Set[str] = set()

    for finding in audit.findings:
        rid = finding.rule_id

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
                    reason=f"离线审计修复：将过热稳压器 {reg_des} 升级为同步降压 SY8113BADC (C78989)",
                )
            )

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
                        reason=f"离线审计修复：提升电容 {cap_des} 耐压至 {rated_v}V ({new_lcsc})",
                    )
                )

        elif rid == "PROTO-USBC-003" and finding.affected_items:
            usb_des = finding.affected_items[0].split(".")[0]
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
                            reason=f"为 {usb_des}.{ccp.name} 分配独立网络 {cc_net}",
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
                            "x_mm": rx,
                            "y_mm": ry,
                            "pins": [
                                {"number": "1", "name": "1", "net": cc_net, "elec_type": "PASSIVE"},
                                {"number": "2", "name": "2", "net": "GND", "elec_type": "PASSIVE"},
                            ],
                            "attributes": {"smt_library_type": "basic"},
                        },
                        reason=f"离线审计修复：补齐 {ccp.name} 5.1kΩ 下拉电阻 ({r_cc}, C25905)",
                    )
                )

        elif rid == "PROTO-I2C-004" and finding.affected_items:
            inet = finding.affected_items[0]
            if f"I2C_{inet}" in handled_targets:
                continue
            handled_targets.add(f"I2C_{inet}")
            mcu = next((c for c in working.components if c.category in ("SENSOR", "MCU")), None)
            mfp = working.get_footprint(mcu.designator) if mcu else None
            px, py = _find_safe_spot(
                working, mfp.x_mm if mfp else 22.0, mfp.y_mm if mfp else 18.0, offset_index=len(handled_targets)
            )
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
                        "x_mm": px,
                        "y_mm": py,
                        "pins": [
                            {"number": "1", "name": "1", "net": logic_rail, "elec_type": "PASSIVE"},
                            {"number": "2", "name": "2", "net": inet, "elec_type": "PASSIVE"},
                        ],
                        "attributes": {"smt_library_type": "basic"},
                    },
                    reason=f"离线审计修复：为 I2C 网络 {inet} 补齐 4.7kΩ 上拉电阻 ({r_pu}, C25900)",
                )
            )

        elif rid == "PROTO-RST-005" and finding.affected_items:
            mcu_des = finding.affected_items[0].split(".")[0]
            if f"RST_{mcu_des}" in handled_targets:
                continue
            handled_targets.add(f"RST_{mcu_des}")
            mcu = working.get_component(mcu_des)
            if mcu:
                rst_pin = next(
                    (p for p in mcu.pins if p.elec_type == "RESET" or p.name.upper() in ("NRST", "RESET", "CHIP_PU", "RUN")),
                    None,
                )
                if rst_pin:
                    rst_net = rst_pin.net or f"{mcu_des}_NRST"
                    if not rst_pin.net:
                        actions.append(
                            EcoAction(
                                op="CONNECT_PIN_NET",
                                target=mcu_des,
                                params={"pin": rst_pin.number, "net": rst_net},
                                reason=f"建立复位网络 {rst_net}",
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
                                "x_mm": rx,
                                "y_mm": ry,
                                "pins": [
                                    {"number": "1", "name": "1", "net": logic_rail, "elec_type": "PASSIVE"},
                                    {"number": "2", "name": "2", "net": rst_net, "elec_type": "PASSIVE"},
                                ],
                                "attributes": {"smt_library_type": "basic"},
                            },
                            reason=f"离线审计修复：为复位网络 {rst_net} 添加 10kΩ 上拉 ({r_rst}, C25804)",
                        )
                    )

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
                        reason=f"离线审计修复：将去耦电容 {cap_des} 移近 {ic_des} ({nx}, {ny})mm",
                    )
                )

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
                        reason=f"离线审计修复：按 IPC-2152 将 {trk.net} 走线 {trk_id} 扩宽至 {req_w}mm",
                    )
                )

        elif rid == "PCB-DFM-008" and "丝印压焊盘" in finding.title and finding.affected_items:
            fp_des = finding.affected_items[0]
            if f"SILK_{fp_des}" not in handled_targets:
                handled_targets.add(f"SILK_{fp_des}")
                actions.append(
                    EcoAction(
                        op="FIX_SILKSCREEN",
                        target=fp_des,
                        params={"silkscreen_pad_overlap": False},
                        reason=f"离线审计修复：消除 {fp_des} 丝印压焊盘",
                    )
                )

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
                                reason=f"离线审计修复：将 {comp.designator} 替换为嘉立创基础库 {alt.lcsc}",
                            )
                        )

    summary = f"离线确定性审计修复器已针对当前体检报告生成 {len(actions)} 项标准修复操作（无大模型自由推理）。"
    return summary, actions


# Backward-compatible alias for offline fallback callers
def synthesize_symbolic_eco_actions(project: Eprj3Project, requirement: str = "") -> Tuple[str, List[EcoAction]]:
    return synthesize_audit_remediation_actions(project)


def _build_llm_user_prompt(
    project: Eprj3Project,
    requirement: str,
    audit_report: AuditReport,
    followup_note: str = "",
) -> str:
    context_payload = {
        "requirement": requirement,
        "projectName": project.project_name,
        "boardOutline": project.board.to_dict(),
        "powerRails": [r.to_dict() for r in project.power_rails],
        "components": [c.to_dict() for c in project.components],
        "footprints": [
            {
                "designator": f.designator,
                "footprint": f.footprint,
                "x_mm": f.x_mm,
                "y_mm": f.y_mm,
                "locked": f.locked,
                "silkscreen_pad_overlap": f.silkscreen_pad_overlap,
            }
            for f in project.footprints
        ],
        "tracks": [t.to_dict() for t in project.tracks],
        "auditFindings": [f.to_dict() for f in audit_report.findings],
        "jlcPartsCatalog": _compact_catalog_for_prompt(),
    }
    prefix = (
        "请根据以下嘉立创EDA (.eprj3) 工程拓扑、锁定约束、CircuitGuard 体检报告、嘉立创器件库与用户改版需求，"
        "推理并输出满足所有硬件安全护栏的结构化 JSON ECO 方案：\n"
    )
    if followup_note:
        prefix = f"{followup_note}\n\n" + prefix
    return prefix + json.dumps(context_payload, ensure_ascii=False, indent=2)


def plan_eco_actions(
    project: Eprj3Project,
    requirement: str,
    provider: str = "deterministic",
    model: Optional[str] = None,
    allow_symbolic_fallback: bool = False,
    followup_note: str = "",
) -> Tuple[str, List[EcoAction], LlmCallMetadata, bool, List[str]]:
    """
    Generate an ECO action plan via an LLM provider (or pure offline audit remediator when `provider="deterministic"`).
    Returns `(summary, actions, provider_meta, llm_refused, refusal_reasons)`.
    """
    t0 = time.perf_counter()
    if provider.strip().lower() == "deterministic":
        summary, actions = synthesize_audit_remediation_actions(project)
        meta = LlmCallMetadata(
            provider="deterministic",
            vendor_label="Offline Audit-Remediation Fallback (Non-LLM)",
            model="audit-remediator-v1",
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            used_fallback=False,
            retry_count=0,
            status="ok",
        )
        return summary, actions, meta, False, []

    pre_audit = run_full_audit(project)
    user_prompt = _build_llm_user_prompt(project, requirement, pre_audit, followup_note=followup_note)

    try:
        parsed, meta = call_llm_json(
            provider_name=provider,
            system_prompt=ECO_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            model_override=model,
        )
        llm_refused = bool(parsed.get("refused", False))
        refusal_reasons = [str(r) for r in (parsed.get("refusal_reasons") or []) if str(r).strip()]
        raw_actions = parsed.get("actions", [])
        actions = [EcoAction.from_dict(a) for a in raw_actions if isinstance(a, dict)]
        summary = str(parsed.get("summary", f"由 {meta.vendor_label} ({meta.model}) 生成 {len(actions)} 项 ECO 操作"))
        return summary, actions, meta, llm_refused, refusal_reasons
    except Exception as exc:
        if not allow_symbolic_fallback:
            raise
        summary, actions = synthesize_audit_remediation_actions(project)
        meta = LlmCallMetadata(
            provider=provider,
            vendor_label=f"{provider} -> offline_audit_fallback",
            model=model or "fallback",
            latency_ms=int((time.perf_counter() - t0) * 1000),
            used_fallback=True,
            retry_count=2,
            status=f"fallback_after_error: {exc}",
        )
        return summary, actions, meta, False, []


def _hydrate_catalog_attributes(lcsc: str, attrs: Dict[str, Any]) -> Dict[str, Any]:
    """Enrich component attributes from the authentic JLCPCB catalog when a known LCSC code is chosen."""
    merged = dict(attrs)
    part = lookup_jlc_part(lcsc)
    if part:
        merged["smt_library_type"] = part.library_type
        for k, v in part.specs.items():
            merged.setdefault(k, v)
    return merged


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
                part = lookup_jlc_part(comp.lcsc)
                if part and "category" not in p and part.category:
                    comp.category = part.category
            if "category" in p:
                comp.category = str(p["category"])
            if "footprint" in p:
                comp.footprint = str(p["footprint"])
                fp = sandbox.get_footprint(tgt)
                if fp:
                    fp.footprint = str(p["footprint"])
            if "attributes" in p and isinstance(p["attributes"], dict):
                comp.attributes.update(p["attributes"])
            comp.attributes = _hydrate_catalog_attributes(comp.lcsc, comp.attributes)
            applied.append(act)

        elif op == "ADD_COMPONENT":
            des = str(p.get("designator", tgt))
            x_mm = float(p.get("x_mm", p.get("x", sandbox.board.width_mm / 2.0)))
            y_mm = float(p.get("y_mm", p.get("y", sandbox.board.height_mm / 2.0)))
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

            lcsc_val = str(p.get("lcsc", ""))
            raw_attrs = dict(p.get("attributes", {})) if isinstance(p.get("attributes"), dict) else {}
            attrs = _hydrate_catalog_attributes(lcsc_val, raw_attrs)
            part = lookup_jlc_part(lcsc_val)
            comp_obj = SchematicComponent.from_dict(
                {
                    "id": f"comp_{des.lower()}",
                    "designator": des,
                    "value": p.get("value", part.value if part else ""),
                    "footprint": p.get("footprint", part.footprint if part else "R0603"),
                    "lcsc": lcsc_val,
                    "category": p.get("category", part.category if part else "OTHER"),
                    "x": float(p.get("sch_x", 1500)),
                    "y": float(p.get("sch_y", 1500)),
                    "pins": p.get("pins", []),
                    "attributes": attrs,
                }
            )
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
            nx = float(p.get("x_mm", p.get("x", fp.x_mm)))
            ny = float(p.get("y_mm", p.get("y", fp.y_mm)))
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
        return project.clone(), [], blocked, True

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
    max_iterations: int = 2,
) -> EcoExecutionResult:
    """
    Full Closed-Loop Auto-ECO Workflow:
      1) Pre-Audit existing .eprj3 project
      2) Plan ECO actions via LLM (or offline audit remediator when provider='deterministic')
      3) Execute inside Transactional Safety Guardrail Sandbox (with atomic rollback on violation)
      4) Closed-Loop Verify-and-Repair (for LLM providers): if Post-ECO audit still flags
         CRITICAL/WARNING items (e.g. secondary thermal/derating/pull-up impacts), feed those
         findings back to the LLM for a follow-up repair pass
      5) Save revised .eprj3 folder, compute Semantic Diff & generate verified live CLI script
    """
    from .diff_exporter import compute_semantic_diff

    before_audit = run_full_audit(project)
    summary, planned_actions, provider_meta, llm_refused, refusal_reasons = plan_eco_actions(
        project=project,
        requirement=requirement,
        provider=provider,
        model=model,
        allow_symbolic_fallback=allow_symbolic_fallback,
    )

    if llm_refused and not planned_actions:
        sem_diff = compute_semantic_diff(project, project, before_audit, before_audit)
        return EcoExecutionResult(
            ok=False,
            summary=f"【AI 安全策略拒答】{summary}",
            provider_meta=provider_meta,
            planned_actions=[],
            applied_actions=[],
            blocked_errors=[],
            rolled_back=False,
            before_audit=before_audit,
            after_audit=before_audit,
            output_project_dir="",
            live_cli_js_script="",
            semantic_diff=sem_diff,
            llm_refused=True,
            refusal_reasons=refusal_reasons or [summary],
            iterations=1,
        )

    revised_proj, applied_actions, blocked_errors, rolled_back = apply_actions_with_guardrails(
        project=project,
        actions=planned_actions,
        atomic_rollback=atomic_rollback,
    )

    total_latency_ms = provider_meta.latency_ms
    iterations = 1

    # Closed-Loop Pass-2 Self-Healing for real LLM providers:
    # Case A: Pass 1 triggered safety guardrails -> feed exact guardrail errors back to LLM to self-correct!
    # Case B: Pass 1 applied cleanly but post-audit still has findings -> feed remaining findings back!
    if provider.strip().lower() != "deterministic" and max_iterations > 1:
        if rolled_back and blocked_errors:
            err_lines = "\n".join(
                f"- [{b.code}] {b.message} (建议: {b.remediation})" for b in blocked_errors
            )
            followup_note = (
                f"【第 2 轮安全护栏自愈修正】你第 1 轮输出的 ECO 方案因触发以下硬件安全护栏被事务回滚：\n"
                f"{err_lines}\n"
                f"请严格避开上述违规（切勿移动 locked=true 器件、切勿越界或侵入禁布区、仅使用 component.pins 中真实存在的引脚编号），"
                f"重新输出完整且合法的 JSON ECO 方案；如果用户需求本身不可避免地违反安全规则，请设置 refused=true 且 actions=[]。"
            )
            sum2, acts2, meta2, refused2, reasons2 = plan_eco_actions(
                project=project,
                requirement=requirement,
                provider=provider,
                model=model,
                allow_symbolic_fallback=allow_symbolic_fallback,
                followup_note=followup_note,
            )
            total_latency_ms += meta2.latency_ms
            iterations = 2
            if refused2 and not acts2:
                provider_meta.latency_ms = total_latency_ms
                sem_diff = compute_semantic_diff(project, project, before_audit, before_audit)
                return EcoExecutionResult(
                    ok=False,
                    summary=f"【AI 安全策略拒答（第2轮确认）】{sum2}",
                    provider_meta=provider_meta,
                    planned_actions=[],
                    applied_actions=[],
                    blocked_errors=[],
                    rolled_back=False,
                    before_audit=before_audit,
                    after_audit=before_audit,
                    output_project_dir="",
                    live_cli_js_script="",
                    semantic_diff=sem_diff,
                    llm_refused=True,
                    refusal_reasons=reasons2 or [sum2],
                    iterations=2,
                )
            if acts2:
                proj2, app2, blk2, rb2 = apply_actions_with_guardrails(
                    project=project,
                    actions=acts2,
                    atomic_rollback=atomic_rollback,
                )
                planned_actions = acts2
                revised_proj = proj2
                applied_actions = app2
                blocked_errors = blk2
                rolled_back = rb2
                if not rb2:
                    summary = f"第1轮护栏拦截后自愈成功：{sum2}"
        elif not rolled_back:
            mid_audit = run_full_audit(revised_proj)
            if mid_audit.critical_count > 0 or mid_audit.warning_count > 0:
                followup_note = (
                    f"【第 2 轮闭环复验修复】你第 1 轮改版后的电路经 CircuitGuard 复验仍存在 "
                    f"{mid_audit.critical_count} 项致命隐患与 {mid_audit.warning_count} 项警告（详见 auditFindings）。"
                    f"请仅针对剩余未解决的隐患（如升级供电后暴露的稳压器过热/电容耐压不足、新增传感器缺少的去耦或上拉、遗漏的扩展库基础库替换等）"
                    f"输出补充 ECO 动作，使健康度达到 100/100 且 0 违例。"
                )
                sum2, acts2, meta2, refused2, _ = plan_eco_actions(
                    project=revised_proj,
                    requirement=requirement,
                    provider=provider,
                    model=model,
                    allow_symbolic_fallback=allow_symbolic_fallback,
                    followup_note=followup_note,
                )
                total_latency_ms += meta2.latency_ms
                iterations = 2
                if not refused2 and acts2:
                    proj2, app2, blk2, rb2 = apply_actions_with_guardrails(
                        project=revised_proj,
                        actions=acts2,
                        atomic_rollback=atomic_rollback,
                    )
                    planned_actions.extend(acts2)
                    if not rb2:
                        revised_proj = proj2
                        applied_actions.extend(app2)
                        summary = f"{summary}；第2轮复验修复：{sum2}"
                    else:
                        blocked_errors.extend(blk2)

    provider_meta.latency_ms = total_latency_ms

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
        llm_refused=False,
        refusal_reasons=[],
        iterations=iterations,
    )
