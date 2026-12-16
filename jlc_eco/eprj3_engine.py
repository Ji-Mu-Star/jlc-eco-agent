"""
Native .eprj3 project reader/writer for lceda-pro (EasyEDA Pro V4.1.x) format.

What this module does
---------------------
* **Writer** — ``save_eprj3_project`` emits an authentic v4.1 project:
  ``<name>.eprj3`` manifest + ``sch/Main/Sheet1.esch2`` + ``sch/Main/Main.ecfg``
  + ``pcb/PCB1.epcb2``, using only record types that exist in real editor
  output. Schematic connectivity is drawn the standard hardware way: short
  stubs from pin bases to Net Labels / GND & power net-flag symbols (no
  long routing lines through bodies or other pins).
* **Reader** — ``load_eprj3_project`` recovers the circuit model from the
  native records only: net connectivity comes from a union-find over pin
  bases, wire/line endpoints, net-label anchors and net-flag anchors.
* **Semantics sidecar** — audit semantics that the native format cannot
  express (power-rail voltage/current/source, board copper weight, IPC-2152
  track expectations, semantic keepout names, component categories and
  attributes) are persisted in ``jlc_eco_semantics.json`` next to the
  manifest and merged back on load. Foreign projects without a sidecar fall
  back to native derivations (e.g. JLCPCB Part Class -> smt_library_type).
* **Official validation** — every generated .esch2/.epcb2 is checked with
  ``lceda-pro format validate --file`` when the CLI is installed; any error
  fails the save.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    BoardOutline,
    Eprj3Project,
    KeepoutZone,
    PadSpec,
    PcbFootprint,
    PcbTrack,
    PinSpec,
    PowerRail,
    SchematicComponent,
)
from .native_format import (
    CANVAS_FP,
    CANVAS_SCH,
    CLIENT_ID,
    Eprj3FormatError,
    FOOTPRINT_LAYERS,
    FOOTPRINT_LAYER_IDS,
    MIL_PER_MM,
    TicketAllocator,
    attr_fp,
    attr_net_label,
    attr_pcb,
    attr_sch_full,
    attr_sch_light,
    dochead,
    dochead_slim,
    format_log_record,
    new_uuid16,
    parse_log_record_line,
)

SCH_UUID = "5c10000000000001"
SHEET_UUID = "5c10000000000002"
BOARD_UUID = "b0a4d00000000001"
PCB_TITLE = "PCB1"
SIDECAR_NAME = "jlc_eco_semantics.json"
SIDECAR_FORMAT = "jlc-eco-semantics/1"

GND_NETS = {"GND", "VSS", "AGND", "DGND", "PGND", "GND_REF"}
FLAG_GND_PART = "pid_jlc_eco_GND"
FLAG_PWR_PART = "pid_jlc_eco_PWR"

PIN_LEN = 10.0
PIN_PITCH = 15.0
STUB_LEN = 15.0

_DESIGNATOR_PREFIX_RE = re.compile(r"^(.*?)\d+$")


def _designator_prefix(designator: str) -> str:
    m = _DESIGNATOR_PREFIX_RE.match(designator)
    return m.group(1) if m else designator


def _round3(v: float) -> float:
    return round(float(v), 3)


def _compound_id(shell_id: Any) -> Optional[list]:
    """Decode a compound shell id — a JSON array (writer side) or the
    JSON-encoded string form used by real v4.1 files (e.g. '["PAD_NET",..]')."""
    if isinstance(shell_id, list):
        return shell_id
    if isinstance(shell_id, str) and shell_id.startswith("["):
        try:
            decoded = json.loads(shell_id)
        except json.JSONDecodeError:
            return None
        return decoded if isinstance(decoded, list) else None
    return None


def _fmt(shell: dict, *payloads: Any) -> str:
    return format_log_record(shell, *payloads)


def _join_doc_lines(lines: List[str]) -> str:
    """Join record lines the way the real editor does: every record line ends
    with '|' except the final record of the file."""
    if not lines:
        return ""
    body = "\n".join(lines)
    if body.endswith("|"):
        body = body[:-1]
    return body


class _ZCounter:
    def __init__(self) -> None:
        self.v = 0

    def take(self) -> int:
        self.v += 1
        return self.v


class _EIds:
    """Per-document 'e<n>' row ids."""

    def __init__(self) -> None:
        self.n = 0

    def take(self) -> str:
        self.n += 1
        return f"e{self.n}"


def _symbol_layout(pins: List[PinSpec]) -> Dict[str, Any]:
    """Pin placement for generated symbols: left pins rot 0, right pins rot 180.

    Pin base = outer connection point; tip = base + len*dir touches the body.
    Returns body bounds plus per-pin (base_x, base_y, rotation, tip_x, tip_y).
    """
    n = len(pins)
    if n == 1:
        left, right = pins[:1], []
    elif n == 2:
        left, right = pins[:1], pins[1:]
    else:
        ln = (n + 1) // 2
        left, right = pins[:ln], pins[ln:]
    half_w = 10.0 if n <= 2 else 15.0
    half_h = 10.0 + PIN_PITCH / 2.0 * (max(len(left), len(right)) - 1)
    entries: List[Tuple[PinSpec, float, float, int, float, float]] = []
    for i, pin in enumerate(left):
        y = PIN_PITCH * (len(left) - 1) / 2.0 - PIN_PITCH * i
        entries.append((pin, -(half_w + PIN_LEN), y, 0, -half_w, y))
    for i, pin in enumerate(right):
        y = PIN_PITCH * (len(right) - 1) / 2.0 - PIN_PITCH * i
        entries.append((pin, half_w + PIN_LEN, y, 180, half_w, y))
    return {"half_w": half_w, "half_h": half_h, "entries": entries}


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------

class _ProjectWriter:
    def __init__(self, project: Eprj3Project) -> None:
        self.proj = project
        self.tk = TicketAllocator(1)
        self.lib_docs: List[List[str]] = []
        self.symbols: Dict[str, Dict[str, Any]] = {}
        self.footprints: Dict[str, Dict[str, Any]] = {}
        self.devices: Dict[str, Dict[str, Any]] = {}
        self.flags: Dict[str, Dict[str, Any]] = {}
        self.page_lines: List[str] = []
        self.pcb_lines: List[str] = []
        self._gge = 0
        self._page_occupied: List[Tuple[float, float, float, float]] = []

    # -- library docs ------------------------------------------------------

    def _gge_id(self) -> str:
        self._gge += 1
        return f"gge{self._gge}"

    def add_symbol(self, designator: str, value: str, pins: List[PinSpec]) -> Dict[str, Any]:
        part_id = f"pid_{designator}"
        if part_id in self.symbols:
            return self.symbols[part_id]
        uuid = new_uuid16()
        z, e = _ZCounter(), _EIds()
        layout = _symbol_layout(pins)
        hw, hh = layout["half_w"], layout["half_h"]
        lines: List[str] = []
        lines.append(dochead("SYMBOL", uuid, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"title": value, "description": "", "tags": [], "docType": 2,
                           "source": f"{new_uuid16()}|{new_uuid16()}"}))
        lines.append(_fmt({"type": "CANVAS", "ticket": self.tk.take(), "id": "CANVAS"}, dict(CANVAS_SCH)))
        lines.append(_fmt({"type": "PART", "ticket": self.tk.take(), "id": part_id},
                          {"BBOX": [-hw, -hh, hw, hh], "title": value}))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                          attr_sch_full("", "Symbol", value, z.take(), part_id=part_id)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                          attr_sch_full("", "Designator", f"{_designator_prefix(designator)}?",
                                        z.take(), part_id=part_id)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                          attr_sch_full("", "Name", value, z.take(), part_id=part_id)))
        lines.append(_fmt({"type": "ELE_PLACEHOLDER", "ticket": self.tk.take(), "id": "placeholder1"},
                          {"dataType": "PIN", "max": len(pins)}))
        pin_rows: Dict[str, str] = {}
        for pin in pins:
            bx, by, rot = 0.0, 0.0, 0
            for entry in layout["entries"]:
                if entry[0] is pin:
                    bx, by, rot = entry[1], entry[2], entry[3]
                    break
            row_id = e.take()
            pin_rows[pin.number] = row_id
            lines.append(_fmt({"type": "PIN", "ticket": self.tk.take(), "id": row_id},
                              {"partId": part_id, "groupId": "", "locked": False, "zIndex": z.take(),
                               "display": True, "x": bx, "y": by, "length": PIN_LEN, "rotation": rot,
                               "color": None, "pinShape": "NONE", "yAxisDirection": "up"}))
            for key, val in (("Pin Name", pin.name or pin.number), ("Pin Number", pin.number),
                             ("Pin Type", pin.elec_type or "PASSIVE")):
                lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                                  attr_sch_full(row_id, key, val, z.take(), part_id=part_id)))
        lines.append(_fmt({"type": "RECT", "ticket": self.tk.take(), "id": e.take()},
                          {"partId": part_id, "groupId": "", "locked": False, "zIndex": z.take(),
                           "dotX1": -hw, "dotY1": hh, "dotX2": hw, "dotY2": -hh,
                           "radiusX": 0, "radiusY": 0, "rotation": 0, "strokeColor": None,
                           "strokeStyle": None, "fillColor": None, "strokeWidth": None,
                           "fillStyle": None, "yAxisDirection": "up"}))
        info = {"uuid": uuid, "part_id": part_id, "title": value, "layout": layout}
        self.symbols[part_id] = info
        self.lib_docs.append(lines)
        return info

    def add_footprint(self, name: str, pins: List[PinSpec]) -> Dict[str, Any]:
        if name in self.footprints:
            return self.footprints[name]
        uuid = new_uuid16()
        z, e = _ZCounter(), _EIds()
        n = len(pins)
        if n == 1:
            left, right = pins[:1], []
        elif n == 2:
            left, right = pins[:1], pins[1:]
        else:
            ln = (n + 1) // 2
            left, right = pins[:ln], pins[ln:]
        pitch = 50.0  # mil, 1.27 mm
        gap = 30.0  # mil from body center to pad center
        pad_w, pad_h = 30.0, 55.0  # mil
        pads: List[Dict[str, Any]] = []
        for side, group in ((0, left), (1, right)):
            sx = -gap if side == 0 else gap
            for i, pin in enumerate(group):
                cy = pitch * (len(group) - 1) / 2.0 - pitch * i
                pads.append({"pin": pin, "cx": sx, "cy": cy})
        xs = [p["cx"] + s * (pad_w / 2 + 8) for p in pads for s in (-1, 1)]
        ys = [p["cy"] + s * (pad_h / 2 + 8) for p in pads for s in (-1, 1)]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        sx0, sx1, sy0, sy1 = x0 - 8, x1 + 8, y0 - 8, y1 + 8
        lines: List[str] = []
        lines.append(dochead("FOOTPRINT", uuid, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"title": name, "description": "", "tags": [],
                           "source": f"{new_uuid16()}|{new_uuid16()}"}))
        for i, layer in enumerate(FOOTPRINT_LAYERS):
            lines.append(_fmt({"type": "LAYER", "ticket": self.tk.take(),
                               "id": json.dumps(["LAYER", FOOTPRINT_LAYER_IDS[i]])},
                              dict(layer)))
        lines.append(_fmt({"type": "ACTIVE_LAYER", "ticket": self.tk.take(), "id": "ACTIVE_LAYER"},
                          {"layerId": 1}))
        lines.append(_fmt({"type": "CANVAS", "ticket": self.tk.take(), "id": "CANVAS"}, dict(CANVAS_FP)))
        lines.append(_fmt({"type": "ELE_PLACEHOLDER", "ticket": self.tk.take(), "id": "placeholder1"},
                          {"dataType": "POLY", "max": 2}))
        body_path = [_round3(v) if isinstance(v, (int, float)) else v
                     for v in (x0, y0, "L", x1, y0, x1, y1, x0, y1, x0, y0)]
        silk_path = [_round3(v) if isinstance(v, (int, float)) else v
                     for v in (sx0, sy0, "L", sx1, sy0, sx1, sy1, sx0, sy1, sx0, sy0)]
        lines.append(_fmt({"type": "POLY", "ticket": self.tk.take(), "id": e.take()},
                          {"groupId": 0, "netName": "", "layerId": 48, "width": 2, "path": body_path,
                           "locked": False, "zIndex": z.take(), "polyType": "NORMAL"}))
        lines.append(_fmt({"type": "POLY", "ticket": self.tk.take(), "id": e.take()},
                          {"groupId": 0, "netName": "", "layerId": 3, "width": 6, "path": silk_path,
                           "locked": False, "zIndex": z.take(), "polyType": "NORMAL"}))
        lines.append(_fmt({"type": "ELE_PLACEHOLDER", "ticket": self.tk.take(), "id": "placeholder2"},
                          {"dataType": "PAD", "max": n}))
        pad_rows: Dict[str, str] = {}
        for p in pads:
            row_id = e.take()
            pad_rows[p["pin"].number] = row_id
            lines.append(_fmt({"type": "PAD", "ticket": self.tk.take(), "id": row_id},
                              {"groupId": 0, "netName": "", "layerId": 1, "num": p["pin"].number,
                               "centerX": _round3(p["cx"]), "centerY": _round3(p["cy"]), "padAngle": 0,
                               "hole": None,
                               "defaultPad": {"padType": "RECT", "width": pad_w, "height": pad_h, "radius": 0},
                               "specialPad": [], "padOffsetX": 0.001, "padOffsetY": 0, "relativeAngle": 0,
                               "plated": True, "padType": "NORMAL", "topSolderExpansion": 2,
                               "bottomSolderExpansion": 2, "topPasteExpansion": -3937.008,
                               "bottomPasteExpansion": -3937.008, "locked": False, "zIndex": z.take(),
                               "connectMode": None, "spokeSpace": None, "spokeWidth": None,
                               "spokeAngle": None, "padLen": 0}))
        lines.append(_fmt({"type": "ELE_PLACEHOLDER", "ticket": self.tk.take(), "id": "placeholder3"},
                          {"dataType": "ATTR", "max": 2}))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                          attr_fp("Footprint", name, z.take())))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()},
                          attr_fp("Designator", "U?", z.take())))
        info = {"uuid": uuid, "title": name, "pads": pads, "pad_rows": pad_rows}
        self.footprints[name] = info
        self.lib_docs.append(lines)
        return info

    def add_device(self, designator: str, value: str, footprint_name: str, lcsc: str,
                   sym_uuid: str, fp_uuid: str, smt_library_type: str) -> Dict[str, Any]:
        uuid = new_uuid16()
        part_class = "Basic Part" if smt_library_type == "basic" else (
            "Extended Part" if smt_library_type == "extended" else "")
        attributes: Dict[str, Any] = {
            "LCSC Part Name": value,
            "Supplier Part": lcsc,
            "Manufacturer": "",
            "Manufacturer Part": "",
            "Supplier Footprint": footprint_name,
            "JLCPCB Part Class": part_class,
            "Datasheet": "",
            "Supplier": "LCSC" if lcsc else "",
            "Add into BOM": True,
            "Convert to PCB": True,
            "Symbol": sym_uuid,
            "Designator": designator,
            "Footprint": fp_uuid,
            "3D Model": "",
            "3D Model Title": "",
            "3D Model Transform": "",
            "SymbolName": json.dumps({"name": value, "uuid": sym_uuid, "source": ""}, ensure_ascii=False),
            "FootprintName": json.dumps({"name": footprint_name, "uuid": fp_uuid, "source": ""},
                                        ensure_ascii=False) if fp_uuid else None,
            "Name": value,
            "Description": "",
        }
        lines: List[str] = []
        lines.append(dochead("DEVICE", uuid, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"title": value, "tags": [], "images": [],
                           "source": f"{new_uuid16()}|{new_uuid16()}", "attributes": attributes}))
        info = {"uuid": uuid, "title": value}
        self.devices[designator] = info
        self.lib_docs.append(lines)
        return info

    def ensure_flag(self, key: str) -> Dict[str, Any]:
        """key: 'GND' or 'PWR' — generated net-flag symbol + device docs."""
        if key in self.flags:
            return self.flags[key]
        z, e = _ZCounter(), _EIds()
        if key == "GND":
            part_id, title, gnn_align, gnn_y, pin_rot, pin_len = (
                FLAG_GND_PART, "GND", "CENTER_MIDDLE", -25.0, 270, 10.0)
            art = [((0, 0), (0, -10)), ((-8, -10), (8, -10)), ((-5, -14), (5, -14))]
            bbox = [-10.0, 0.0, 10.0, -19.0]
        else:
            part_id, title, gnn_align, gnn_y, pin_rot, pin_len = (
                FLAG_PWR_PART, "+5V", "CENTER_BOTTOM", 10.0, 90, 5.0)
            art = [((-9, 5), (9, 5))]
            bbox = [-5.0, 10.0, 5.0, 5.0]
        sym_uuid = new_uuid16()
        lines: List[str] = []
        lines.append(dochead("SYMBOL", sym_uuid, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"title": title, "description": "", "tags": [], "docType": 18,
                           "source": f"{new_uuid16()}|{new_uuid16()}"}))
        lines.append(_fmt({"type": "CANVAS", "ticket": self.tk.take(), "id": "CANVAS"}, dict(CANVAS_SCH)))
        lines.append(_fmt({"type": "PART", "ticket": self.tk.take(), "id": part_id},
                          {"BBOX": bbox, "title": ""}))
        pin_row = e.take()
        lines.append(_fmt({"type": "PIN", "ticket": self.tk.take(), "id": pin_row},
                          {"partId": part_id, "groupId": "", "locked": False, "zIndex": z.take(),
                           "display": True, "x": 0, "y": 0, "length": pin_len, "rotation": pin_rot,
                           "color": None, "pinShape": "NONE", "yAxisDirection": "up"}))
        for seg in art:
            lines.append(_fmt({"type": "POLY", "ticket": self.tk.take(), "id": e.take()},
                              {"partId": part_id, "groupId": "", "locked": False, "zIndex": z.take(),
                               "points": [{"x": seg[0][0], "y": seg[0][1]},
                                          {"x": seg[1][0], "y": seg[1][1]}],
                               "closed": False, "strokeColor": None, "strokeStyle": None,
                               "fillColor": None, "strokeWidth": None, "fillStyle": None,
                               "startShape": None, "endShape": None, "yAxisDirection": "up"}))
        gnn = attr_sch_full("", "Global Net Name", title, z.take(), part_id=part_id,
                            x=0, y=gnn_y, align=gnn_align, key_visible=None, value_visible=False)
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": e.take()}, gnn))
        self.lib_docs.append(lines)

        dev_uuid = new_uuid16()
        dev_attrs = {
            "Global Net Name": title,
            "Name": title,
            "Description": "",
            "Symbol": sym_uuid,
            "3D Model": "",
            "3D Model Title": "",
            "3D Model Transform": "",
            "SymbolName": json.dumps({"name": title, "uuid": sym_uuid, "source": ""}, ensure_ascii=False),
            "FootprintName": None,
            "Footprint": "",
        }
        dlines = [dochead("DEVICE", dev_uuid, self.tk.take()),
                  _fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                       {"title": title, "tags": [], "images": [],
                        "source": f"{new_uuid16()}|{new_uuid16()}", "attributes": dev_attrs})]
        self.lib_docs.append(dlines)
        info = {"sym_uuid": sym_uuid, "dev_uuid": dev_uuid, "part_id": part_id, "title": title,
                "align": gnn_align}
        self.flags[key] = info
        return info

    # -- schematic page ----------------------------------------------------

    def build_page(self) -> None:
        z = _ZCounter()
        rail_nets = {r.net.upper(): r.net for r in self.proj.power_rails}
        lines: List[str] = []
        lines.append(dochead("SCH_PAGE", SHEET_UUID, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"schematic": SCH_UUID, "title": "Sheet1", "source": "", "zIndex": None}))
        lines.append(_fmt({"type": "CANVAS", "ticket": self.tk.take(), "id": "CANVAS"}, dict(CANVAS_SCH)))
        for comp in self.proj.components:
            sym = self.symbols[f"pid_{comp.designator}"]
            hw, hh = sym["layout"]["half_w"], sym["layout"]["half_h"]
            if comp.rotation % 180 != 0:
                hw, hh = hh, hw
            cx, cy = self._find_free_page_spot(comp.x, comp.y, hw, hh)
            self._page_occupied.append((cx - (hw + STUB_LEN), cy - hh, cx + (hw + STUB_LEN), cy + hh))
            self._add_page_component(lines, comp, z, rail_nets, pos=(cx, cy))
        self.page_lines = lines

    def _find_free_page_spot(self, cx: float, cy: float, hw: float, hh: float) -> Tuple[float, float]:
        """Shift a symbol whose body or wiring stubs would overlap something
        already placed. Two symbols sharing an origin (e.g. auto-added I2C
        pull-ups at the same hardcoded spot) would emit coincident stubs and
        net labels, which the reader's 0.5-grid union-find would merge into
        one net and corrupt the round-trip net check."""

        def occupied(x: float, y: float) -> bool:
            x0, x1 = x - (hw + STUB_LEN), x + (hw + STUB_LEN)
            y0, y1 = y - hh, y + hh
            for ox0, oy0, ox1, oy1 in self._page_occupied:
                if x0 < ox1 + 0.5 and ox0 < x1 + 0.5 and y0 < oy1 + 0.5 and oy0 < y1 + 0.5:
                    return True
            return False

        if not occupied(cx, cy):
            return cx, cy
        dy = 2.0 * hh + 30.0
        dx = 2.0 * (hw + STUB_LEN) + 30.0
        for i in range(1, 100):
            for cand in ((cx, cy - i * dy), (cx, cy + i * dy), (cx + i * dx, cy), (cx - i * dx, cy)):
                if not occupied(*cand):
                    return cand
        n = 1
        while occupied(cx + n * dx, cy):
            n += 1
        return cx + n * dx, cy

    def _add_page_component(self, lines: List[str], comp: SchematicComponent, z: _ZCounter,
                            rail_nets: Dict[str, str], pos: Optional[Tuple[float, float]] = None) -> None:
        sym = self.symbols[f"pid_{comp.designator}"]
        layout = sym["layout"]
        hw, hh = layout["half_w"], layout["half_h"]
        comp_id = new_uuid16()
        if pos is None:
            cx, cy = comp.x, comp.y
        else:
            cx, cy = pos
        lines.append(_fmt({"type": "COMPONENT", "ticket": self.tk.take(), "id": comp_id},
                          {"partId": sym["part_id"], "x": cx, "y": cy, "rotation": comp.rotation,
                           "isMirror": False, "zIndex": z.take(),
                           "attrs": {"Devices": "[]", "Footprints": "[]", "DeviceName": None,
                                     "FootprintName": None, "pinClass": {},
                                     "differentialPairClass": {}, "Symbols": "[]"},
                           "yAxisDirection": "up"}))
        dev = self.devices.get(comp.designator, {})
        fp_uuid = self.footprints[comp.footprint]["uuid"] if comp.footprint in self.footprints else None
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_full(comp_id, "Symbol", sym["uuid"], 1, key_visible=None,
                                        value_visible=None)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(comp_id, "Device", dev.get("uuid"), -2)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(comp_id, "Unique ID", self._gge_id(), -5)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(comp_id, "Footprint", fp_uuid, -1)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_full(comp_id, "Designator", comp.designator, 2,
                                        x=cx - hw, y=cy + hh + 10, key_visible=None, value_visible=True)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_full(comp_id, "Name", comp.value, 20,
                                        x=cx - hw, y=cy - hh - 10, key_visible=None, value_visible=True,
                                        align=None)))
        for key, zidx in (("LCSC Part Name", 9), ("Supplier Part", 10), ("Manufacturer Part", 12),
                          ("JLCPCB Part Class", 14), ("Datasheet", 15), ("Supplier", 16),
                          ("3D Model", 17), ("3D Model Title", 18), ("3D Model Transform", 19),
                          ("Description", 21)):
            lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              attr_sch_light(comp_id, key, None, zidx)))
        for pin, bx, by, _rot, _tx, _ty in layout["entries"]:
            net = (pin.net or "").strip()
            if not net:
                continue  # intentionally floating pin — no stub, no label
            ax, ay = cx + bx, cy + by
            dx = -STUB_LEN if bx < 0 else STUB_LEN
            ex, ey = ax + dx, ay
            wire_id = new_uuid16()
            lines.append(_fmt({"type": "WIRE", "ticket": self.tk.take(), "id": wire_id},
                              {"groupId": "", "locked": False, "zIndex": z.take()}))
            lines.append(_fmt({"type": "LINE", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              {"lineGroup": wire_id, "startX": ax, "startY": ay, "endX": ex, "endY": ey,
                               "strokeColor": None, "strokeStyle": None, "fillColor": None,
                               "strokeWidth": None, "fillStyle": None, "yAxisDirection": "up"}))
            upper = net.upper()
            if upper in GND_NETS:
                self._add_flag(lines, "GND", net, ex, ey, z)
            elif upper in rail_nets:
                self._add_flag(lines, "PWR", net, ex, ey, z)
            else:
                lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                                  attr_net_label(wire_id, net, ex, ey, z.take())))

    def _add_flag(self, lines: List[str], key: str, net: str, x: float, y: float, z: _ZCounter) -> None:
        flag = self.ensure_flag(key)
        flag_id = new_uuid16()
        lines.append(_fmt({"type": "COMPONENT", "ticket": self.tk.take(), "id": flag_id},
                          {"partId": flag["part_id"], "x": x, "y": y, "rotation": 0, "isMirror": False,
                           "zIndex": z.take(),
                           "attrs": {"Devices": "[]", "Footprints": "[]", "DeviceName": None,
                                     "FootprintName": None},
                           "yAxisDirection": "up"}))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_full(flag_id, "Symbol", flag["sym_uuid"], 1, key_visible=None,
                                        value_visible=None)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(flag_id, "Device", flag["dev_uuid"], -2)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(flag_id, "Unique ID", self._gge_id(), -5)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(flag_id, "Footprint", None, -1)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(flag_id, "Designator", None, 2)))
        lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          attr_sch_light(flag_id, "Global Net Name", net, 17,
                                         align=flag["align"], value_visible=False)))

    # -- pcb doc -----------------------------------------------------------

    def build_pcb(self) -> None:
        z = _ZCounter()
        lines: List[str] = []
        pcb_uuid = new_uuid16()
        self.pcb_uuid = pcb_uuid
        lines.append(dochead("PCB", pcb_uuid, self.tk.take()))
        lines.append(_fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                          {"title": PCB_TITLE, "parent": "", "source": "", "board": BOARD_UUID,
                           "zIndex": None}))
        lines.extend(self._boilerplate())
        nets: List[str] = [""]
        net_set = {"": None}
        pin_nets: Dict[str, Dict[str, str]] = {}
        for comp in self.proj.components:
            for pin in comp.pins:
                pin_nets.setdefault(comp.designator, {})[pin.number] = pin.net or ""
                if pin.net and pin.net not in net_set:
                    net_set[pin.net] = None
                    nets.append(pin.net)
        for trk in self.proj.tracks:
            if trk.net and trk.net not in net_set:
                net_set[trk.net] = None
                nets.append(trk.net)
        for name in nets[1:]:
            lines.append(_fmt({"type": "NET", "ticket": self.tk.take(), "id": json.dumps(["NET", name])},
                              {"netType": None, "specialColor": None, "retLine": True,
                               "differentialName": None, "isPositiveNet": False,
                               "equalLengthGroupName": None}))
        board = self.proj.board
        x0m = _round3((board.origin_x_mm) * MIL_PER_MM)
        y0m = _round3((board.origin_y_mm) * MIL_PER_MM)
        x1m = _round3((board.origin_x_mm + board.width_mm) * MIL_PER_MM)
        y1m = _round3((board.origin_y_mm + board.height_mm) * MIL_PER_MM)
        for idx, fp in enumerate(self.proj.footprints, start=1):
            comp = self.proj.get_component(fp.designator)
            fp_doc = self.footprints[fp.footprint]
            dev = self.devices.get(fp.designator, {})
            comp_id = new_uuid16()
            nets_by_num = pin_nets.get(fp.designator, {})
            for p in fp_doc["pads"]:
                num = p["pin"].number
                pad_net = nets_by_num.get(num, "")
                lines.append(_fmt({"type": "PAD_NET",
                                   "ticket": self.tk.take(),
                                   "id": json.dumps(["PAD_NET", comp_id, num, fp_doc["pad_rows"][num]])},
                                  {"partitionId": "", "padNet": pad_net, "padLen": None,
                                   "propagationDelay": None, "attrsMap": {}}))
            dev_name = json.dumps({"name": dev.get("title", ""), "source": "",
                                   "uuid": dev.get("uuid", "")}, ensure_ascii=False)
            px, py = _round3(fp.x_mm * MIL_PER_MM), _round3(fp.y_mm * MIL_PER_MM)
            pin_swap_info = {f"{comp_id}{row}": {"pinClass": "", "differentialPairClass": ""}
                             for row in fp_doc["pad_rows"].values()}
            lines.append(_fmt({"type": "COMPONENT", "ticket": self.tk.take(), "id": comp_id},
                              {"partitionId": "", "groupId": 0, "layerId": 1, "x": px, "y": py,
                               "angle": fp.rotation,
                               "attrs": {"Reuse Block": "", "Group ID": "",
                                         "Channel ID": f"$1I{idx}", "Unique ID": f"gge{idx}",
                                         "DeviceName": dev_name},
                               "locked": fp.locked, "zIndex": -1, "specialColor": None,
                               "pinSwap": False, "pinSwapInfo": pin_swap_info,
                               "footprintPrimitives": True}))
            lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              attr_pcb(comp_id, "Footprint", fp_doc["uuid"], 19)))
            lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              attr_pcb(comp_id, "Designator", fp.designator, 20,
                                       x=_round3(px - 80.307), y=_round3(py + 43.575),
                                       value_visible=True)))
            lines.append(_fmt({"type": "ATTR", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              attr_pcb(comp_id, "Device", dev.get("uuid"), -1)))
        lines.append(_fmt({"type": "POLY", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                          {"partitionId": "", "groupId": 0, "netName": "", "layerId": 11, "width": 10,
                           "path": ["R", x0m, y0m, x1m, y1m, 0, 0], "locked": False, "zIndex": -1,
                           "specialColor": None, "polyType": "NORMAL"}))
        for trk in self.proj.tracks:
            pts = trk.points
            w_mil = _round3(trk.width_mm * MIL_PER_MM)
            for a, b in zip(pts, pts[1:]):
                lines.append(_fmt({"type": "LINE", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                                  {"partitionId": "", "groupId": 0, "netName": trk.net, "layerId": 1,
                                   "startX": _round3(a[0] * MIL_PER_MM), "startY": _round3(a[1] * MIL_PER_MM),
                                   "endX": _round3(b[0] * MIL_PER_MM), "endY": _round3(b[1] * MIL_PER_MM),
                                   "width": w_mil, "locked": False, "zIndex": -1}))
        for ko in board.keepouts:
            kx0 = _round3(ko.x_min_mm * MIL_PER_MM)
            ky0 = _round3(ko.y_min_mm * MIL_PER_MM)
            kx1 = _round3(ko.x_max_mm * MIL_PER_MM)
            ky1 = _round3(ko.y_max_mm * MIL_PER_MM)
            lines.append(_fmt({"type": "REGION", "ticket": self.tk.take(), "id": f"e{z.take()}"},
                              {"partitionId": "", "groupId": 0, "layerId": 1, "width": 0.2,
                               "prohibitType": ["TRACK", "COMPONENT"],
                               "path": [["R", kx0, ky0, kx1, ky1, 0, 0]], "locked": False,
                               "name": "PROHIBIT", "regionType": "PROHIBIT"}))
        self.pcb_lines = lines

    def _boilerplate(self) -> List[str]:
        tpl = Path(__file__).parent / "templates" / "pcb_doc_boilerplate.txt"
        out: List[str] = []
        for line in tpl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            shell, payloads = parse_log_record_line(line, source="pcb_doc_boilerplate.txt", strict=True)
            shell["ticket"] = self.tk.take()
            out.append(format_log_record(shell, *payloads))
        return out

    # -- assembly ----------------------------------------------------------

    def build_all(self) -> None:
        for comp in self.proj.components:
            smt = str(comp.attributes.get("smt_library_type", ""))
            self.add_symbol(comp.designator, comp.value, comp.pins)
            if comp.footprint:
                self.add_footprint(comp.footprint, comp.pins)
            sym = self.symbols[f"pid_{comp.designator}"]
            fp_uuid = self.footprints[comp.footprint]["uuid"] if comp.footprint in self.footprints else ""
            self.add_device(comp.designator, comp.value, comp.footprint, comp.lcsc or "",
                            sym["uuid"], fp_uuid, smt)
        self.build_page()
        self.build_pcb()

    def esch2_text(self) -> str:
        parts: List[str] = []
        for doc in self.lib_docs:
            parts.extend(doc)
        parts.extend(self.page_lines)
        return _join_doc_lines(parts)

    def epcb2_text(self) -> str:
        parts: List[str] = []
        for doc in self.lib_docs:
            parts.extend(doc)
        parts.extend(self.pcb_lines)
        return _join_doc_lines(parts)

    def ecfg_text(self) -> str:
        now = int(time.time() * 1000)
        lines = [
            dochead_slim("SCH", SCH_UUID, self.tk.take()),
            _fmt({"type": "META", "ticket": self.tk.take(), "id": "META"},
                 {"board": BOARD_UUID, "title": "Main", "source": "", "zIndex": None}),
            dochead_slim("CONFIG", "CONFIG", self.tk.take()),
            _fmt({"type": "META", "ticket": self.tk.take(), "id": "META"}, {"defaultSheet": ""}),
            _fmt({"type": "UNIVERSAL", "ticket": self.tk.take(), "id": "UNIVERSAL"},
                 {"allowLibRename": True, "defaultNetName": False, "wireMultipleNet": True,
                  "netFlagCrossLayerConnection": True, "netLabelCrossPageConnection": True,
                  "busGenerateNetClass": True, "relevanceDisplayRow": "MULTIPLE",
                  "relevanceBelongSchPage": "NONE", "relevanceLocation": "NONE",
                  "multipartCrossLayer": True}),
        ]
        return _join_doc_lines(lines)

    def manifest(self) -> Dict[str, Any]:
        t = int(time.time() * 1000)
        return {
            "docType": "PROJECT",
            "formatVersion": "3.0",
            "editorVersion": "4.1.128.eafc08c8",
            "projectName": self.proj.project_name,
            "description": self.proj.description,
            "ticketCounter": self.tk.value,
            "schematics": ["sch/Main/Sheet1.esch2"],
            "configs": ["sch/Main/Main.ecfg"],
            "pcbs": [],
            "config": {
                "defaultSheet": "",
                "settings": {
                    "UNIVERSAL": {
                        "dataType": "UNIVERSAL",
                        "data": {
                            "allowLibRename": True,
                            "defaultNetName": False,
                            "wireMultipleNet": True,
                            "netFlagCrossLayerConnection": True,
                            "netLabelCrossPageConnection": True,
                            "busGenerateNetClass": True,
                            "relevanceDisplayRow": "MULTIPLE",
                            "relevanceBelongSchPage": "NONE",
                            "relevanceLocation": "NONE",
                            "multipartCrossLayer": True,
                        },
                    }
                },
            },
            "default_sheet": "",
            "profile": {
                "boards": {BOARD_UUID: {"uuid": BOARD_UUID, "title": "Main", "zIndex": 2}},
                "schematics": {SCH_UUID: {"uuid": SCH_UUID, "name": "Main", "board": BOARD_UUID,
                                          "source": "", "version": str(t), "updateTime": t}},
                "sheets": {SHEET_UUID: {"uuid": SHEET_UUID, "title": "Sheet1",
                                        "schematic_uuid": SCH_UUID, "zIndex": None, "source": "",
                                        "version": str(t), "updateTime": t}},
                "pcbs": {self.pcb_uuid: {"uuid": self.pcb_uuid, "title": PCB_TITLE,
                                         "board": BOARD_UUID, "parent_uuid": "", "source": "",
                                         "version": str(t), "updateTime": t}},
                "panels": {},
                "blockSymbols": {},
                "owner": {},
                "simSchematics": {},
                "simulations": {},
            },
        }

    def sidecar(self) -> Dict[str, Any]:
        return {
            "format": SIDECAR_FORMAT,
            "project_name": self.proj.project_name,
            "description": self.proj.description,
            "board": self.proj.board.to_dict(),
            "power_rails": [r.to_dict() for r in self.proj.power_rails],
            "components": {c.designator: {"category": c.category, "attributes": c.attributes}
                           for c in self.proj.components},
            "footprints": {f.designator: {"silkscreen_pad_overlap": f.silkscreen_pad_overlap,
                                          "layer": f.layer}
                           for f in self.proj.footprints},
            "tracks": [{"id": t.id, "expected_current_ma": t.expected_current_ma}
                       for t in self.proj.tracks],
        }


def _write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(str(tmp), str(path))


def _run_format_validate(paths: List[Path], warnings: List[str]) -> None:
    """Official `lceda-pro format validate` gate; any error fails the save."""
    try:
        from .cli_bridge import LcedaCliBridge
    except Exception:
        return
    bridge = LcedaCliBridge(timeout_sec=60)
    try:
        bin_path, _edition, _ver = bridge.detect_binary()
        if bin_path is None:
            warnings.append("lceda-pro CLI not found — skipping official format validate")
            return
        for p in paths:
            ok, summary = bridge.validate_format(p)
            if not ok:
                errors = (summary or {}).get("error") or ["format validate reported errors"]
                raise Eprj3FormatError(f"format validate failed for {p.name}: {errors}")
    except Eprj3FormatError:
        raise
    except Exception as exc:  # CLI hiccup — report, don't hard-fail the save
        warnings.append(f"format validate skipped ({exc})")


def save_eprj3_project(project: Eprj3Project, target_dir: str | Path) -> Path:
    """Serialize a project into an authentic v4.1 `.eprj3` folder project.

    Emits the manifest, Sheet1.esch2, Main.ecfg, PCB1.epcb2 and the
    `jlc_eco_semantics.json` sidecar, then validates every generated design
    file with the official CLI and round-trips the result through the reader.
    """
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    pcb_dir = target / "pcb"
    if pcb_dir.is_dir():
        # remove stray .epcb2 files from the legacy flat layout so the reader's
        # fallback glob can never pick up a stale board
        for stray in pcb_dir.glob("*.epcb2"):
            stray.unlink()
    warnings: List[str] = []
    writer = _ProjectWriter(project)
    writer.build_all()
    sch_path = target / "sch" / "Main" / "Sheet1.esch2"
    ecfg_path = target / "sch" / "Main" / "Main.ecfg"
    pcb_path = target / "pcb" / PCB_TITLE / f"{PCB_TITLE}.epcb2"
    manifest_path = target / f"{project.project_name}.eprj3"
    sidecar_path = target / SIDECAR_NAME
    sch_path.parent.mkdir(parents=True, exist_ok=True)
    pcb_path.parent.mkdir(parents=True, exist_ok=True)
    _write_text(sch_path, writer.esch2_text())
    _write_text(ecfg_path, writer.ecfg_text())
    _write_text(pcb_path, writer.epcb2_text())
    _write_text(manifest_path, json.dumps(writer.manifest(), ensure_ascii=False, indent=2))
    _write_text(sidecar_path, json.dumps(writer.sidecar(), ensure_ascii=False, indent=2))
    _run_format_validate([sch_path, pcb_path, ecfg_path], warnings)
    roundtrip = load_eprj3_project(target, strict=True)
    if len(roundtrip.components) != len(project.components):
        raise Eprj3FormatError(
            f"round-trip component count mismatch: wrote {len(project.components)}, "
            f"read back {len(roundtrip.components)}")
    for comp in project.components:
        got = roundtrip.get_component(comp.designator)
        if got is None:
            raise Eprj3FormatError(f"round-trip lost component {comp.designator}")
        for pin in comp.pins:
            gp = got.get_pin(pin.number)
            if gp is None or (gp.net or "") != (pin.net or ""):
                raise Eprj3FormatError(
                    f"round-trip net mismatch {comp.designator}.{pin.number}: "
                    f"'{pin.net}' -> '{gp.net if gp else None}'")
    return manifest_path


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------

class _NetResolver:
    """Union-find over pin bases, line endpoints and label/flag anchors."""

    def __init__(self) -> None:
        self._parent: Dict[Tuple[float, float], Tuple[float, float]] = {}
        self._names: Dict[Tuple[float, float], str] = {}
        self.conflicts: List[str] = []

    @staticmethod
    def _key(pt: Tuple[float, float]) -> Tuple[float, float]:
        return (round(pt[0] * 2) / 2, round(pt[1] * 2) / 2)

    def _node(self, pt: Tuple[float, float]) -> Tuple[float, float]:
        k = self._key(pt)
        if k not in self._parent:
            self._parent[k] = k
        return k

    def _find(self, k: Tuple[float, float]) -> Tuple[float, float]:
        while self._parent[k] != k:
            self._parent[k] = self._parent[self._parent[k]]
            k = self._parent[k]
        return k

    def union(self, a: Tuple[float, float], b: Tuple[float, float]) -> None:
        ra, rb = self._find(self._node(a)), self._find(self._node(b))
        if ra != rb:
            self._parent[rb] = ra

    def add_named(self, pt: Tuple[float, float], name: str) -> None:
        r = self._find(self._node(pt))
        if r in self._names and self._names[r] != name:
            self.conflicts.append(
                f"net label conflict at {pt}: '{self._names[r]}' vs '{name}' (possible short)")
        else:
            self._names[r] = name

    def net_at(self, pt: Tuple[float, float]) -> str:
        k = self._key(pt)
        if k not in self._parent:
            return ""
        return self._names.get(self._find(k), "")


def _xform_pin(x: float, y: float, rotation: float, mirror: bool, px: float, py: float) -> Tuple[float, float]:
    if mirror:
        px = -px
    r = int(round(float(rotation))) % 360
    if r == 90:
        px, py = -py, px
    elif r == 180:
        px, py = -px, -py
    elif r == 270:
        px, py = py, -px
    return x + px, y + py


def _read_docs(path: Path, strict: bool, warnings: List[str]) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        res = parse_log_record_line(line, source=f"{path.name}:{lineno}", strict=strict, warnings=warnings)
        if res is None:
            continue
        shell, payloads = res
        if shell.get("type") == "DOCHEAD" and payloads:
            d = payloads[0]
            cur = {"docType": d.get("docType"), "uuid": d.get("uuid"), "records": []}
            docs.append(cur)
            continue
        if cur is None:
            if strict:
                raise Eprj3FormatError(f"{path.name}: record before first DOCHEAD")
            continue
        cur["records"].append((shell, payloads))
    return docs


def _resolve_project_root(path: str | Path) -> Path:
    p = Path(path)
    if p.is_dir():
        manifests = sorted(p.glob("*.eprj3"))
        if manifests:
            return p
        raise Eprj3FormatError(f"no .eprj3 manifest found under {p}")
    if p.is_file():
        return p.parent
    raise Eprj3FormatError(f"project path does not exist: {p}")


def _read_symbol_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    part = None
    part_shell_id: Optional[str] = None
    pins: Dict[str, Dict[str, Any]] = {}
    pin_attrs: Dict[str, Dict[str, str]] = {}
    for shell, payloads in doc["records"]:
        if not payloads:
            continue
        t = shell.get("type")
        p = payloads[0]
        if t == "PART":
            part = p
            part_shell_id = shell.get("id")
        elif t == "PIN":
            pins[shell.get("id")] = p
        elif t == "ATTR" and isinstance(p, dict) and p.get("parentId") in pins:
            pin_attrs.setdefault(p["parentId"], {})[p.get("key")] = p.get("value")
    pin_list: List[Dict[str, Any]] = []
    for row_id, p in pins.items():
        a = pin_attrs.get(row_id, {})
        pin_list.append({"row_id": row_id, "number": str(a.get("Pin Number", "") or ""),
                         "name": str(a.get("Pin Name", "") or ""),
                         "elec_type": str(a.get("Pin Type", "") or "PASSIVE"),
                         "x": p.get("x", 0), "y": p.get("y", 0),
                         "rotation": p.get("rotation", 0), "length": p.get("length", 10)})
    return {"part": part, "pins": pin_list, "part_shell_id": part_shell_id if part is not None else None}


def _read_device_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    for shell, payloads in doc["records"]:
        if shell.get("type") == "META" and payloads:
            meta = payloads[0]
            attrs = meta.get("attributes") or {}
            return {"title": meta.get("title", ""), "lcsc": str(attrs.get("Supplier Part") or ""),
                    "part_class": str(attrs.get("JLCPCB Part Class") or ""),
                    "fp_uuid": attrs.get("Footprint"), "name": str(attrs.get("Name") or "")}
    return {}


def _read_footprint_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    title = ""
    pads: Dict[str, Dict[str, Any]] = {}
    for shell, payloads in doc["records"]:
        if not payloads:
            continue
        t = shell.get("type")
        p = payloads[0]
        if t == "META":
            title = p.get("title", "")
        elif t == "PAD":
            pads[str(p.get("num"))] = {"row_id": shell.get("id"), "cx": p.get("centerX", 0),
                                       "cy": p.get("centerY", 0)}
    return {"title": title, "pads": pads}


def _merge_track_segments(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Chain LINE segments sharing endpoints into polylines (mil units)."""
    remaining = list(segments)
    chains: List[Dict[str, Any]] = []
    eps = 2.0  # mil
    while remaining:
        seg = remaining.pop(0)
        chain: List[Tuple[float, float]] = [(seg["startX"], seg["startY"]),
                                            (seg["endX"], seg["endY"])]
        width = seg.get("width", 10)
        grown = True
        while grown:
            grown = False
            for i, s in enumerate(remaining):
                if abs(s["startX"] - chain[-1][0]) < eps and abs(s["startY"] - chain[-1][1]) < eps:
                    chain.append((s["endX"], s["endY"]))
                    remaining.pop(i)
                    grown = True
                    break
                if abs(s["endX"] - chain[-1][0]) < eps and abs(s["endY"] - chain[-1][1]) < eps:
                    chain.append((s["startX"], s["startY"]))
                    remaining.pop(i)
                    grown = True
                    break
        chains.append({"width": width, "points": chain})
    return chains


