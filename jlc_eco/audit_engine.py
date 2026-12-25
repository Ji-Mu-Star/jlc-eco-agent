"""
Multi-Domain Physics, Electrical Margin, Protocol & JLCPCB DFM/SMT Cost Audit Engine.

Checks 10 engineering rule classes across Schematic (.esch2), PCB (.epcb2), and BOM:
  1. PWR-THERM-001   : LDO input overvoltage, dropout & junction temperature (Tj = Ta + Pdiss * RthJA)
  2. ELEC-CAP-002    : MLCC voltage rating derating margin (>= 1.5x rail voltage)
  3. PROTO-USBC-003  : USB Type-C CC1/CC2 independent 5.1kΩ Rd pull-down compliance
  4. PROTO-I2C-004   : I2C open-drain SDA/SCL pull-up resistor verification
  5. PROTO-RST-005   : MCU NRST/RESET/EN pin floating hazard check
  6. PCB-DECAP-006   : High-frequency decoupling capacitor 2D Euclidean distance to IC (< 6.0 mm)
  7. PCB-IPC2152-007 : IPC-2152 PCB trace current capacity vs expected rail current
  8. PCB-DFM-008     : Silkscreen-on-pad overlap, board boundary & RF keepout intrusion
  9. JLC-SMT-009     : JLCPCB SMT Extended Library feeder fee (¥20/part) optimization to Basic Library
 10. EPRJ3-SYNTAX-010: Source log-record structural integrity warnings
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Set, Tuple

from .jlc_parts_db import (
    JLCPCB_EXTENDED_FEEDER_FEE_CNY,
    lookup_jlc_part,
    recommend_basic_alternative,
)
from .models import (
    AuditFinding,
    AuditReport,
    Eprj3Project,
    PcbFootprint,
    SchematicComponent,
)


AMBIENT_TEMP_C = 35.0  # Industrial enclosed ambient baseline (°C)


def ipc2152_max_current_ma(width_mm: float, copper_oz: float = 1.0, temp_rise_c: float = 10.0) -> float:
    """
    IPC-2152 / IPC-2221 external layer trace current capacity approximation:
      I (Amps) = 0.048 * (dT ^ 0.44) * (Area_mils2 ^ 0.725)
    """
    if width_mm <= 0:
        return 0.0
    width_mils = width_mm / 0.0254
    thickness_mils = copper_oz * 1.378
    area_mils2 = width_mils * thickness_mils
    amps = 0.048 * (temp_rise_c ** 0.44) * (area_mils2 ** 0.725)
    return round(amps * 1000.0, 1)


def ipc2152_required_width_mm(current_ma: float, copper_oz: float = 1.0, temp_rise_c: float = 10.0) -> float:
    """Inverse IPC-2152 calculation returning recommended trace width in mm (rounded up to 0.05 mm)."""
    if current_ma <= 0:
        return 0.25
    amps = current_ma / 1000.0
    area_mils2 = (amps / (0.048 * (temp_rise_c ** 0.44))) ** (1.0 / 0.725)
    width_mils = area_mils2 / (copper_oz * 1.378)
    width_mm = width_mils * 0.0254
    # Add 15% safety margin and snap to 0.05mm grid
    safe_mm = math.ceil((width_mm * 1.15) * 20.0) / 20.0
    return max(0.25, round(safe_mm, 2))


def _is_ground_net(net: str) -> bool:
    u = net.strip().upper()
    return u in ("GND", "AGND", "DGND", "PGND", "VSS", "0V")


def _infer_rail_map(project: Eprj3Project) -> Dict[str, float]:
    rails: Dict[str, float] = {}
    for r in project.power_rails:
        rails[r.net.upper()] = r.voltage_v
    # Heuristic fallback from common net names if not declared explicitly
    for comp in project.components:
        for p in comp.pins:
            net_u = p.net.strip().upper()
            if not net_u or net_u in rails or _is_ground_net(net_u):
                continue
            if net_u in ("+12V", "12V", "VIN_12V"):
                rails[net_u] = 12.0
            elif net_u in ("+24V", "24V"):
                rails[net_u] = 24.0
            elif net_u in ("+5V", "5V", "VBUS", "VCC_5V"):
                rails[net_u] = 5.0
            elif net_u in ("+3V3", "3V3", "3.3V", "VCC_3V3", "VDD"):
                rails[net_u] = 3.3
    return rails


def _estimate_downstream_load_ma(project: Eprj3Project, out_net: str) -> float:
    rail = project.get_rail(out_net)
    total_ma = 0.0
    for comp in project.components:
        if comp.category in ("MCU", "SENSOR", "OTHER"):
            if any(p.net.upper() == out_net.upper() for p in comp.pins):
                part = lookup_jlc_part(comp.lcsc)
                comp_i = float(
                    comp.attributes.get(
                        "typ_current_ma",
                        part.specs.get("typ_current_ma", 25.0) if part else 25.0,
                    )
                )
                total_ma += comp_i
    if rail and rail.max_current_ma > total_ma:
        return rail.max_current_ma
    return max(total_ma, 50.0)


def run_full_audit(project: Eprj3Project) -> AuditReport:
    findings: List[AuditFinding] = []
    rail_voltages = _infer_rail_map(project)
    power_summary: List[Dict[str, Any]] = []

    # 0. Check parse warnings (EPRJ3-SYNTAX-010)
    for warn in project.parse_warnings:
        findings.append(
            AuditFinding(
                rule_id="EPRJ3-SYNTAX-010",
                severity="WARNING",
                category="PCB_DFM",
                title=".eprj3 工程源文件存在损坏或非标准记录行",
                description=f"解析器已自动隔离异常记录行以保护工程加载：{warn}",
                affected_items=[project.project_name],
                metric_value="Malformed Record",
                threshold_limit="0 Syntax Errors",
                suggested_fix="使用 jlc-eco 保存规范化新版 .eprj3 以清理损坏记录行。",
            )
        )

    # 1. Power Tree & Regulator Thermal / Voltage Margin (PWR-THERM-001)
    for comp in project.components:
        if comp.category in ("LDO", "DCDC"):
            part = lookup_jlc_part(comp.lcsc)
            specs = dict(part.specs) if part else {}
            specs.update(comp.attributes)

            vin_pin = next((p for p in comp.pins if p.elec_type == "POWER_IN" or p.name.upper() in ("VIN", "IN")), None)
            vout_pin = next((p for p in comp.pins if p.elec_type == "POWER_OUT" or p.name.upper() in ("VOUT", "OUT", "SW")), None)
            if not vin_pin or not vout_pin:
                continue

            vin_v = rail_voltages.get(vin_pin.net.upper(), 5.0)
            vout_v = float(specs.get("vout_v", rail_voltages.get(vout_pin.net.upper(), 3.3)))
            max_vin_v = float(specs.get("max_vin_v", 15.0))
            rth_ja = float(specs.get("rth_ja_cw", 62.0))
            tj_max = float(specs.get("tj_max_c", 125.0))
            load_ma = _estimate_downstream_load_ma(project, vout_pin.net)

            if comp.category == "LDO":
                pdiss_w = max(0.0, (vin_v - vout_v) * (load_ma / 1000.0))
            else:
                eff = float(specs.get("efficiency", 0.90))
                pout_w = vout_v * (load_ma / 1000.0)
                pdiss_w = pout_w * ((1.0 / max(eff, 0.5)) - 1.0)

            est_tj = round(AMBIENT_TEMP_C + pdiss_w * rth_ja, 1)
            power_summary.append(
                {
                    "designator": comp.designator,
                    "topology": comp.category,
                    "part": comp.value,
                    "vin_net": vin_pin.net,
                    "vin_v": vin_v,
                    "vout_net": vout_pin.net,
                    "vout_v": vout_v,
                    "load_ma": round(load_ma, 1),
                    "pdiss_w": round(pdiss_w, 3),
                    "est_tj_c": est_tj,
                }
            )

            if vin_v > max_vin_v:
                findings.append(
                    AuditFinding(
                        rule_id="PWR-THERM-001",
                        severity="CRITICAL",
                        category="ELECTRICAL_MARGIN",
                        title=f"稳压器 {comp.designator} ({comp.value}) 输入电压超限击穿风险",
                        description=(
                            f"{comp.designator} 输入网络 {vin_pin.net}={vin_v}V 超过芯片极限耐压 {max_vin_v}V！"
                        ),
                        affected_items=[comp.designator, vin_pin.net],
                        metric_value=f"Vin={vin_v}V",
                        threshold_limit=f"<= {max_vin_v}V",
                        suggested_fix="升级为耐压 >=18V 的同步降压 DC-DC (如 SY8113BADC / C78989)。",
                    )
                )

            if est_tj > tj_max - 15.0:
                sev = "CRITICAL" if est_tj >= tj_max else "WARNING"
                findings.append(
                    AuditFinding(
                        rule_id="PWR-THERM-001",
                        severity=sev,
                        category="THERMAL",
                        title=f"稳压器 {comp.designator} ({comp.value}) 热耗散过高导致过热保护/烧毁",
                        description=(
                            f"在 {vin_pin.net}={vin_v}V -> {vout_pin.net}={vout_v}V @ {load_ma:.0f}mA 工况下，"
                            f"{comp.designator} 耗散功率高达 {pdiss_w:.2f}W，预估结温 Tj={est_tj}°C（极限 {tj_max}°C）。"
                        ),
                        affected_items=[comp.designator, vin_pin.net, vout_pin.net],
                        metric_value=f"Pd={pdiss_w:.2f}W, Tj={est_tj}°C",
                        threshold_limit=f"Tj <= {tj_max - 15.0}°C",
                        suggested_fix="将高压差线性 LDO 替换为嘉立创基础库同步降压转换器 SY8113BADC (C78989, η≈92%)。",
                    )
                )

    # 2. Capacitor Voltage Derating Check (ELEC-CAP-002)
    for comp in project.components:
        if comp.category.upper() != "C":
            continue
        part = lookup_jlc_part(comp.lcsc)
        rated_v = float(
            comp.attributes.get(
                "rated_voltage_v",
                part.specs.get("rated_voltage_v", 50.0) if part else 50.0,
            )
        )
        for p in comp.pins:
            net_u = p.net.strip().upper()
            if net_u in rail_voltages and not _is_ground_net(net_u):
                rail_v = rail_voltages[net_u]
                required_v = round(rail_v * 1.5, 1)
                if rated_v < rail_v * 1.1:
                    findings.append(
                        AuditFinding(
                            rule_id="ELEC-CAP-002",
                            severity="CRITICAL",
                            category="ELECTRICAL_MARGIN",
                            title=f"电容 {comp.designator} ({comp.value}/{rated_v}V) 耐压击穿风险",
                            description=(
                                f"{comp.designator} 挂载于 {p.net} ({rail_v}V) 电源轨，额定耐压仅 {rated_v}V，"
                                f"低于安全裕量门槛 ({required_v}V)，存在 MLCC 直流偏压失效与短路起火风险！"
                            ),
                            affected_items=[comp.designator, p.net],
                            metric_value=f"Rated {rated_v}V on {rail_v}V rail",
                            threshold_limit=f">= {required_v}V (1.5x derating)",
                            suggested_fix=f"替换为 25V/50V 嘉立创基础库电容（如 10uF/25V C19702 或 100nF/50V C14663）。",
                        )
                    )
                elif rated_v < required_v:
                    findings.append(
                        AuditFinding(
                            rule_id="ELEC-CAP-002",
                            severity="WARNING",
                            category="ELECTRICAL_MARGIN",
                            title=f"电容 {comp.designator} ({comp.value}/{rated_v}V) 降额裕量不足",
                            description=(
                                f"{comp.designator} 在 {p.net} ({rail_v}V) 轨上耐压为 {rated_v}V，低于 1.5 倍推荐降额值 {required_v}V。"
                            ),
                            affected_items=[comp.designator, p.net],
                            metric_value=f"Rated {rated_v}V on {rail_v}V rail",
                            threshold_limit=f">= {required_v}V",
                            suggested_fix="建议升级至 >=25V X5R/X7R 嘉立创基础库 MLCC。",
                        )
                    )

    # 3. USB Type-C CC1 / CC2 5.1k Pull-down Check (PROTO-USBC-003)
    resistors = [c for c in project.components if c.category.upper() == "R"]
    for comp in project.components:
        cc_pins = [
            p for p in comp.pins
            if p.elec_type == "USB_CC" or p.name.upper() in ("CC1", "CC2")
        ]
        if not cc_pins:
            continue
        # Check whether CC1 and CC2 are shorted together
        cc_nets = [p.net.strip() for p in cc_pins if p.net.strip()]
        if len(cc_pins) >= 2 and len(set(cc_nets)) == 1 and len(cc_nets) >= 2:
            findings.append(
                AuditFinding(
                    rule_id="PROTO-USBC-003",
                    severity="CRITICAL",
                    category="PROTOCOL_BUS",
                    title=f"USB Type-C 接口 {comp.designator} CC1/CC2 违规短接",
                    description="CC1 与 CC2 不可共用单颗下拉电阻，否则带 E-Marker 的 C-to-C 线缆无法识别受电端（UFP）。",
                    affected_items=[comp.designator],
                    metric_value="CC1 & CC2 shorted",
                    threshold_limit="Independent 5.1kΩ Rd per CC pin",
                    suggested_fix="将 CC1、CC2 拆分为独立网络并分别接 5.1kΩ (C25905) 下拉至 GND。",
                )
            )
        for ccp in cc_pins:
            if not ccp.net or _is_ground_net(ccp.net):
                findings.append(
                    AuditFinding(
                        rule_id="PROTO-USBC-003",
                        severity="CRITICAL",
                        category="PROTOCOL_BUS",
                        title=f"USB Type-C {comp.designator}.{ccp.name} 漏接 5.1kΩ 下拉电阻",
                        description=(
                            f"{comp.designator} 引脚 {ccp.name} 当前为 '{ccp.net or '悬空'}'，使用 C-to-C 充电器/线缆时将无法诱骗 5V VBUS 输出！"
                        ),
                        affected_items=[f"{comp.designator}.{ccp.name}"],
                        metric_value=ccp.net or "FLOATING",
                        threshold_limit="5.1kΩ ±10% to GND",
                        suggested_fix=f"为 {comp.designator}.{ccp.name} 补充嘉立创基础库 5.1kΩ 电阻 (C25905) 下拉到 GND。",
                    )
                )
            else:
                # Verify a ~5.1k resistor connects ccp.net to GND
                has_rd = False
                for r in resistors:
                    r_nets = [rp.net for rp in r.pins]
                    if ccp.net in r_nets and any(_is_ground_net(rn) for rn in r_nets):
                        if "5.1K" in r.value.upper().replace("Ω", ""):
                            has_rd = True
                            break
                if not has_rd:
                    findings.append(
                        AuditFinding(
                            rule_id="PROTO-USBC-003",
                            severity="CRITICAL",
                            category="PROTOCOL_BUS",
                            title=f"USB Type-C {comp.designator}.{ccp.name} ({ccp.net}) 未检测到 5.1kΩ 对地下拉电阻",
                            description=f"网络 {ccp.net} 缺少到 GND 的 5.1kΩ 下拉电阻，Type-C PD 供电握手将失败。",
                            affected_items=[comp.designator, ccp.net],
                            metric_value="Missing 5.1k Rd",
                            threshold_limit="5.1kΩ to GND",
                            suggested_fix=f"在 {ccp.net} 与 GND 之间添加 5.1kΩ 基础库电阻 (C25905)。",
                        )
                    )

    # 4. I2C Bus SDA/SCL Pull-up Check (PROTO-I2C-004)
    i2c_nets: Set[str] = set()
    for comp in project.components:
        for p in comp.pins:
            if p.elec_type in ("I2C_SDA", "I2C_SCL") or p.net.upper() in ("I2C_SDA", "I2C_SCL", "SDA", "SCL"):
                if p.net:
                    i2c_nets.add(p.net)

    for inet in sorted(i2c_nets):
        has_pullup = False
        for r in resistors:
            r_nets = [rp.net for rp in r.pins]
            if inet in r_nets and any(rn.upper() in rail_voltages and not _is_ground_net(rn) for rn in r_nets):
                has_pullup = True
                break
        if not has_pullup:
            findings.append(
                AuditFinding(
                    rule_id="PROTO-I2C-004",
                    severity="CRITICAL",
                    category="PROTOCOL_BUS",
                    title=f"I2C 开漏总线 {inet} 漏接上拉电阻",
                    description=f"I2C 信号网络 {inet} 未检测到连接至正电源轨的上拉电阻，总线无法拉高通信！",
                    affected_items=[inet],
                    metric_value="No Pull-up",
                    threshold_limit="2.2kΩ ~ 10kΩ to VCC/3V3",
                    suggested_fix=f"在 {inet} 与 +3V3 之间添加 4.7kΩ 嘉立创基础库电阻 (C25900)。",
                )
            )

    # 5. MCU Reset Pin Floating Check (PROTO-RST-005)
    for comp in project.components:
        if comp.category != "MCU":
            continue
        for p in comp.pins:
            if p.elec_type == "RESET" or p.name.upper() in ("NRST", "RESET", "CHIP_PU", "RUN"):
                if not p.net:
                    findings.append(
                        AuditFinding(
                            rule_id="PROTO-RST-005",
                            severity="WARNING",
                            category="PROTOCOL_BUS",
                            title=f"主控 {comp.designator} 复位/使能引脚 {p.name} 悬空",
                            description=f"{comp.designator}.{p.name} 未连接外部上拉电阻，易受空间电磁干扰导致随机重启。",
                            affected_items=[f"{comp.designator}.{p.name}"],
                            metric_value="Floating",
                            threshold_limit="10kΩ pull-up to VDD",
                            suggested_fix=f"为 {comp.designator}.{p.name} 添加 10kΩ 嘉立创基础库上拉电阻 (C25804)。",
                        )
                    )
                else:
                    has_pu = any(
                        p.net in [rp.net for rp in r.pins]
                        and any(rn.upper() in rail_voltages for rn in [rp.net for rp in r.pins])
                        for r in resistors
                    )
                    if not has_pu:
                        findings.append(
                            AuditFinding(
                                rule_id="PROTO-RST-005",
                                severity="WARNING",
                                category="PROTOCOL_BUS",
                                title=f"主控 {comp.designator} 复位网络 {p.net} 缺少外部强上拉",
                                description=f"复位网络 {p.net} 未检测到外部上拉电阻，抗 ESD/EFT 脉冲能力较弱。",
                                affected_items=[comp.designator, p.net],
                                metric_value="Weak/Internal only",
                                threshold_limit="10kΩ external pull-up",
                                suggested_fix=f"在 {p.net} 与 3.3V 之间补充 10kΩ 上拉电阻 (C25804)。",
                            )
                        )

    # 6. Decoupling Capacitor Physical Distance Check (PCB-DECAP-006)
    fp_map: Dict[str, PcbFootprint] = {f.designator.upper(): f for f in project.footprints}
    decaps = [
        c for c in project.components
        if c.category == "C" and any(v in c.value.upper() for v in ("100NF", "0.1UF", "1UF"))
    ]
    for comp in project.components:
        if comp.category not in ("MCU", "SENSOR"):
            continue
        ic_fp = fp_map.get(comp.designator.upper())
        if not ic_fp:
            continue
        pwr_pins = [
            p for p in comp.pins
            if p.elec_type == "POWER_IN" or p.name.upper() in ("VDD", "VCC", "3V3", "AVDD")
        ]
        if not pwr_pins:
            continue
        pwr_net = pwr_pins[0].net
        same_net_caps = [
            c for c in decaps if any(cp.net.upper() == pwr_net.upper() for cp in c.pins)
        ]
        if not same_net_caps:
            findings.append(
                AuditFinding(
                    rule_id="PCB-DECAP-006",
                    severity="WARNING",
                    category="PCB_DFM",
                    title=f"芯片 {comp.designator} ({comp.value}) 缺少高频去耦电容",
                    description=f"{comp.designator} 供电网络 {pwr_net} 上未找到 100nF/1uF 去耦电容。",
                    affected_items=[comp.designator, pwr_net],
                    metric_value="0 Decoupling Caps",
                    threshold_limit=">=1x 100nF within 6.0mm",
                    suggested_fix=f"在 {comp.designator} 电源引脚 3mm 内放置 100nF 基础库电容 (C14663)。",
                )
            )
            continue

        # Measure distance to closest decoupling capacitor on PCB
        best_dist = 9999.0
        best_cap_des = ""
        for cap in same_net_caps:
            cfp = fp_map.get(cap.designator.upper())
            if not cfp:
                continue
            d = math.hypot(cfp.x_mm - ic_fp.x_mm, cfp.y_mm - ic_fp.y_mm)
            if d < best_dist:
                best_dist = d
                best_cap_des = cap.designator

        if best_dist > 6.0 and best_cap_des:
            findings.append(
                AuditFinding(
                    rule_id="PCB-DECAP-006",
                    severity="WARNING",
                    category="PCB_DFM",
                    title=f"去耦电容 {best_cap_des} 距离 {comp.designator} 过远 ({best_dist:.1f}mm)",
                    description=(
                        f"{comp.designator} 最近的去耦电容 {best_cap_des} 物理欧氏距离达 {best_dist:.1f}mm（>6.0mm），"
                        f"引线寄生电感将导致高频开关噪声抑制失效。"
                    ),
                    affected_items=[comp.designator, best_cap_des],
                    metric_value=f"{best_dist:.1f} mm",
                    threshold_limit="<= 6.0 mm",
                    suggested_fix=f"将 {best_cap_des} 移动至贴近 {comp.designator} 电源引脚 (<3.0mm) 处。",
                )
            )

    # 7. IPC-2152 PCB Trace Current Capacity Check (PCB-IPC2152-007)
    for trk in project.tracks:
        rail = project.get_rail(trk.net)
        expected_ma = trk.expected_current_ma or (rail.max_current_ma if rail else 0.0)
        if expected_ma <= 0:
            continue
        max_ma = ipc2152_max_current_ma(trk.width_mm, copper_oz=project.board.copper_oz)
        if expected_ma > max_ma:
            req_w = ipc2152_required_width_mm(expected_ma, copper_oz=project.board.copper_oz)
            findings.append(
                AuditFinding(
                    rule_id="PCB-IPC2152-007",
                    severity="WARNING" if expected_ma <= max_ma * 1.35 else "CRITICAL",
                    category="PCB_DFM",
                    title=f"电源走线 {trk.id} ({trk.net}) 线宽 {trk.width_mm}mm 载流不足",
                    description=(
                        f"依据 IPC-2152 外层 {project.board.copper_oz}oz 铜厚 ΔT=10°C 标准，"
                        f"{trk.width_mm}mm 走线安全载流仅 {max_ma:.0f}mA，低于目标电流 {expected_ma:.0f}mA。"
                    ),
                    affected_items=[trk.id, trk.net],
                    metric_value=f"{trk.width_mm}mm ({max_ma:.0f}mA max)",
                    threshold_limit=f">= {req_w}mm ({expected_ma:.0f}mA)",
                    suggested_fix=f"将网络 {trk.net} 主干走线 {trk.id} 扩宽至 {req_w}mm。",
                )
            )

    # 8. PCB DFM: Silkscreen Overlap, Out-of-Bounds & Keepout Intrusion (PCB-DFM-008)
    for fp in project.footprints:
        if fp.silkscreen_pad_overlap:
            findings.append(
                AuditFinding(
                    rule_id="PCB-DFM-008",
                    severity="WARNING",
                    category="PCB_DFM",
                    title=f"封装 {fp.designator} 位号丝印压焊盘 (SMT 虚焊隐患)",
                    description=f"{fp.designator} 丝印油墨覆盖焊盘区域，回流焊时会导致锡膏润湿不良与立碑缺陷。",
                    affected_items=[fp.designator],
                    metric_value="Silkscreen on Pad",
                    threshold_limit="Clearance >= 0.15mm",
                    suggested_fix=f"自动偏移 {fp.designator} 位号丝印以避让焊盘开窗区。",
                )
            )
        if not project.board.in_bounds(fp.x_mm, fp.y_mm, margin_mm=0.5):
            findings.append(
                AuditFinding(
                    rule_id="PCB-DFM-008",
                    severity="CRITICAL",
                    category="PCB_DFM",
                    title=f"器件 {fp.designator} 坐标 ({fp.x_mm}, {fp.y_mm})mm 超出板框边界",
                    description=f"板框尺寸为 {project.board.width_mm}x{project.board.height_mm}mm，{fp.designator} 存在铣刀切件风险。",
                    affected_items=[fp.designator],
                    metric_value=f"({fp.x_mm}, {fp.y_mm})mm",
                    threshold_limit=f"Inside {project.board.width_mm}x{project.board.height_mm}mm",
                    suggested_fix=f"将 {fp.designator} 移回有效布局区域内。",
                )
            )
        for kz in project.board.keepouts:
            if kz.contains(fp.x_mm, fp.y_mm) and fp.designator.upper() not in kz.name.upper():
                findings.append(
                    AuditFinding(
                        rule_id="PCB-DFM-008",
                        severity="CRITICAL",
                        category="PCB_DFM",
                        title=f"器件 {fp.designator} 侵入禁布区 '{kz.name}'",
                        description=f"{fp.designator} 位于 ({fp.x_mm}, {fp.y_mm})mm，破坏了射频天线净空或结构避让区 '{kz.name}'。",
                        affected_items=[fp.designator, kz.name],
                        metric_value=f"Inside {kz.name}",
                        threshold_limit="0 Keepout Intrusions",
                        suggested_fix=f"将 {fp.designator} 移出禁布区 {kz.name}。",
                    )
                )

    # 9. JLCPCB SMT Extended Library Cost Optimization (JLC-SMT-009)
    unique_extended_lcsc: Set[str] = set()
    optimizable_extended_keys: Set[str] = set()
    optimizable_designators: List[str] = []

    for comp in project.components:
        part = lookup_jlc_part(comp.lcsc)
        lib_type = str(
            comp.attributes.get(
                "smt_library_type",
                part.library_type if part else ("extended" if comp.lcsc else "extended"),
            )
        ).lower()
        if lib_type != "basic":
            key = comp.lcsc.upper() if comp.lcsc else f"UNSPEC_{comp.category}_{comp.value}_{comp.footprint}"
            unique_extended_lcsc.add(key)
            # Check if a drop-in Basic part exists
            min_v = 0.0
            for p in comp.pins:
                if p.net.upper() in rail_voltages and not _is_ground_net(p.net):
                    min_v = max(min_v, rail_voltages[p.net.upper()] * 1.5)
            alt = recommend_basic_alternative(comp.category, comp.value, comp.footprint, min_voltage_v=min_v)
            if alt:
                optimizable_extended_keys.add(key)
                optimizable_designators.append(f"{comp.designator}({comp.lcsc or '无料号'}->{alt.lcsc})")

    est_feeder_fee = round(len(unique_extended_lcsc) * JLCPCB_EXTENDED_FEEDER_FEE_CNY, 2)
    potential_savings = round(len(optimizable_extended_keys) * JLCPCB_EXTENDED_FEEDER_FEE_CNY, 2)

    if optimizable_extended_keys:
        findings.append(
            AuditFinding(
                rule_id="JLC-SMT-009",
                severity="WARNING",
                category="JLCPCB_SMT_COST",
                title=f"检测到 {len(optimizable_extended_keys)} 类扩展库阻容可替换为嘉立创 SMT 基础库（立省 ¥{potential_savings:.0f} 换料费）",
                description=(
                    f"嘉立创 SMT 扩展库每个料号需收 ¥{JLCPCB_EXTENDED_FEEDER_FEE_CNY:.0f} 换料费；"
                    f"以下器件存在同封装同精度免费基础库替代：{', '.join(optimizable_designators)}。"
                ),
                affected_items=[d.split("(")[0] for d in optimizable_designators],
                metric_value=f"{len(optimizable_extended_keys)} Extended types (¥{potential_savings:.0f} extra fee)",
                threshold_limit="0 Avoidable Extended Passives",
                suggested_fix="执行 SMT 基础库自动换型 ECO，一键更新为嘉立创基础库 C 编号。",
            )
        )

    # 10. LED Current-Limiting Resistor Check (ELEC-LED-011)
    for comp in project.components:
        if comp.category.upper() != "LED" and not comp.designator.upper().startswith("LED"):
            continue
        led_nets = {p.net.strip().upper() for p in comp.pins if p.net.strip()}
        has_rail = any(n in rail_voltages and not _is_ground_net(n) for n in led_nets)
        has_gnd = any(_is_ground_net(n) for n in led_nets)
        if has_rail and has_gnd:
            findings.append(
                AuditFinding(
                    rule_id="ELEC-LED-011",
                    severity="CRITICAL",
                    category="ELECTRICAL_MARGIN",
                    title=f"发光二极管 {comp.designator} 直连电源与地（缺少限流电阻烧毁风险）",
                    description=(
                        f"{comp.designator} 两端直接跨越正电源轨与 GND，未串联限流电阻，"
                        f"通电后电流失控会瞬间烧毁 LED 或拉垮电源轨。"
                    ),
                    affected_items=[comp.designator],
                    metric_value="Direct Rail-to-GND",
                    threshold_limit="Series 220Ω ~ 1kΩ Resistor",
                    suggested_fix=f"在 {comp.designator} 回路中串联嘉立创基础库 1kΩ (C21190) 或 330Ω (C23138) 限流电阻。",
                )
            )

    # 11. Passive Crystal Load Capacitor Check (ELEC-XTAL-012)
    caps = [c for c in project.components if c.category.upper() == "C"]
    for comp in project.components:
        if comp.category.upper() != "CRYSTAL":
            continue
        sig_nets = [
            p.net.strip()
            for p in comp.pins
            if p.net.strip() and not _is_ground_net(p.net)
        ]
        missing_nets: List[str] = []
        for snet in sig_nets:
            has_load_cap = any(
                snet in [cp.net.strip() for cp in c.pins]
                and any(_is_ground_net(cp.net) for cp in c.pins)
                for c in caps
            )
            if not has_load_cap:
                missing_nets.append(snet)
        if missing_nets:
            findings.append(
                AuditFinding(
                    rule_id="ELEC-XTAL-012",
                    severity="WARNING",
                    category="ELECTRICAL_MARGIN",
                    title=f"无源晶振 {comp.designator} 引脚网络缺少对地负载匹配电容",
                    description=(
                        f"晶振 {comp.designator} 的网络 {', '.join(missing_nets)} 未检测到对地匹配电容（通常 12~22pF），"
                        f"可能导致不起振或主频严重偏离。"
                    ),
                    affected_items=[comp.designator] + missing_nets,
                    metric_value=f"Missing load cap on {len(missing_nets)} pin(s)",
                    threshold_limit="Matched pF C0G cap to GND per pin",
                    suggested_fix="为晶振两侧各配置一颗 22pF/50V C0G 基础库电容 (C1653 / C1555) 下拉至 GND。",
                )
            )

    # Calculate weighted health score (0 - 100)
    crit_cnt = sum(1 for f in findings if f.severity == "CRITICAL")
    warn_cnt = sum(1 for f in findings if f.severity == "WARNING")
    info_cnt = sum(1 for f in findings if f.severity == "INFO")
    raw_score = 100 - (crit_cnt * 22) - (warn_cnt * 8) - (info_cnt * 2)
    health_score = max(0, min(100, raw_score))

    return AuditReport(
        project_name=project.project_name,
        health_score=health_score,
        critical_count=crit_cnt,
        warning_count=warn_cnt,
        info_count=info_cnt,
        extended_parts_count=len(unique_extended_lcsc),
        estimated_smt_feeder_fee_cny=est_feeder_fee,
        potential_smt_savings_cny=potential_savings,
        findings=findings,
        power_summary=power_summary,
    )
