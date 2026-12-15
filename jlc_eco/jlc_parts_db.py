"""
JLCPCB / LCSC Authentic SMT Basic & Extended Parts Knowledge Base.

In JLCPCB SMT assembly:
- Basic Parts (基础库): ¥0 feeder loading fee (换料费免费)
- Extended Parts (扩展库): ~¥20 feeder loading fee per unique extended line item!
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


JLCPCB_EXTENDED_FEEDER_FEE_CNY = 20.0


@dataclass(frozen=True)
class JlcPartEntry:
    lcsc: str
    mpn: str
    category: str  # R, C, L, LDO, DCDC, MCU, SENSOR, CONNECTOR
    value: str
    footprint: str
    library_type: str  # "basic" or "extended"
    unit_price_cny: float
    description: str
    specs: Dict[str, Any]


# Authentic JLCPCB Basic & Extended Catalog Entries
JLC_PARTS_CATALOG: Dict[str, JlcPartEntry] = {
    # --- Resistors (0603 Basic Library) ---
    "C25804": JlcPartEntry(
        lcsc="C25804",
        mpn="0603WAF1002T5E",
        category="R",
        value="10k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="10kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic)",
        specs={"resistance_ohm": 10000, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C25900": JlcPartEntry(
        lcsc="C25900",
        mpn="0603WAF4701T5E",
        category="R",
        value="4.7k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="4.7kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic, I2C Pull-up)",
        specs={"resistance_ohm": 4700, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C25905": JlcPartEntry(
        lcsc="C25905",
        mpn="0603WAF5101T5E",
        category="R",
        value="5.1k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="5.1kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic, USB Type-C CC Rd)",
        specs={"resistance_ohm": 5100, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C21190": JlcPartEntry(
        lcsc="C21190",
        mpn="0603WAF1001T5E",
        category="R",
        value="1k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="1kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic)",
        specs={"resistance_ohm": 1000, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C25879": JlcPartEntry(
        lcsc="C25879",
        mpn="0603WAF220JT5E",
        category="R",
        value="22R",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="22Ω ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic, USB D+/D- Series)",
        specs={"resistance_ohm": 22, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C23186": JlcPartEntry(
        lcsc="C23186",
        mpn="0603WAF4702T5E",
        category="R",
        value="47k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="47kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic)",
        specs={"resistance_ohm": 47000, "power_w": 0.1, "tolerance": "1%"},
    ),
    "C25803": JlcPartEntry(
        lcsc="C25803",
        mpn="0603WAF1502T5E",
        category="R",
        value="15k",
        footprint="R0603",
        library_type="basic",
        unit_price_cny=0.006,
        description="15kΩ ±1% 1/10W 0603 Chip Resistor (JLCPCB Basic)",
        specs={"resistance_ohm": 15000, "power_w": 0.1, "tolerance": "1%"},
    ),
    # --- Capacitors (0603 / 0805 Basic Library) ---
    "C14663": JlcPartEntry(
        lcsc="C14663",
        mpn="CC0603KRX7R9BB104",
        category="C",
        value="100nF",
        footprint="C0603",
        library_type="basic",
        unit_price_cny=0.012,
        description="100nF 50V X7R ±10% 0603 MLCC (JLCPCB Basic)",
        specs={"capacitance_uf": 0.1, "rated_voltage_v": 50.0, "dielectric": "X7R"},
    ),
    "C15849": JlcPartEntry(
        lcsc="C15849",
        mpn="CL10A105KB8NNNC",
        category="C",
        value="1uF",
        footprint="C0603",
        library_type="basic",
        unit_price_cny=0.018,
        description="1uF 50V X5R ±10% 0603 MLCC (JLCPCB Basic)",
        specs={"capacitance_uf": 1.0, "rated_voltage_v": 50.0, "dielectric": "X5R"},
    ),
    "C19702": JlcPartEntry(
        lcsc="C19702",
        mpn="CL10A106MA8NRNC",
        category="C",
        value="10uF",
        footprint="C0603",
        library_type="basic",
        unit_price_cny=0.045,
        description="10uF 25V X5R ±20% 0603 MLCC (JLCPCB Basic, 25V High-Margin)",
        specs={"capacitance_uf": 10.0, "rated_voltage_v": 25.0, "dielectric": "X5R"},
    ),
    "C15850": JlcPartEntry(
        lcsc="C15850",
        mpn="CL21A106KAYNNNE",
        category="C",
        value="10uF",
        footprint="C0805",
        library_type="basic",
        unit_price_cny=0.055,
        description="10uF 25V X5R ±10% 0805 MLCC (JLCPCB Basic, 25V High-Margin)",
        specs={"capacitance_uf": 10.0, "rated_voltage_v": 25.0, "dielectric": "X5R"},
    ),
    "C45783": JlcPartEntry(
        lcsc="C45783",
        mpn="CL21A226MAQNNNE",
        category="C",
        value="22uF",
        footprint="C0805",
        library_type="basic",
        unit_price_cny=0.095,
        description="22uF 25V X5R ±20% 0805 MLCC (JLCPCB Basic)",
        specs={"capacitance_uf": 22.0, "rated_voltage_v": 25.0, "dielectric": "X5R"},
    ),
    # --- Power Regulators & Inductors ---
    "C6186": JlcPartEntry(
        lcsc="C6186",
        mpn="AMS1117-3.3",
        category="LDO",
        value="AMS1117-3.3",
        footprint="SOT-223",
        library_type="basic",
        unit_price_cny=0.28,
        description="1A Low Dropout Linear Regulator 3.3V, Max Vin 15V, SOT-223 (JLCPCB Basic)",
        specs={"max_vin_v": 15.0, "vout_v": 3.3, "max_iout_ma": 1000.0, "rth_ja_cw": 62.0, "tj_max_c": 125.0},
    ),
    "C78989": JlcPartEntry(
        lcsc="C78989",
        mpn="SY8113BADC",
        category="DCDC",
        value="SY8113BADC-3.3V-Buck",
        footprint="SOT-23-6",
        library_type="basic",
        unit_price_cny=0.49,
        description="18V/3A 500kHz Synchronous Step-Down DC-DC Regulator, η≈92% (JLCPCB Basic)",
        specs={"max_vin_v": 18.0, "vout_v": 3.3, "max_iout_ma": 3000.0, "efficiency": 0.92, "rth_ja_cw": 85.0, "tj_max_c": 125.0},
    ),
    "C14289": JlcPartEntry(
        lcsc="C14289",
        mpn="HT7533-1",
        category="LDO",
        value="HT7533-1",
        footprint="SOT-89-3",
        library_type="basic",
        unit_price_cny=0.36,
        description="24V Max Input 100mA Ultra-Low Quiescent 3.3V LDO, SOT-89",
        specs={"max_vin_v": 24.0, "vout_v": 3.3, "max_iout_ma": 100.0, "rth_ja_cw": 90.0, "tj_max_c": 125.0},
    ),
    # --- MCUs, Sensors & Connectors ---
    "C2934560": JlcPartEntry(
        lcsc="C2934560",
        mpn="ESP32-C3-MINI-1-N4",
        category="MCU",
        value="ESP32-C3-MINI-1",
        footprint="ESP32-C3-MINI-1",
        library_type="extended",
        unit_price_cny=9.80,
        description="Espressif RISC-V Wi-Fi + BLE5.0 Module 4MB Flash",
        specs={"vdd_min_v": 3.0, "vdd_max_v": 3.6, "typ_current_ma": 320.0},
    ),
    "C529331": JlcPartEntry(
        lcsc="C529331",
        mpn="STM32G070CBT6",
        category="MCU",
        value="STM32G070CBT6",
        footprint="LQFP-48",
        library_type="basic",
        unit_price_cny=5.20,
        description="ST Arm Cortex-M0+ 64MHz 128KB Flash MCU LQFP-48 (JLCPCB Basic)",
        specs={"vdd_min_v": 2.0, "vdd_max_v": 3.6, "typ_current_ma": 45.0},
    ),
    "C2040": JlcPartEntry(
        lcsc="C2040",
        mpn="RP2040",
        category="MCU",
        value="RP2040",
        footprint="QFN-56",
        library_type="basic",
        unit_price_cny=4.30,
        description="Raspberry Pi Dual Cortex-M0+ 133MHz MCU QFN-56 (JLCPCB Basic)",
        specs={"vdd_min_v": 3.0, "vdd_max_v": 3.6, "typ_current_ma": 60.0},
    ),
    "C2757859": JlcPartEntry(
        lcsc="C2757859",
        mpn="AHT20",
        category="SENSOR",
        value="AHT20",
        footprint="SMD-6P-3.0x3.0",
        library_type="extended",
        unit_price_cny=2.15,
        description="Aosong AHT20 Digital I2C Temperature & Humidity Sensor (2.0V-5.5V)",
        specs={"interface": "I2C", "i2c_addr": "0x38", "vdd_min_v": 2.0, "vdd_max_v": 5.5},
    ),
    "C2765186": JlcPartEntry(
        lcsc="C2765186",
        mpn="TYPE-C-31-M-12",
        category="CONNECTOR",
        value="USB-Type-C-16P",
        footprint="USB-C-SMD-16P",
        library_type="basic",
        unit_price_cny=0.45,
        description="16-Pin USB 2.0 Type-C Female Receptacle (JLCPCB Basic)",
        specs={"max_voltage_v": 20.0, "max_current_a": 3.0},
    ),
}


def lookup_jlc_part(lcsc_code: str) -> Optional[JlcPartEntry]:
    if not lcsc_code:
        return None
    return JLC_PARTS_CATALOG.get(lcsc_code.strip().upper())


def recommend_basic_alternative(
    category: str,
    value: str,
    footprint: str,
    min_voltage_v: float = 0.0,
) -> Optional[JlcPartEntry]:
    """
    Match a non-basic (extended/missing LCSC) passive component to an exact
    JLCPCB SMT Basic Library equivalent (saving ¥20 feeder fee per unique part).
    """
    norm_val = value.strip().lower().replace("ω", "").replace("ohm", "").replace(" ", "")
    norm_fp = footprint.strip().upper()

    candidates: List[JlcPartEntry] = []
    for entry in JLC_PARTS_CATALOG.values():
        if entry.library_type != "basic":
            continue
        if entry.category.upper() != category.upper():
            continue
        entry_val = entry.value.strip().lower().replace("ω", "").replace(" ", "")
        if entry_val != norm_val:
            continue
        # Match package size (0603 / 0805 / SOT-223 etc.)
        pkg_size = next((sz for sz in ("0402", "0603", "0805", "1206") if sz in norm_fp), "")
        if pkg_size and pkg_size not in entry.footprint.upper():
            continue
        rated_v = float(entry.specs.get("rated_voltage_v", 999.0))
        if rated_v < min_voltage_v:
            continue
        candidates.append(entry)

    # If min_voltage_v upgraded package (e.g. 10uF 6.3V 0603 -> 10uF 25V 0603/0805)
    if not candidates and category.upper() == "C":
        for entry in JLC_PARTS_CATALOG.values():
            if entry.library_type == "basic" and entry.category == "C":
                if entry.value.strip().lower() == norm_val and float(entry.specs.get("rated_voltage_v", 0)) >= min_voltage_v:
                    candidates.append(entry)

    return candidates[0] if candidates else None