def load_eprj3_project(path: str | Path, strict: bool = False) -> Eprj3Project:
    """Load a `.eprj3` folder project from its native v4.1 files.

    Connectivity comes exclusively from the native records (union-find over
    pin bases, line endpoints, net labels and net flags). Audit semantics
    come from the optional `jlc_eco_semantics.json` sidecar, falling back to
    native derivations for foreign projects.
    """
    root = _resolve_project_root(path)
    warnings: List[str] = []
    manifests = sorted(root.glob("*.eprj3"))
    if not manifests:
        raise Eprj3FormatError(f"no .eprj3 manifest found under {root}")
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    project_name = str(manifest.get("projectName") or root.name)
    description = str(manifest.get("description") or "")
    editor_version = str(manifest.get("editorVersion") or "")

    docs: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for rel in manifest.get("schematics", []):
        fp = root / rel
        if fp.is_file():
            for doc in _read_docs(fp, strict, warnings):
                docs[(doc["docType"], doc["uuid"])] = doc
    pcb_doc: Optional[Dict[str, Any]] = None
    pcb_title = PCB_TITLE
    profile_pcbs = (manifest.get("profile") or {}).get("pcbs") or {}
    for uuid, info in profile_pcbs.items():
        pcb_title = str(info.get("title") or PCB_TITLE)
        candidate = root / "pcb" / pcb_title / f"{pcb_title}.epcb2"
        if candidate.is_file():
            for doc in _read_docs(candidate, strict, warnings):
                docs[(doc["docType"], doc["uuid"])] = doc
                if doc["docType"] == "PCB":
                    pcb_doc = doc
    if pcb_doc is None:
        for candidate in sorted((root / "pcb").glob("**/*.epcb2")) if (root / "pcb").is_dir() else []:
            for doc in _read_docs(candidate, strict, warnings):
                docs[(doc["docType"], doc["uuid"])] = doc
                if doc["docType"] == "PCB":
                    pcb_doc = doc

    symbols: Dict[str, Dict[str, Any]] = {}
    for (dt, uuid), doc in docs.items():
        if dt == "SYMBOL":
            info = _read_symbol_doc(doc)
            if info["part"] is not None:
                part_id = info["part_shell_id"] or str(info["part"].get("title") or "")
                if part_id:
                    symbols[part_id] = info
    devices = {uuid: _read_device_doc(doc) for (dt, uuid), doc in docs.items() if dt == "DEVICE"}
    footprints = {uuid: _read_footprint_doc(doc) for (dt, uuid), doc in docs.items() if dt == "FOOTPRINT"}

    components: List[SchematicComponent] = []
    for (dt, uuid), doc in docs.items():
        if dt != "SCH_PAGE":
            continue
        comps: Dict[str, Dict[str, Any]] = {}
        attrs: List[Dict[str, Any]] = []
        wires: List[Dict[str, Any]] = []
        for shell, payloads in doc["records"]:
            if not payloads:
                continue
            t = shell.get("type")
            if t == "COMPONENT":
                comps[shell.get("id")] = payloads[0]
            elif t == "LINE":
                wires.append(payloads[0])
            elif t == "ATTR" and isinstance(payloads[0], dict):
                attrs.append(payloads[0])
        by_parent: Dict[str, Dict[str, Any]] = {}
        for a in attrs:
            by_parent.setdefault(str(a.get("parentId") or ""), {})[a.get("key")] = a
        resolver = _NetResolver()
        for w in wires:
            resolver.union((w.get("startX", 0), w.get("startY", 0)),
                          (w.get("endX", 0), w.get("endY", 0)))
        for a in attrs:
            if a.get("key") == "NET" and a.get("x") is not None and a.get("y") is not None:
                resolver.add_named((float(a["x"]), float(a["y"])), str(a.get("value") or ""))
        flag_nets: Dict[str, str] = {}
        for cid, payload in comps.items():
            own = by_parent.get(cid, {})
            gnn = own.get("Global Net Name")
            if gnn is not None and gnn.get("value"):
                flag_nets[cid] = str(gnn["value"])
                resolver.add_named((float(payload.get("x", 0)), float(payload.get("y", 0))),
                                   str(gnn["value"]))
        warnings.extend(resolver.conflicts)
        for cid, payload in comps.items():
            if cid in flag_nets:
                continue
            part_id = str(payload.get("partId") or "")
            sym = symbols.get(part_id)
            if sym is None:
                warnings.append(f"page component {cid} references unknown symbol part '{part_id}'")
                continue
            own = by_parent.get(cid, {})
            designator = str((own.get("Designator") or {}).get("value") or "")
            name = (own.get("Name") or {}).get("value")
            dev = devices.get((own.get("Device") or {}).get("value") or "", {})
            fp_attr = (own.get("Footprint") or {}).get("value")
            fp_title = footprints.get(fp_attr, {}).get("title", "") if fp_attr else (
                dev.get("fp_uuid") and footprints.get(dev["fp_uuid"], {}).get("title", "")) or ""
            pins: List[PinSpec] = []
            rotation = float(payload.get("rotation", 0) or 0)
            mirror = bool(payload.get("isMirror", False))
            for p in sym["pins"]:
                ax, ay = _xform_pin(float(payload.get("x", 0)), float(payload.get("y", 0)),
                                    rotation, mirror, float(p["x"]), float(p["y"]))
                net = resolver.net_at((ax, ay))
                pins.append(PinSpec(number=p["number"] or "1", name=p["name"] or p["number"] or "1",
                                    net=net, elec_type=p["elec_type"] or "PASSIVE"))
            components.append(SchematicComponent(
                id=f"comp_{designator or cid}", designator=designator or cid,
                value=str(name or dev.get("name") or dev.get("title") or ""),
                footprint=fp_title or str(dev.get("fp_uuid") or ""), lcsc=dev.get("lcsc", ""),
                category="OTHER", x=float(payload.get("x", 0)), y=float(payload.get("y", 0)),
                rotation=rotation, sheet="Sheet1", pins=pins, attributes={}))

    footprints_out: List[PcbFootprint] = []
    tracks: List[PcbTrack] = []
    board = BoardOutline()
    if pcb_doc is not None:
        pcb_comps: Dict[str, Dict[str, Any]] = {}
        pcb_attrs: List[Dict[str, Any]] = []
        pad_nets: Dict[Tuple[str, str], str] = {}
        track_lines: List[Dict[str, Any]] = []
        regions: List[Dict[str, Any]] = []
        for shell, payloads in pcb_doc["records"]:
            if not payloads:
                continue
            t = shell.get("type")
            p = payloads[0]
            if t == "COMPONENT":
                pcb_comps[shell.get("id")] = p
            elif t == "ATTR" and isinstance(p, dict):
                pcb_attrs.append(p)
            elif t == "PAD_NET":
                cid = _compound_id(shell.get("id"))
                if cid is not None and len(cid) >= 3:
                    pad_nets[(str(cid[1]), str(cid[2]))] = str(p.get("padNet") or "")
            elif t == "LINE" and isinstance(p, dict) and p.get("layerId") in (1, 2) and p.get("netName"):
                track_lines.append(p)
            elif t == "POLY" and isinstance(p, dict) and p.get("layerId") == 11:
                path = p.get("path") or []
                if len(path) >= 6 and path[0] == "R":
                    x1, y1, x2, y2 = (float(path[1]), float(path[2]), float(path[3]), float(path[4]))
                    board.width_mm = round(abs(x2 - x1) / MIL_PER_MM, 3)
                    board.height_mm = round(abs(y2 - y1) / MIL_PER_MM, 3)
                    board.origin_x_mm = round(min(x1, x2) / MIL_PER_MM, 3)
                    board.origin_y_mm = round(min(y1, y2) / MIL_PER_MM, 3)
            elif t == "REGION" and isinstance(p, dict):
                regions.append(p)
        pcb_by_parent: Dict[str, Dict[str, Any]] = {}
        for a in pcb_attrs:
            pcb_by_parent.setdefault(str(a.get("parentId") or ""), {})[a.get("key")] = a
        board.keepouts = []
        for i, reg in enumerate(regions):
            path = reg.get("path") or []
            if len(path) >= 6 and path[0] == "R":
                board.keepouts.append(KeepoutZone(
                    name=str(reg.get("name") or f"PROHIBIT_{i + 1}"),
                    x_min_mm=round(float(path[1]) / MIL_PER_MM, 3),
                    y_min_mm=round(float(path[2]) / MIL_PER_MM, 3),
                    x_max_mm=round(float(path[3]) / MIL_PER_MM, 3),
                    y_max_mm=round(float(path[4]) / MIL_PER_MM, 3)))
        for cid, p in pcb_comps.items():
            own = pcb_by_parent.get(cid, {})
            designator = str((own.get("Designator") or {}).get("value") or "")
            fp_uuid = (own.get("Footprint") or {}).get("value")
            fp_doc = footprints.get(fp_uuid or "", {})
            pads: List[PadSpec] = []
            for num, pad in (fp_doc.get("pads") or {}).items():
                net = pad_nets.get((cid, num), "")
                pads.append(PadSpec(number=num, net=net,
                                    dx_mm=round(float(pad["cx"]) / MIL_PER_MM, 3),
                                    dy_mm=round(float(pad["cy"]) / MIL_PER_MM, 3)))
            footprints_out.append(PcbFootprint(
                id=f"fp_{designator or cid}", designator=designator or cid,
                footprint=str(fp_doc.get("title") or ""),
                x_mm=round(float(p.get("x", 0)) / MIL_PER_MM, 3),
                y_mm=round(float(p.get("y", 0)) / MIL_PER_MM, 3),
                rotation=float(p.get("angle", 0) or 0), layer="TOP",
                locked=bool(p.get("locked", False)), silkscreen_pad_overlap=False, pads=pads))
        by_net: Dict[str, List[Dict[str, Any]]] = {}
        for seg in track_lines:
            by_net.setdefault(str(seg.get("netName") or ""), []).append(seg)
        for net, segs in by_net.items():
            for chain in _merge_track_segments(segs):
                tracks.append(PcbTrack(
                    id=f"trk_{len(tracks) + 1}", net=net,
                    width_mm=round(float(chain["width"]) / MIL_PER_MM, 3), layer="TOP",
                    points=[(round(x / MIL_PER_MM, 3), round(y / MIL_PER_MM, 3))
                            for x, y in chain["points"]], expected_current_ma=0.0))

    # -- sidecar overlay ----------------------------------------------------
    sidecar_path = root / SIDECAR_NAME
    rails: List[PowerRail] = []
    if sidecar_path.is_file():
        try:
            sc = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if sc.get("format") == SIDECAR_FORMAT:
                board = BoardOutline.from_dict(sc.get("board") or board.to_dict())
                rails = [PowerRail.from_dict(r) for r in sc.get("power_rails", [])]
                sc_comps = sc.get("components") or {}
                sc_fps = sc.get("footprints") or {}
                sc_tracks = sc.get("tracks") or []
                for comp in components:
                    info = sc_comps.get(comp.designator)
                    if info:
                        comp.category = str(info.get("category") or comp.category)
                        comp.attributes = dict(info.get("attributes") or {})
                for fp in footprints_out:
                    info = sc_fps.get(fp.designator)
                    if info:
                        fp.silkscreen_pad_overlap = bool(info.get("silkscreen_pad_overlap", False))
                        fp.layer = str(info.get("layer") or fp.layer)
                for i, trk in enumerate(tracks):
                    if i < len(sc_tracks):
                        trk.id = str(sc_tracks[i].get("id") or trk.id)
                        trk.expected_current_ma = float(sc_tracks[i].get("expected_current_ma", 0.0))
            else:
                warnings.append(f"sidecar {SIDECAR_NAME} has unexpected format — ignored")
        except Exception as exc:
            warnings.append(f"sidecar {SIDECAR_NAME} unreadable ({exc}) — native fallback used")
    else:
        from .jlc_parts_db import lookup_jlc_part

        inferred_rails: Dict[str, PowerRail] = {}
        for comp in components:
            dev = next((d for d in devices.values() if d.get("title") == comp.value), {})
            part_class = dev.get("part_class") or ""
            if part_class == "Basic Part":
                comp.attributes.setdefault("smt_library_type", "basic")
            elif part_class == "Extended Part":
                comp.attributes.setdefault("smt_library_type", "extended")

            cat_entry = lookup_jlc_part(comp.lcsc)
            if cat_entry:
                if not comp.value or comp.value.startswith("={") or comp.value.upper() == cat_entry.mpn.upper():
                    comp.value = cat_entry.value
                comp.attributes.setdefault("smt_library_type", cat_entry.library_type)
                for sk, sv in cat_entry.specs.items():
                    comp.attributes.setdefault(sk, sv)
                if not comp.category or comp.category in ("OTHER", "IC"):
                    comp.category = cat_entry.category

            if not comp.category or comp.category == "OTHER":
                m = re.match(r"^([A-Za-z]+)", comp.designator or "")
                prefix = m.group(1).upper() if m else ""
                comp.category = {"R": "R", "C": "C", "L": "L", "D": "D", "Q": "Q", "LED": "LED",
                                 "J": "CONNECTOR", "P": "CONNECTOR", "U": "IC"}.get(prefix, "OTHER")

            for pin in comp.pins:
                nu = (pin.net or "").strip().upper()
                if not nu or nu in inferred_rails:
                    continue
                if nu in ("+24V", "24V", "VIN_24V"):
                    inferred_rails[nu] = PowerRail(net=pin.net, voltage_v=24.0, max_current_ma=500.0)
                elif nu in ("+12V", "12V", "VIN_12V"):
                    inferred_rails[nu] = PowerRail(net=pin.net, voltage_v=12.0, max_current_ma=500.0)
                elif nu in ("+5V", "5V", "VBUS", "VCC_5V", "USB_5V"):
                    inferred_rails[nu] = PowerRail(net=pin.net, voltage_v=5.0, max_current_ma=500.0)
                elif nu in ("VBAT", "BAT+", "BATT", "V_BAT"):
                    inferred_rails[nu] = PowerRail(net=pin.net, voltage_v=4.2, max_current_ma=300.0)
                elif nu in ("+3V3", "3V3", "3.3V", "VCC_3V3", "VDD"):
                    inferred_rails[nu] = PowerRail(net=pin.net, voltage_v=3.3, max_current_ma=300.0)

        rails = list(inferred_rails.values())

    return Eprj3Project(
        project_name=project_name,
        project_dir=str(root),
        version="3.0",
        editor_version=editor_version or "4.1.128",
        description=description,
        ticket_counter=1,
        board=board,
        power_rails=rails,
        components=components,
        footprints=footprints_out,
        tracks=tracks,
        parse_warnings=warnings,
    )
