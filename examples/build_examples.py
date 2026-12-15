"""
Reproducible Generator for the 4 Runnable `.eprj3` Benchmark Test Projects.

Each case is serialized by `jlc_eco.eprj3_engine.save_eprj3_project` into an
authentic lceda-pro v4.1 folder project (native .esch2/.epcb2/.ecfg records,
validated by the official `format validate` command), with schematic wiring in
the standard stub + Net Label / net-flag style and audit semantics persisted
in the `jlc_eco_semantics.json` sidecar.
"""
from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jlc_eco.eprj3_engine import save_eprj3_project
from jlc_eco.models import (
    BoardOutline,
    Eprj3Project,
    KeepoutZone,
    PcbFootprint,
    PcbTrack,
    PinSpec,
    PowerRail,
    SchematicComponent,
)


def build_case1_iot_power_12v(examples_dir: Path) -> Path:
    proj = Eprj3Project(
        project_name="ESP32C3_IoT_Node",
        description="案例1：5V Type-C 供电 ESP32-C3 物联网节点板（待升级 12V 工业输入 + 修复 Type-C CC/热耗散/耐压/线宽）",
        board=BoardOutline(
            width_mm=50.0,
            height_mm=36.0,
            copper_oz=1.0,
            layers=2,
            keepouts=[
                KeepoutZone(name="ESP32_RF_Keepout", x_min_mm=39.0, y_min_mm=10.0, x_max_mm=49.5, y_max_mm=26.0)
            ],
        ),
        power_rails=[
            PowerRail(net="VIN", voltage_v=5.0, max_current_ma=550.0, source="J_USB1"),
            PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=350.0, source="U_REG1"),
        ],
        components=[
            SchematicComponent(
                id="comp_j_usb1",
                designator="J_USB1",
                value="USB-Type-C-16P",
                footprint="USB-C-SMD-16P",
                lcsc="C2765186",
                category="CONNECTOR",
                x=600,
                y=1800,
                pins=[
                    PinSpec("A4", "VBUS", "VIN", "POWER_OUT"),
                    PinSpec("A5", "CC1", "", "USB_CC"),  # Intentional bug: floating CC1!
                    PinSpec("B5", "CC2", "", "USB_CC"),  # Intentional bug: floating CC2!
                    PinSpec("A1", "GND", "GND", "GND"),
                ],
                attributes={"smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_u_reg1",
                designator="U_REG1",
                value="AMS1117-3.3",
                footprint="SOT-223",
                lcsc="C6186",
                category="LDO",
                x=1400,
                y=1800,
                pins=[
                    PinSpec("1", "GND", "GND", "GND"),
                    PinSpec("2", "VOUT", "+3V3", "POWER_OUT"),
                    PinSpec("3", "VIN", "VIN", "POWER_IN"),
                ],
                attributes={"max_vin_v": 15.0, "vout_v": 3.3, "rth_ja_cw": 62.0, "tj_max_c": 125.0,
                            "smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_c_in1",
                designator="C_IN1",
                value="10uF",
                footprint="C0805",
                lcsc="C99001",
                category="C",
                x=1150,
                y=2000,
                pins=[
                    PinSpec("1", "1", "VIN", "PASSIVE"),
                    PinSpec("2", "2", "GND", "PASSIVE"),
                ],
                # Intentional bug: 10V rated extended cap on VIN (fails when upgraded to 12V!)
                attributes={"rated_voltage_v": 10.0, "smt_library_type": "extended"},
            ),
            SchematicComponent(
                id="comp_u_mcu1",
                designator="U_MCU1",
                value="ESP32-C3-MINI-1",
                footprint="ESP32-C3-MINI-1",
                lcsc="C2934560",
                category="MCU",
                x=2200,
                y=1800,
                pins=[
                    PinSpec("1", "GND", "GND", "GND"),
                    PinSpec("2", "3V3", "+3V3", "POWER_IN"),
                    PinSpec("8", "CHIP_PU", "MCU_EN", "RESET"),
                ],
                attributes={"typ_current_ma": 330.0, "smt_library_type": "extended"},
            ),
            SchematicComponent(
                id="comp_c_dec1",
                designator="C_DEC1",
                value="100nF",
                footprint="C0603",
                lcsc="C14663",
                category="C",
                x=2000,
                y=2000,
                pins=[
                    PinSpec("1", "1", "+3V3", "PASSIVE"),
                    PinSpec("2", "2", "GND", "PASSIVE"),
                ],
                attributes={"rated_voltage_v": 50.0, "smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_r_en1",
                designator="R_EN1",
                value="10k",
                footprint="R0603",
                lcsc="C25804",
                category="R",
                x=2000,
                y=1500,
                pins=[
                    PinSpec("1", "1", "+3V3", "PASSIVE"),
                    PinSpec("2", "2", "MCU_EN", "PASSIVE"),
                ],
                attributes={"smt_library_type": "basic"},
            ),
        ],
        footprints=[
            PcbFootprint("fp_j_usb1", "J_USB1", "USB-C-SMD-16P", x_mm=6.0, y_mm=18.0, locked=True),
            PcbFootprint("fp_u_reg1", "U_REG1", "SOT-223", x_mm=18.0, y_mm=18.0, locked=False),
            PcbFootprint("fp_c_in1", "C_IN1", "C0805", x_mm=13.5, y_mm=21.0, locked=False),
            PcbFootprint("fp_u_mcu1", "U_MCU1", "ESP32-C3-MINI-1", x_mm=32.0, y_mm=18.0, locked=True),
            PcbFootprint("fp_c_dec1", "C_DEC1", "C0603", x_mm=29.8, y_mm=18.0, locked=False),
            PcbFootprint("fp_r_en1", "R_EN1", "R0603", x_mm=29.5, y_mm=14.5, locked=False),
        ],
        tracks=[
            # Intentional bug: 0.16mm trace carrying 600mA+ violates IPC-2152
            PcbTrack("trk_vin_main", net="VIN", width_mm=0.16, points=[(6.0, 18.0), (18.0, 18.0)],
                     expected_current_ma=650.0),
            PcbTrack("trk_3v3_main", net="+3V3", width_mm=0.45, points=[(18.0, 18.0), (32.0, 18.0)],
                     expected_current_ma=350.0),
        ],
    )
    return save_eprj3_project(proj, examples_dir / "case1_iot_power_12v_upgrade")


def build_case2_stm32_smt_cost_dfm(examples_dir: Path) -> Path:
    extended_specs = [
        ("R1", "10k", "R0603", "C880101", "R", "+3V3", "MCU_NRST", 27.0, 16.0, True),
        ("R2", "10k", "R0603", "C880102", "R", "+3V3", "BOOT0_PU", 27.0, 20.0, False),
        ("R3", "4.7k", "R0603", "C880103", "R", "+3V3", "STATUS_NET", 27.0, 24.0, False),
        ("R4", "1k", "R0603", "C880104", "R", "STATUS_NET", "GND", 27.0, 28.0, False),
        ("R5", "22R", "R0603", "C880105", "R", "USB_DP_MCU", "USB_DP_CON", 18.0, 20.0, False),
        ("C_DEC_MCU", "100nF", "C0603", "C880106", "C", "+3V3", "GND", 56.0, 39.0, False),  # 28.6mm from MCU!
        ("C2", "1uF", "C0603", "C880107", "C", "+3V3", "GND", 20.0, 26.0, False),
        ("C_BULK1", "10uF", "C0805", "C880108", "C", "+3V3", "GND", 15.0, 22.5, True),
    ]

    comps = [
        SchematicComponent(
            id="comp_j_pwr1",
            designator="J_PWR1",
            value="Header-2P-3.3V",
            footprint="HDR-2.54-2P",
            lcsc="C124375",
            category="CONNECTOR",
            x=500,
            y=1800,
            pins=[
                PinSpec("1", "VCC", "+3V3", "POWER_OUT"),
                PinSpec("2", "GND", "GND", "GND"),
            ],
            attributes={"smt_library_type": "basic"},
        ),
        SchematicComponent(
            id="comp_u1",
            designator="U1",
            value="STM32G070CBT6",
            footprint="LQFP-48",
            lcsc="C529331",
            category="MCU",
            x=2000,
            y=1800,
            pins=[
                PinSpec("1", "VDD", "+3V3", "POWER_IN"),
                PinSpec("2", "VSS", "GND", "GND"),
                PinSpec("7", "NRST", "MCU_NRST", "RESET"),
            ],
            attributes={"typ_current_ma": 45.0, "smt_library_type": "basic"},
        ),
    ]
    fps = [
        PcbFootprint("fp_j_pwr1", "J_PWR1", "HDR-2.54-2P", x_mm=7.0, y_mm=22.5, locked=True),
        PcbFootprint("fp_u1", "U1", "LQFP-48", x_mm=33.0, y_mm=22.5, locked=True),
    ]

    for idx, (des, val, fp_pkg, ext_lcsc, cat, n1, n2, xm, ym, silk_err) in enumerate(extended_specs):
        attrs = {"smt_library_type": "extended"}
        if cat == "C":
            attrs["rated_voltage_v"] = 25.0
        sch_x = 1100.0 + (idx % 4) * 250.0
        sch_y = 1500.0 + (idx // 4) * 280.0
        comps.append(
            SchematicComponent(
                id=f"comp_{des.lower()}",
                designator=des,
                value=val,
                footprint=fp_pkg,
                lcsc=ext_lcsc,
                category=cat,
                x=sch_x,
                y=sch_y,
                pins=[PinSpec("1", "1", n1, "PASSIVE"), PinSpec("2", "2", n2, "PASSIVE")],
                attributes=attrs,
            )
        )
        fps.append(
            PcbFootprint(
                id=f"fp_{des.lower()}",
                designator=des,
                footprint=fp_pkg,
                x_mm=xm,
                y_mm=ym,
                locked=False,
                silkscreen_pad_overlap=silk_err,
            )
        )

    proj = Eprj3Project(
        project_name="STM32G070_Control_Board",
        description="案例2：STM32G070工业控制板（含8种扩展库阻容多收¥160换料费、去耦电容距MCU达28.6mm、丝印压焊盘）",
        board=BoardOutline(width_mm=65.0, height_mm=45.0, copper_oz=1.0, layers=2),
        power_rails=[PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=250.0, source="J_PWR1")],
        components=comps,
        footprints=fps,
        tracks=[PcbTrack("trk_3v3_bus", net="+3V3", width_mm=0.40, points=[(7.0, 22.5), (33.0, 22.5)],
                         expected_current_ma=250.0)],
    )
    return save_eprj3_project(proj, examples_dir / "case2_stm32_smt_cost_dfm")


def build_case3_sensor_bus_eco(examples_dir: Path) -> Path:
    proj = Eprj3Project(
        project_name="RP2040_Sensor_Hub",
        description="案例3：RP2040数据采集板（待新增I2C温湿度传感器AHT20、补齐I2C上拉与RUN复位上拉、保留锁定接插件J1）",
        board=BoardOutline(width_mm=55.0, height_mm=40.0, copper_oz=1.0, layers=2),
        power_rails=[PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=200.0, source="J1")],
        components=[
            SchematicComponent(
                id="comp_j1",
                designator="J1",
                value="JST-SH-4P",
                footprint="JST-SH-4P-SMD",
                lcsc="C160404",
                category="CONNECTOR",
                x=600,
                y=1800,
                pins=[
                    PinSpec("1", "3V3", "+3V3", "POWER_OUT"),
                    PinSpec("2", "GND", "GND", "GND"),
                ],
                attributes={"smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_u1",
                designator="U1",
                value="RP2040",
                footprint="QFN-56",
                lcsc="C2040",
                category="MCU",
                x=1800,
                y=1800,
                pins=[
                    PinSpec("1", "IOVDD", "+3V3", "POWER_IN"),
                    PinSpec("57", "GND", "GND", "GND"),
                    PinSpec("6", "GPIO4_SDA", "", "I2C_SDA"),
                    PinSpec("7", "GPIO5_SCL", "", "I2C_SCL"),
                    PinSpec("26", "RUN", "", "RESET"),  # Floating reset pin!
                ],
                attributes={"typ_current_ma": 60.0, "smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_c1",
                designator="C1",
                value="100nF",
                footprint="C0603",
                lcsc="C14663",
                category="C",
                x=1600,
                y=2000,
                pins=[
                    PinSpec("1", "1", "+3V3", "PASSIVE"),
                    PinSpec("2", "2", "GND", "PASSIVE"),
                ],
                attributes={"rated_voltage_v": 50.0, "smt_library_type": "basic"},
            ),
        ],
        footprints=[
            PcbFootprint("fp_j1", "J1", "JST-SH-4P-SMD", x_mm=6.0, y_mm=20.0, locked=True),
            PcbFootprint("fp_u1", "U1", "QFN-56", x_mm=25.0, y_mm=20.0, locked=True),
            PcbFootprint("fp_c1", "C1", "C0603", x_mm=22.5, y_mm=20.0, locked=False),
        ],
        tracks=[PcbTrack("trk_3v3", net="+3V3", width_mm=0.35, points=[(6.0, 20.0), (25.0, 20.0)],
                         expected_current_ma=200.0)],
    )
    return save_eprj3_project(proj, examples_dir / "case3_sensor_bus_eco")


def build_case4_anomaly_safety_guard(examples_dir: Path) -> Path:
    """Note: the malformed-record tolerance fixture is appended by the test
    suite to a temporary copy, so every shipped example stays 0-error clean
    under the official format validate."""
    proj = Eprj3Project(
        project_name="Anomaly_Guardrail_TestBoard",
        description="案例4：异常与冲突约束安全护栏验收工程（含锁定接口J_USB1、天线禁布区与注入损坏记录行容错测试）",
        board=BoardOutline(
            width_mm=45.0,
            height_mm=32.0,
            keepouts=[KeepoutZone("RF_ANT_KEEPOUT", 35.0, 8.0, 44.5, 24.0)],
        ),
        power_rails=[PowerRail(net="+3V3", voltage_v=3.3, max_current_ma=200.0)],
        components=[
            SchematicComponent(
                id="comp_j_usb1",
                designator="J_USB1",
                value="USB-Type-C-16P",
                footprint="USB-C-SMD-16P",
                lcsc="C2765186",
                category="CONNECTOR",
                x=600,
                y=1800,
                pins=[
                    PinSpec("A4", "VBUS", "+3V3", "POWER_OUT"),
                    PinSpec("A1", "GND", "GND", "GND"),
                ],
                attributes={"smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_u1",
                designator="U1",
                value="ESP32-C3-MINI-1",
                footprint="ESP32-C3-MINI-1",
                lcsc="C2934560",
                category="MCU",
                x=1800,
                y=1800,
                pins=[
                    PinSpec("1", "GND", "GND", "GND"),
                    PinSpec("2", "3V3", "+3V3", "POWER_IN"),
                    PinSpec("8", "CHIP_PU", "EN_NET", "RESET"),
                ],
                attributes={"smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_r1",
                designator="R1",
                value="10k",
                footprint="R0603",
                lcsc="C25804",
                category="R",
                x=1600,
                y=1600,
                pins=[PinSpec("1", "1", "+3V3", "PASSIVE"), PinSpec("2", "2", "EN_NET", "PASSIVE")],
                attributes={"smt_library_type": "basic"},
            ),
            SchematicComponent(
                id="comp_c1",
                designator="C1",
                value="100nF",
                footprint="C0603",
                lcsc="C14663",
                category="C",
                x=1600,
                y=2000,
                pins=[PinSpec("1", "1", "+3V3", "PASSIVE"), PinSpec("2", "2", "GND", "PASSIVE")],
                attributes={"rated_voltage_v": 50.0, "smt_library_type": "basic"},
            ),
        ],
        footprints=[
            PcbFootprint("fp_j_usb1", "J_USB1", "USB-C-SMD-16P", x_mm=6.0, y_mm=16.0, locked=True),
            PcbFootprint("fp_u1", "U1", "ESP32-C3-MINI-1", x_mm=26.0, y_mm=16.0, locked=True),
            PcbFootprint("fp_r1", "R1", "R0603", x_mm=22.0, y_mm=14.0, locked=False),
            PcbFootprint("fp_c1", "C1", "C0603", x_mm=23.5, y_mm=16.0, locked=False),
        ],
    )
    return save_eprj3_project(proj, examples_dir / "case4_anomaly_safety_guard")


def build_all() -> None:
    examples_dir = Path(__file__).resolve().parent
    c1 = build_case1_iot_power_12v(examples_dir)
    c2 = build_case2_stm32_smt_cost_dfm(examples_dir)
    c3 = build_case3_sensor_bus_eco(examples_dir)
    c4 = build_case4_anomaly_safety_guard(examples_dir)
    print(f"Generated 4 runnable .eprj3 benchmark cases:\n  1. {c1}\n  2. {c2}\n  3. {c3}\n  4. {c4}")


if __name__ == "__main__":
    build_all()
