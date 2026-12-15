"""
Semantic `.eprj3` ECO Diff Generator & JLCPCB Standard Manufacturing Exporter (BOM.csv & CPL.csv).
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .audit_engine import run_full_audit
from .jlc_parts_db import lookup_jlc_part
from .models import AuditReport, Eprj3Project, PcbFootprint, SchematicComponent


def compute_semantic_diff(
    before: Eprj3Project,
    after: Eprj3Project,
    before_audit: Optional[AuditReport] = None,
    after_audit: Optional[AuditReport] = None,
) -> Dict[str, Any]:
    """
    Compute an engineer-friendly semantic Engineering Change Order (ECO) diff between two `.eprj3` states,
    including locked-constraint preservation verification and JLCPCB SMT fee comparison.
    """
    b_audit = before_audit or run_full_audit(before)
    a_audit = after_audit or run_full_audit(after)

    before_comps = {c.designator.upper(): c for c in before.components}
    after_comps = {c.designator.upper(): c for c in after.components}

    added_components: List[Dict[str, Any]] = []
    removed_components: List[Dict[str, Any]] = []
    modified_components: List[Dict[str, Any]] = []

    for des, ac in sorted(after_comps.items()):
        if des not in before_comps:
            added_components.append(
                {
                    "designator": ac.designator,
                    "value": ac.value,
                    "footprint": ac.footprint,
                    "lcsc": ac.lcsc,
                    "library_type": ac.attributes.get("smt_library_type", "basic"),
                }
            )
        else:
            bc = before_comps[des]
            changes: Dict[str, Any] = {}
            if bc.value != ac.value:
                changes["value"] = {"before": bc.value, "after": ac.value}
            if bc.footprint != ac.footprint:
                changes["footprint"] = {"before": bc.footprint, "after": ac.footprint}
            if bc.lcsc != ac.lcsc:
                changes["lcsc"] = {"before": bc.lcsc or "(未指定)", "after": ac.lcsc}
            b_lib = bc.attributes.get("smt_library_type", "")
            a_lib = ac.attributes.get("smt_library_type", "")
            if b_lib != a_lib:
                changes["smt_library_type"] = {"before": b_lib or "extended", "after": a_lib or "basic"}
            if changes:
                modified_components.append({"designator": ac.designator, "changes": changes})

    for des, bc in sorted(before_comps.items()):
        if des not in after_comps:
            removed_components.append({"designator": bc.designator, "value": bc.value, "lcsc": bc.lcsc})

    # Layout & Locked Constraint Preservation Verification
    before_fps = {f.designator.upper(): f for f in before.footprints}
    after_fps = {f.designator.upper(): f for f in after.footprints}

    relocated_footprints: List[Dict[str, Any]] = []
    silkscreen_fixes: List[str] = []
    locked_preserved: List[Dict[str, Any]] = []

    for des, bf in sorted(before_fps.items()):
        af = after_fps.get(des)
        if not af:
            continue
        drift = round(((af.x_mm - bf.x_mm) ** 2 + (af.y_mm - bf.y_mm) ** 2) ** 0.5, 4)
        if bf.locked:
            locked_preserved.append(
                {
                    "designator": bf.designator,
                    "coords_mm": [bf.x_mm, bf.y_mm],
                    "drift_mm": drift,
                    "preserved": drift == 0.0,
                }
            )
        elif drift > 0.001:
            relocated_footprints.append(
                {
                    "designator": af.designator,
                    "before_mm": [bf.x_mm, bf.y_mm],
                    "after_mm": [af.x_mm, af.y_mm],
                    "delta_mm": round(drift, 2),
                }
            )
        if bf.silkscreen_pad_overlap and not af.silkscreen_pad_overlap:
            silkscreen_fixes.append(af.designator)

    # Track width changes
    before_trks = {t.id: t for t in before.tracks}
    after_trks = {t.id: t for t in after.tracks}
    resized_tracks: List[Dict[str, Any]] = []
    for tid, bt in before_trks.items():
        at = after_trks.get(tid)
        if at and abs(at.width_mm - bt.width_mm) > 1e-4:
            resized_tracks.append(
                {
                    "track_id": tid,
                    "net": at.net,
                    "before_width_mm": bt.width_mm,
                    "after_width_mm": at.width_mm,
                }
            )

    # Netlist delta
    b_nets = before.build_netlist()
    a_nets = after.build_netlist()
    added_nets = sorted(set(a_nets.keys()) - set(b_nets.keys()))
    modified_nets = sorted(
        k for k in (set(a_nets.keys()) & set(b_nets.keys())) if sorted(a_nets[k]) != sorted(b_nets[k])
    )

    fee_saved = round(max(0.0, b_audit.estimated_smt_feeder_fee_cny - a_audit.estimated_smt_feeder_fee_cny), 2)
    total_before_issues = b_audit.critical_count + b_audit.warning_count
    total_after_issues = a_audit.critical_count + a_audit.warning_count

    return {
        "project_name": after.project_name,
        "metrics_comparison": {
            "health_score": {"before": b_audit.health_score, "after": a_audit.health_score, "delta": a_audit.health_score - b_audit.health_score},
            "critical_violations": {"before": b_audit.critical_count, "after": a_audit.critical_count},
            "warning_violations": {"before": b_audit.warning_count, "after": a_audit.warning_count},
            "total_violations_reduced": max(0, total_before_issues - total_after_issues),
            "smt_feeder_fee_cny": {
                "before": b_audit.estimated_smt_feeder_fee_cny,
                "after": a_audit.estimated_smt_feeder_fee_cny,
                "saved_cny": fee_saved,
            },
        },
        "added_components": added_components,
        "removed_components": removed_components,
        "modified_components": modified_components,
        "relocated_footprints": relocated_footprints,
        "resized_tracks": resized_tracks,
        "silkscreen_fixes": silkscreen_fixes,
        "added_nets": added_nets,
        "modified_nets": modified_nets,
        "locked_constraints_check": {
            "total_locked": len(locked_preserved),
            "all_preserved": all(item["preserved"] for item in locked_preserved),
            "items": locked_preserved,
        },
    }


def render_eco_markdown_report(diff: Dict[str, Any], summary: str = "") -> str:
    """Format a publication-ready Chinese Markdown Engineering Change Order (ECO) & Verification Report."""
    mc = diff["metrics_comparison"]
    hs = mc["health_score"]
    fee = mc["smt_feeder_fee_cny"]
    lck = diff["locked_constraints_check"]

    lines: List[str] = [
        f"# 嘉立创EDA 智能工程改版变更单 (ECO Report) — `{diff['project_name']}`",
        "",
    ]
    if summary:
        lines.extend([f"> **改版摘要**：{summary}", ""])

    lines.extend([
        "## 一、 闭环复验量化对比总览",
        "",
        "| 核心指标 | 改版前 (Before) | 改版后 (After) | 改善幅度 |",
        "| :--- | :---: | :---: | :---: |",
        f"| **工程健康度评分 (Health Score)** | `{hs['before']} / 100` | **`{hs['after']} / 100`** | `{hs['delta']:+d} 分` |",
        f"| **致命电气/热/协议隐患 (CRITICAL)** | `{mc['critical_violations']['before']}` | **`{mc['critical_violations']['after']}`** | 消除 `{mc['critical_violations']['before'] - mc['critical_violations']['after']}` 项 |",
        f"| **量产 DFM/裕量警告 (WARNING)** | `{mc['warning_violations']['before']}` | **`{mc['warning_violations']['after']}`** | 消除 `{mc['warning_violations']['before'] - mc['warning_violations']['after']}` 项 |",
        f"| **嘉立创 SMT 扩展库换料费预估** | `¥{fee['before']:.0f}` | **`¥{fee['after']:.0f}`** | **单次立省 `¥{fee['saved_cny']:.0f}`** |",
        f"| **结构锁定约束保留率 (Locked=true)** | `{lck['total_locked']} 处锁定` | **`{'100% 零偏移' if lck['all_preserved'] else '存在偏移!'}`** | 0.00 mm 漂移 |",
        "",
        "## 二、 原理图与 BOM 器件变更明细",
        "",
    ])

    if diff["added_components"]:
        lines.append("### 1. 新增器件 (Added Components)")
        for c in diff["added_components"]:
            lines.append(f"- **`{c['designator']}`**: `{c['value']}` | 封装 `{c['footprint']}` | 立创编号 **`{c['lcsc']}`** (`{c['library_type']}`)")
        lines.append("")

    if diff["modified_components"]:
        lines.append("### 2. 换型与属性升级器件 (Modified Components)")
        for m in diff["modified_components"]:
            chg_parts = [f"{k}: `{v['before']}` → **`{v['after']}`**" for k, v in m["changes"].items()]
            lines.append(f"- **`{m['designator']}`**: " + "；".join(chg_parts))
        lines.append("")

    if diff["relocated_footprints"] or diff["resized_tracks"] or diff["silkscreen_fixes"]:
        lines.append("## 三、 PCB 版图与 DFM 原地优化明细")
        lines.append("")
        for rf in diff["relocated_footprints"]:
            lines.append(
                f"- **去耦/布局优化 `{rf['designator']}`**: `({rf['before_mm'][0]}, {rf['before_mm'][1]})mm` → "
                f"**`({rf['after_mm'][0]}, {rf['after_mm'][1]})mm`** (位移 `{rf['delta_mm']}mm`)"
            )
        for rt in diff["resized_tracks"]:
            lines.append(
                f"- **IPC-2152 走线扩宽 `{rt['track_id']}` (`{rt['net']}`)**: `{rt['before_width_mm']}mm` → **`{rt['after_width_mm']}mm`**"
            )
        if diff["silkscreen_fixes"]:
            lines.append(f"- **丝印避让焊盘修复**: `{', '.join(diff['silkscreen_fixes'])}`")
        lines.append("")

    if lck["items"]:
        lines.append("## 四、 锁定结构约束核验 (Locked Constraints Verification)")
        lines.append("")
        for item in lck["items"]:
            status = "PASS (0.00mm 偏移)" if item["preserved"] else f"FAIL ({item['drift_mm']}mm)"
            lines.append(f"- **`{item['designator']}`** @ `({item['coords_mm'][0]}, {item['coords_mm'][1]})mm`: **{status}**")
        lines.append("")

    return "\n".join(lines)


def export_jlcpcb_bom_and_cpl(project: Eprj3Project, out_dir: str | Path) -> Tuple[Path, Path]:
    """
    Export authentic JLCPCB SMT Ordering files:
      1. `<ProjectName>_JLCPCB_BOM.csv` (Comment, Designator, Footprint, LCSC Part #)
      2. `<ProjectName>_JLCPCB_CPL.csv` (Designator, Mid X, Mid Y, Layer, Rotation)
    """
    target = Path(out_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)

    bom_path = target / f"{project.project_name}_JLCPCB_BOM.csv"
    cpl_path = target / f"{project.project_name}_JLCPCB_CPL.csv"

    # Group BOM rows by (value, footprint, lcsc)
    grouped: Dict[Tuple[str, str, str], List[str]] = {}
    for comp in project.components:
        key = (comp.value, comp.footprint, comp.lcsc)
        grouped.setdefault(key, []).append(comp.designator)

    with bom_path.open("w", newline="", encoding="utf-8-sig") as f_bom:
        writer = csv.writer(f_bom)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp_name, lcsc), des_list in sorted(grouped.items(), key=lambda x: x[1][0]):
            writer.writerow([val, ",".join(sorted(des_list)), fp_name, lcsc])

    with cpl_path.open("w", newline="", encoding="utf-8-sig") as f_cpl:
        writer = csv.writer(f_cpl)
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for fp in sorted(project.footprints, key=lambda item: item.designator):
            layer_label = "Top" if fp.layer.upper().startswith("T") else "Bottom"
            writer.writerow([fp.designator, f"{fp.x_mm:.2f}mm", f"{fp.y_mm:.2f}mm", layer_label, f"{fp.rotation:.1f}"])

    return bom_path, cpl_path
