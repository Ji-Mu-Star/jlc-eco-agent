"""
JLCPCB / LCSC Authentic SMT Basic & Extended Parts Knowledge Base (60+ high-frequency parts).

In JLCPCB SMT assembly:
- Basic Parts (基础库): ¥0 feeder loading fee (换料费免费)
- Extended Parts (扩展库): ~¥20 feeder loading fee per unique extended line item!
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


JLCPCB_EXTENDED_FEEDER_FEE_CNY = 20.0


@dataclass(frozen=True)
class JlcPartEntry:
    lcsc: str
    mpn: str
    category: str  # R, C, L, D, Q, LED, LDO, DCDC, MCU, SENSOR, CONNECTOR, IC
    value: str
    footprint: str
    library_type: str  # "basic" or "extended"
    unit_price_cny: float
    description: str
    specs: Dict[str, Any]


def normalize_passive_value(category: str, value: str) -> str:
    """Normalize hardware passive notations (e.g. 4k7 -> 4.7k, 0.1uF -> 100nF, 10kΩ -> 10k)."""
    s = (value or "").strip().lower()
    s = s.replace("ω", "").replace("ohm", "").replace(" ", "").replace("μ", "u")
    cat = (category or "").upper()

    if cat == "R":
        # 4k7 -> 4.7k, 5k1 -> 5.1k, 2r2 -> 2.2r
        m = re.match(r"^(\d+)([rkm])(\d+)$", s)
        if m:
            s = f"{m.group(1)}.{m.group(3)}{m.group(2)}"
        if s.isdigit():
            s = f"{s}r"
        return s

    if cat == "C":
        if s in ("0.1uf", "0.1u", "100nf", "100n", "104"):
            return "100nf"
        if s in ("0.01uf", "0.01u", "10nf", "10n", "103"):
            return "10nf"
        if s in ("0.001uf", "1nf", "1n", "1000pf", "102"):
            return "1nf"
        if s in ("1uf", "1u", "105"):
            return "1uf"
        if s in ("4.7uf", "4u7", "475"):
            return "4.7uf"
        if s in ("10uf", "10u", "106"):
            return "10uf"
        if s in ("22uf", "22u", "226"):
            return "22uf"
        if s in ("22pf", "22p"):
            return "22pf"
        if s in ("100pf", "100p"):
            return "100pf"
        return s

    return s


# Authentic JLCPCB Basic & High-Frequency Catalog Entries
JLC_PARTS_CATALOG: Dict[str, JlcPartEntry] = {
    # --- 0603 Resistors (JLCPCB Basic Library) ---
    "C21189": JlcPartEntry("C21189", "0603WAF0000T5E", "R", "0R", "R0603", "basic", 0.005, "0Ω Jumper 0603 (JLCPCB Basic)", {"resistance_ohm": 0, "power_w": 0.1}),
    "C25879": JlcPartEntry("C25879", "0603WAF220JT5E", "R", "22R", "R0603", "basic", 0.006, "22Ω ±1% 0603 USB Series Resistor (JLCPCB Basic)", {"resistance_ohm": 22, "power_w": 0.1}),
    "C22775": JlcPartEntry("C22775", "0603WAF1000T5E", "R", "100R", "R0603", "basic", 0.006, "100Ω ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 100, "power_w": 0.1}),
    "C22962": JlcPartEntry("C22962", "0603WAF2200T5E", "R", "220R", "R0603", "basic", 0.006, "220Ω ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 220, "power_w": 0.1}),
    "C23138": JlcPartEntry("C23138", "0603WAF3300T5E", "R", "330R", "R0603", "basic", 0.006, "330Ω ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 330, "power_w": 0.1}),
    "C23179": JlcPartEntry("C23179", "0603WAF4700T5E", "R", "470R", "R0603", "basic", 0.006, "470Ω ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 470, "power_w": 0.1}),
    "C21190": JlcPartEntry("C21190", "0603WAF1001T5E", "R", "1k", "R0603", "basic", 0.006, "1kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 1000, "power_w": 0.1}),
    "C4190": JlcPartEntry("C4190", "0603WAF2201T5E", "R", "2.2k", "R0603", "basic", 0.006, "2.2kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 2200, "power_w": 0.1}),
    "C22978": JlcPartEntry("C22978", "0603WAF3301T5E", "R", "3.3k", "R0603", "basic", 0.006, "3.3kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 3300, "power_w": 0.1}),
    "C25900": JlcPartEntry("C25900", "0603WAF4701T5E", "R", "4.7k", "R0603", "basic", 0.006, "4.7kΩ ±1% 0603 I2C Pull-up Resistor (JLCPCB Basic)", {"resistance_ohm": 4700, "power_w": 0.1}),
    "C25905": JlcPartEntry("C25905", "0603WAF5101T5E", "R", "5.1k", "R0603", "basic", 0.006, "5.1kΩ ±1% 0603 USB Type-C CC Rd Resistor (JLCPCB Basic)", {"resistance_ohm": 5100, "power_w": 0.1}),
    "C25804": JlcPartEntry("C25804", "0603WAF1002T5E", "R", "10k", "R0603", "basic", 0.006, "10kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 10000, "power_w": 0.1}),
    "C4184": JlcPartEntry("C4184", "0603WAF2002T5E", "R", "20k", "R0603", "basic", 0.006, "20kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 20000, "power_w": 0.1}),
    "C31850": JlcPartEntry("C31850", "0603WAF2202T5E", "R", "22k", "R0603", "basic", 0.006, "22kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 22000, "power_w": 0.1}),
    "C23186": JlcPartEntry("C23186", "0603WAF4702T5E", "R", "47k", "R0603", "basic", 0.006, "47kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 47000, "power_w": 0.1}),
    "C25803": JlcPartEntry("C25803", "0603WAF1003T5E", "R", "100k", "R0603", "basic", 0.006, "100kΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 100000, "power_w": 0.1}),
    "C22935": JlcPartEntry("C22935", "0603WAF1004T5E", "R", "1M", "R0603", "basic", 0.006, "1MΩ ±1% 0603 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 1000000, "power_w": 0.1}),

    # --- 0402 Resistors (JLCPCB Basic Library) ---
    "C17168": JlcPartEntry("C17168", "0402WGF0000TCE", "R", "0R", "R0402", "basic", 0.004, "0Ω Jumper 0402 (JLCPCB Basic)", {"resistance_ohm": 0, "power_w": 0.0625}),
    "C25092": JlcPartEntry("C25092", "0402WGF220JTCE", "R", "22R", "R0402", "basic", 0.005, "22Ω ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 22, "power_w": 0.0625}),
    "C25076": JlcPartEntry("C25076", "0402WGF1000TCE", "R", "100R", "R0402", "basic", 0.005, "100Ω ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 100, "power_w": 0.0625}),
    "C11702": JlcPartEntry("C11702", "0402WGF1001TCE", "R", "1k", "R0402", "basic", 0.005, "1kΩ ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 1000, "power_w": 0.0625}),
    "C25794": JlcPartEntry("C25794", "0402WGF4701TCE", "R", "4.7k", "R0402", "basic", 0.005, "4.7kΩ ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 4700, "power_w": 0.0625}),
    "C25744": JlcPartEntry("C25744", "0402WGF1002TCE", "R", "10k", "R0402", "basic", 0.005, "10kΩ ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 10000, "power_w": 0.0625}),
    "C25741": JlcPartEntry("C25741", "0402WGF1003TCE", "R", "100k", "R0402", "basic", 0.005, "100kΩ ±1% 0402 Chip Resistor (JLCPCB Basic)", {"resistance_ohm": 100000, "power_w": 0.0625}),

    # --- 0402 Capacitors (JLCPCB Basic Library) ---
    "C1555": JlcPartEntry("C1555", "CL05C220JB5NNNC", "C", "22pF", "C0402", "basic", 0.008, "22pF 50V C0G 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.000022, "rated_voltage_v": 50.0}),
    "C1546": JlcPartEntry("C1546", "CL05C101JB5NNNC", "C", "100pF", "C0402", "basic", 0.008, "100pF 50V C0G 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.0001, "rated_voltage_v": 50.0}),
    "C1523": JlcPartEntry("C1523", "CL05B102KB5NNNC", "C", "1nF", "C0402", "basic", 0.008, "1nF 50V X7R 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.001, "rated_voltage_v": 50.0}),
    "C15195": JlcPartEntry("C15195", "CL05B103KB5NNNC", "C", "10nF", "C0402", "basic", 0.008, "10nF 50V X7R 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.01, "rated_voltage_v": 50.0}),
    "C1525": JlcPartEntry("C1525", "CL05B104KO5NNNC", "C", "100nF", "C0402", "basic", 0.009, "100nF 16V X7R 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.1, "rated_voltage_v": 16.0}),
    "C52923": JlcPartEntry("C52923", "CL05A105KA5NQNC", "C", "1uF", "C0402", "basic", 0.014, "1uF 25V X5R 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 1.0, "rated_voltage_v": 25.0}),
    "C15525": JlcPartEntry("C15525", "CL05A106MP5NUNC", "C", "10uF", "C0402", "basic", 0.032, "10uF 10V X5R 0402 MLCC (JLCPCB Basic)", {"capacitance_uf": 10.0, "rated_voltage_v": 10.0}),

    # --- 0603 Capacitors (JLCPCB Basic Library) ---
    "C1653": JlcPartEntry("C1653", "CL10C220JB8NNNC", "C", "22pF", "C0603", "basic", 0.010, "22pF 50V C0G 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.000022, "rated_voltage_v": 50.0}),
    "C14858": JlcPartEntry("C14858", "CC0603JRNPO9BN101", "C", "100pF", "C0603", "basic", 0.010, "100pF 50V C0G 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.0001, "rated_voltage_v": 50.0}),
    "C1588": JlcPartEntry("C1588", "CL10B102KB8NNNC", "C", "1nF", "C0603", "basic", 0.010, "1nF 50V X7R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.001, "rated_voltage_v": 50.0}),
    "C57112": JlcPartEntry("C57112", "CL10B103KB8NNNC", "C", "10nF", "C0603", "basic", 0.010, "10nF 50V X7R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.01, "rated_voltage_v": 50.0}),
    "C14663": JlcPartEntry("C14663", "CC0603KRX7R9BB104", "C", "100nF", "C0603", "basic", 0.012, "100nF 50V X7R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.1, "rated_voltage_v": 50.0}),
    "C15849": JlcPartEntry("C15849", "CL10A105KB8NNNC", "C", "1uF", "C0603", "basic", 0.018, "1uF 50V X5R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 1.0, "rated_voltage_v": 50.0}),
    "C19666": JlcPartEntry("C19666", "CL10A475KO8NNNC", "C", "4.7uF", "C0603", "basic", 0.028, "4.7uF 16V X5R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 4.7, "rated_voltage_v": 16.0}),
    "C19702": JlcPartEntry("C19702", "CL10A106MA8NRNC", "C", "10uF", "C0603", "basic", 0.045, "10uF 25V X5R 0603 MLCC (JLCPCB Basic)", {"capacitance_uf": 10.0, "rated_voltage_v": 25.0}),

    # --- 0805 Capacitors (JLCPCB Basic Library) ---
    "C49678": JlcPartEntry("C49678", "CL21B104KBCNNNC", "C", "100nF", "C0805", "basic", 0.016, "100nF 50V X7R 0805 MLCC (JLCPCB Basic)", {"capacitance_uf": 0.1, "rated_voltage_v": 50.0}),
    "C28323": JlcPartEntry("C28323", "CL21B105KBFNNNE", "C", "1uF", "C0805", "basic", 0.025, "1uF 50V X7R 0805 MLCC (JLCPCB Basic)", {"capacitance_uf": 1.0, "rated_voltage_v": 50.0}),
    "C1779": JlcPartEntry("C1779", "CL21A475KAQNNNE", "C", "4.7uF", "C0805", "basic", 0.038, "4.7uF 25V X5R 0805 MLCC (JLCPCB Basic)", {"capacitance_uf": 4.7, "rated_voltage_v": 25.0}),
    "C15850": JlcPartEntry("C15850", "CL21A106KAYNNNE", "C", "10uF", "C0805", "basic", 0.055, "10uF 25V X5R 0805 MLCC (JLCPCB Basic, 25V High-Margin)", {"capacitance_uf": 10.0, "rated_voltage_v": 25.0}),
    "C45783": JlcPartEntry("C45783", "CL21A226MAQNNNE", "C", "22uF", "C0805", "basic", 0.095, "22uF 25V X5R 0805 MLCC (JLCPCB Basic)", {"capacitance_uf": 22.0, "rated_voltage_v": 25.0}),

    # --- Diodes, LEDs & Transistors (JLCPCB Basic Library) ---
    "C2128": JlcPartEntry("C2128", "1N4148WS", "D", "1N4148WS", "SOD-323", "basic", 0.04, "100V 150mA Switching Diode SOD-323 (JLCPCB Basic)", {"vr_max_v": 100.0}),
    "C2480": JlcPartEntry("C2480", "SS14", "D", "SS14", "SMA", "basic", 0.07, "40V 1A Schottky Diode SMA (JLCPCB Basic)", {"vr_max_v": 40.0, "if_max_a": 1.0}),
    "C8678": JlcPartEntry("C8678", "SS34", "D", "SS34", "SMA", "basic", 0.11, "40V 3A Schottky Diode SMA (JLCPCB Basic)", {"vr_max_v": 40.0, "if_max_a": 3.0}),
    "C8598": JlcPartEntry("C8598", "B5819W", "D", "B5819W", "SOD-123", "basic", 0.07, "40V 1A Schottky Diode SOD-123 (JLCPCB Basic)", {"vr_max_v": 40.0, "if_max_a": 1.0}),
    "C20917": JlcPartEntry("C20917", "AO3400A", "Q", "AO3400A", "SOT-23", "basic", 0.14, "30V 5.7A N-Channel MOSFET SOT-23 (JLCPCB Basic)", {"vds_max_v": 30.0}),
    "C15127": JlcPartEntry("C15127", "AO3401A", "Q", "AO3401A", "SOT-23", "basic", 0.16, "-30V -4A P-Channel MOSFET SOT-23 (JLCPCB Basic)", {"vds_max_v": 30.0}),
    "C8545": JlcPartEntry("C8545", "2N7002", "Q", "2N7002", "SOT-23", "basic", 0.07, "60V 115mA N-Channel MOSFET SOT-23 (JLCPCB Basic)", {"vds_max_v": 60.0}),
    "C2146": JlcPartEntry("C2146", "S8050", "Q", "S8050", "SOT-23", "basic", 0.05, "25V 500mA NPN BJT SOT-23 (JLCPCB Basic)", {"vceo_v": 25.0}),
    "C2145": JlcPartEntry("C2145", "S8550", "Q", "S8550", "SOT-23", "basic", 0.05, "-25V -500mA PNP BJT SOT-23 (JLCPCB Basic)", {"vceo_v": 25.0}),
    "C2286": JlcPartEntry("C2286", "KT-0603R", "LED", "LED-Red", "LED0603", "basic", 0.03, "Red 0603 Indicator LED (JLCPCB Basic)", {"vf_v": 2.0}),
    "C72043": JlcPartEntry("C72043", "19-217/GHC-YR1S2/3T", "LED", "LED-Green", "LED0603", "basic", 0.04, "Emerald Green 0603 LED (JLCPCB Basic)", {"vf_v": 2.8}),
    "C72041": JlcPartEntry("C72041", "19-217/BHC-ZL1M2RY/3T", "LED", "LED-Blue", "LED0603", "basic", 0.04, "Blue 0603 LED (JLCPCB Basic)", {"vf_v": 2.9}),

    # --- Power Regulators, Timers & Utility ICs (JLCPCB Basic Library) ---
    "C6186": JlcPartEntry("C6186", "AMS1117-3.3", "LDO", "AMS1117-3.3", "SOT-223", "basic", 0.28, "1A LDO 3.3V, Max Vin 15V, SOT-223 (JLCPCB Basic)", {"max_vin_v": 15.0, "vout_v": 3.3, "max_iout_ma": 1000.0, "rth_ja_cw": 62.0, "tj_max_c": 125.0}),
    "C6187": JlcPartEntry("C6187", "AMS1117-5.0", "LDO", "AMS1117-5.0", "SOT-223", "basic", 0.28, "1A LDO 5.0V, Max Vin 15V, SOT-223 (JLCPCB Basic)", {"max_vin_v": 15.0, "vout_v": 5.0, "max_iout_ma": 1000.0, "rth_ja_cw": 62.0, "tj_max_c": 125.0}),
    "C82942": JlcPartEntry("C82942", "ME6211C33M5G-N", "LDO", "ME6211-3.3", "SOT-23-5", "basic", 0.22, "500mA Low-Dropout 3.3V LDO, Max Vin 6V (JLCPCB Basic)", {"max_vin_v": 6.0, "vout_v": 3.3, "max_iout_ma": 500.0, "rth_ja_cw": 180.0, "tj_max_c": 125.0}),
    "C78989": JlcPartEntry("C78989", "SY8113BADC", "DCDC", "SY8113BADC-3.3V-Buck", "SOT-23-6", "basic", 0.49, "18V/3A 500kHz Sync Step-Down Buck, η≈92% (JLCPCB Basic)", {"max_vin_v": 18.0, "vout_v": 3.3, "max_iout_ma": 3000.0, "efficiency": 0.92, "rth_ja_cw": 85.0, "tj_max_c": 125.0}),
    "C14289": JlcPartEntry("C14289", "HT7533-1", "LDO", "HT7533-1", "SOT-89-3", "basic", 0.36, "24V Max Input 100mA Ultra-Low Iq 3.3V LDO (JLCPCB Basic)", {"max_vin_v": 24.0, "vout_v": 3.3, "max_iout_ma": 100.0, "rth_ja_cw": 90.0, "tj_max_c": 125.0}),
    "C46749": JlcPartEntry("C46749", "NE555DR", "IC", "NE555", "SOIC-8", "basic", 0.32, "Precision Single Timer IC SOIC-8 (JLCPCB Basic)", {"vdd_min_v": 4.5, "vdd_max_v": 16.0}),
    "C7950": JlcPartEntry("C7950", "LM358DR", "IC", "LM358", "SOIC-8", "basic", 0.25, "Dual General-Purpose Op-Amp SOIC-8 (JLCPCB Basic)", {"vdd_min_v": 3.0, "vdd_max_v": 32.0}),
    "C16581": JlcPartEntry("C16581", "TP4056", "IC", "TP4056", "SOP-8-EP", "basic", 0.42, "1A Standalone Linear Li-Ion Battery Charger (JLCPCB Basic)", {"max_vin_v": 8.0}),
    "C84681": JlcPartEntry("C84681", "CH340C", "IC", "CH340C", "SOP-16", "basic", 1.85, "USB-to-UART Bridge with Built-in Crystal (JLCPCB Basic)", {"vdd_min_v": 3.3, "vdd_max_v": 5.5}),

    # --- MCUs, Sensors & Connectors ---
    "C2934560": JlcPartEntry("C2934560", "ESP32-C3-MINI-1-N4", "MCU", "ESP32-C3-MINI-1", "ESP32-C3-MINI-1", "extended", 9.80, "Espressif RISC-V Wi-Fi + BLE5.0 Module 4MB Flash", {"vdd_min_v": 3.0, "vdd_max_v": 3.6, "typ_current_ma": 320.0}),
    "C529331": JlcPartEntry("C529331", "STM32G070CBT6", "MCU", "STM32G070CBT6", "LQFP-48", "basic", 5.20, "ST Arm Cortex-M0+ 64MHz 128KB Flash MCU (JLCPCB Basic)", {"vdd_min_v": 2.0, "vdd_max_v": 3.6, "typ_current_ma": 45.0}),
    "C8734": JlcPartEntry("C8734", "STM32F103C8T6", "MCU", "STM32F103C8T6", "LQFP-48", "basic", 6.80, "ST Arm Cortex-M3 72MHz 64KB Flash MCU (JLCPCB Basic)", {"vdd_min_v": 2.0, "vdd_max_v": 3.6, "typ_current_ma": 50.0}),
    "C2040": JlcPartEntry("C2040", "RP2040", "MCU", "RP2040", "QFN-56", "basic", 4.30, "Raspberry Pi Dual Cortex-M0+ 133MHz MCU (JLCPCB Basic)", {"vdd_min_v": 3.0, "vdd_max_v": 3.6, "typ_current_ma": 60.0}),
    "C2757859": JlcPartEntry("C2757859", "AHT20", "SENSOR", "AHT20", "SMD-6P-3.0x3.0", "extended", 2.15, "Aosong AHT20 Digital I2C Temperature & Humidity Sensor", {"interface": "I2C", "i2c_addr": "0x38", "vdd_min_v": 2.0, "vdd_max_v": 5.5}),
    "C2765186": JlcPartEntry("C2765186", "TYPE-C-31-M-12", "CONNECTOR", "USB-Type-C-16P", "USB-C-SMD-16P", "basic", 0.45, "16-Pin USB 2.0 Type-C Female Receptacle (JLCPCB Basic)", {"max_voltage_v": 20.0, "max_current_a": 3.0}),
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
    norm_val = normalize_passive_value(category, value)
    norm_fp = (footprint or "").strip().upper()

    candidates: List[JlcPartEntry] = []
    for entry in JLC_PARTS_CATALOG.values():
        if entry.library_type != "basic":
            continue
        if entry.category.upper() != category.upper():
            continue
        entry_val = normalize_passive_value(entry.category, entry.value)
        if entry_val != norm_val:
            continue
        pkg_size = next((sz for sz in ("0402", "0603", "0805", "1206") if sz in norm_fp), "")
        if pkg_size and pkg_size not in entry.footprint.upper():
            continue
        rated_v = float(entry.specs.get("rated_voltage_v", 999.0))
        if rated_v < min_voltage_v:
            continue
        candidates.append(entry)

    # Fallback: if voltage upgrade requires a slightly larger package (e.g. 10uF 0603 -> 0805 25V)
    if not candidates and category.upper() == "C":
        for entry in JLC_PARTS_CATALOG.values():
            if entry.library_type == "basic" and entry.category == "C":
                if normalize_passive_value("C", entry.value) == norm_val and float(entry.specs.get("rated_voltage_v", 0)) >= min_voltage_v:
                    candidates.append(entry)

    return candidates[0] if candidates else None
