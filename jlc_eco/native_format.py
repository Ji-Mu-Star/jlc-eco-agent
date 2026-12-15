"""
Native lceda-pro (EasyEDA Pro V4.1.x) record-stream format layer.

Every line of .esch2 / .epcb2 / .ecfg is one log record::

    shell||payload_1|payload_2|...|

* ``shell`` is a small JSON object carrying ``type``, ``ticket`` and (usually) ``id``.
* Payload segments are JSON values separated by ``|``. A payload may contain
  ``|`` characters *inside* JSON strings, so lines must be parsed with a
  streaming ``json.JSONDecoder.raw_decode`` loop — never with ``str.split("|")``.
* ``ticket`` is project-global and monotonically increasing; zIndex is
  document-local.

The authoritative format reference is the installed client
(``lceda-pro doc format --class-name <T>``). The constants below were captured
from real v4.1.128 editor output (the ``555-practice`` reference project,
which stays untouched) and every generated file is cross-checked with the
official ``lceda-pro format validate --file <path>`` command.

Connectivity fact used by the reader: a pin's electrical connection point is
its **base** coordinate ``(x, y)``; the pin graphic extends from the base to
``base + length * dir(rotation)`` (rot 0 = +x, 90 = +y, 180 = -x, 270 = -y).
Net-flag (GND / power) symbols place their single pin base at the component
origin, so a flag's connection anchor is the component position itself.
"""
from __future__ import annotations

import json
import time
import uuid as _uuid
from typing import Any, Optional, Tuple

EDITOR_VERSION = "4.1.128"
CLIENT_ID = "jlc-eco-agent"
ECFG_DOC_CLIENT = "a010a154a010a154"  # .ecfg DOCHEAD client id used by real editor files

MM_PER_MIL = 0.0254
MIL_PER_MM = 1.0 / MM_PER_MIL


class Eprj3FormatError(Exception):
    """Raised when a native design file cannot be parsed or written correctly."""


def new_uuid16() -> str:
    return _uuid.uuid4().hex[:16]


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def format_log_record(shell: dict, *payloads: Any) -> str:
    """Serialize one log record line (``shell||p1|p2|...|``)."""
    return json_dumps(shell) + "||" + "|".join(json_dumps(p) for p in payloads) + "|"


def parse_log_record_line(
    line: str, *, source: str = "<line>", strict: bool = False, warnings: Optional[list] = None
) -> Optional[Tuple[dict, list]]:
    """Parse one record line into ``(shell, payloads)``.

    Blank lines return None. Malformed lines raise :class:`Eprj3FormatError` in
    strict mode; in tolerant mode they append a warning and return None.
    """
    body = line.strip()
    if not body:
        return None
    if body.endswith("|"):
        body = body[:-1]
    marker = body.find("||")
    if marker < 0:
        msg = f"{source}: record missing '||' separator"
        if strict:
            raise Eprj3FormatError(msg)
        if warnings is not None:
            warnings.append(msg)
        return None
    try:
        shell = json.loads(body[:marker])
    except json.JSONDecodeError as exc:
        msg = f"{source}: malformed record shell: {exc}"
        if strict:
            raise Eprj3FormatError(msg) from exc
        if warnings is not None:
            warnings.append(msg)
        return None
    rest = body[marker + 2:]
    decoder = json.JSONDecoder()
    payloads: list = []
    idx = 0
    while True:
        while idx < len(rest) and rest[idx] == "|":
            idx += 1
        if idx >= len(rest):
            break
        try:
            obj, end = decoder.raw_decode(rest, idx)
        except json.JSONDecodeError as exc:
            msg = f"{source}: malformed payload segment: {exc}"
            if strict:
                raise Eprj3FormatError(msg) from exc
            if warnings is not None:
                warnings.append(msg)
            break
        payloads.append(obj)
        idx = end
    return shell, payloads


class TicketAllocator:
    """Project-global monotonic ticket counter."""

    def __init__(self, start: int = 1) -> None:
        self._counter = start - 1

    def take(self) -> int:
        self._counter += 1
        return self._counter

    @property
    def value(self) -> int:
        return self._counter


def dochead(
    doc_type: str,
    uuid: str,
    ticket: int,
    *,
    client: str = CLIENT_ID,
    update_time: Optional[int] = None,
) -> str:
    """Full DOCHEAD record used by .esch2/.epcb2 documents."""
    t = int(time.time() * 1000) if update_time is None else update_time
    return format_log_record(
        {"type": "DOCHEAD", "ticket": ticket},
        {
            "docType": doc_type,
            "client": client,
            "uuid": uuid,
            "updateTime": t,
            "version": str(t),
            "editVersion": EDITOR_VERSION,
            "user": {},
        },
    )


def dochead_slim(doc_type: str, uuid: str, ticket: int, *, client: str = ECFG_DOC_CLIENT) -> str:
    """Slim DOCHEAD record used by .ecfg files (no version/user fields)."""
    return format_log_record(
        {"type": "DOCHEAD", "ticket": ticket},
        {"docType": doc_type, "uuid": uuid, "client": client},
    )


def _layer(layer_id: int, layer_type: str, layer_name: str, active: str, inactive: str) -> dict:
    return {
        "layerType": layer_type,
        "layerName": layer_name,
        "use": True,
        "show": True,
        "locked": False,
        "activeColor": active,
        "activateTransparency": 1,
        "inactiveColor": inactive,
        "inactiveTransparency": 1,
    }


FOOTPRINT_LAYERS: list = [
    _layer(1, "TOP", "Top Layer", "#FF0000", "#7F0000"),
    _layer(2, "BOTTOM", "Bottom Layer", "#0000FF", "#00007F"),
    _layer(3, "TOP_SILK", "Top Silkscreen Layer", "#FFCC00", "#7F6600"),
    _layer(4, "BOT_SILK", "Bottom Silkscreen Layer", "#66CC33", "#336619"),
    _layer(7, "TOP_PASTE_MASK", "Top Paste Mask Layer", "#808080", "#404040"),
    _layer(8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", "#800000", "#400000"),
    _layer(5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", "#800080", "#400040"),
    _layer(6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", "#AA00FF", "#55007F"),
    _layer(13, "DOCUMENT", "Document Layer", "#FFFFFF", "#7F7F7F"),
    _layer(11, "OUTLINE", "Board Outline Layer", "#FF00FF", "#7F007F"),
    _layer(12, "MULTI", "Multi-Layer", "#C0C0C0", "#606060"),
    _layer(9, "TOP_ASSEMBLY", "Top Assembly Layer", "#33CC99", "#19664C"),
    _layer(10, "BOT_ASSEMBLY", "Bottom Assembly Layer", "#5555FF", "#2A2A7F"),
    _layer(14, "MECHANICAL", "Mechanical Layer", "#F022F0", "#781178"),
    _layer(52, "COMPONENT_MODEL", "Component Model Layer", "#FFFFFF", "#7F7F7F"),
    _layer(48, "COMPONENT_SHAPE", "Component Shape Layer", "#00CCCC", "#006666"),
    _layer(51, "PIN_FLOATING", "Pin Floating Layer", "#FF99FF", "#7F4C7F"),
    _layer(49, "COMPONENT_MARKING", "Component Marking Layer", "#66FFCC", "#337F66"),
    _layer(50, "PIN_SOLDERING", "Pin Soldering Layer", "#CC9999", "#664C4C"),
]

# layerIds in the exact order they appear in real v4.1.128 FOOTPRINT docs
FOOTPRINT_LAYER_IDS: list = [1, 2, 3, 4, 7, 8, 5, 6, 13, 11, 12, 9, 10, 14, 52, 48, 51, 49, 50]

CANVAS_SCH = {"originX": 0, "originY": 0, "yAxisDirection": "up"}
CANVAS_FP = {
    "originX": 0,
    "originY": 0,
    "unit": "mm",
    "gridXSize": 10,
    "gridYSize": 10,
    "snapXSize": 0.5,
    "snapYSize": 0.5,
    "gridType": "NONE",
    "multiGridType": "NONE",
    "highlightValue": 0.5,
    "layerBrightness": "NORMAL",
}


def attr_sch_full(
    parent_id: Optional[str],
    key: str,
    value: Any,
    z: int,
    *,
    part_id: Optional[str] = None,
    x: Optional[float] = None,
    y: Optional[float] = None,
    align: Optional[str] = "LEFT_BOTTOM",
    key_visible: Optional[bool] = None,
    value_visible: Optional[bool] = None,
) -> dict:
    """Page/symbol 'rich' ATTR payload (Symbol / Designator style)."""
    return {
        "partId": part_id,
        "groupId": "",
        "locked": False,
        "zIndex": z,
        "parentId": parent_id,
        "key": key,
        "value": value,
        "keyVisible": key_visible,
        "valueVisible": value_visible,
        "x": x,
        "y": y,
        "rotation": 0,
        "color": None,
        "fillColor": None,
        "fontFamily": None,
        "fontSize": None,
        "strikeout": False,
        "underline": False,
        "italic": False,
        "fontWeight": False,
        "align": align,
        "version": "2.0",
        "yAxisDirection": "up",
    }


def attr_sch_light(
    parent_id: Optional[str],
    key: str,
    value: Any,
    z: int,
    *,
    align: Optional[str] = None,
    key_visible: Optional[bool] = None,
    value_visible: Optional[bool] = None,
) -> dict:
    """Page 'light' ATTR payload (Device / Unique ID / LCSC ... style)."""
    return {
        "x": None,
        "y": None,
        "rotation": None,
        "color": None,
        "fontFamily": None,
        "fontSize": None,
        "fontWeight": None,
        "italic": None,
        "underline": None,
        "align": align,
        "value": value,
        "keyVisible": key_visible,
        "valueVisible": value_visible,
        "key": key,
        "fillColor": None,
        "parentId": parent_id,
        "zIndex": z,
        "yAxisDirection": "up",
    }


def attr_net_label(parent_id: str, net: str, x: float, y: float, z: int, rotation: int = 0) -> dict:
    """Page NET label ATTR payload."""
    return {
        "x": x,
        "y": y,
        "rotation": rotation,
        "color": None,
        "fontFamily": None,
        "fontSize": None,
        "fontWeight": None,
        "italic": None,
        "underline": None,
        "strikeout": None,
        "align": "LEFT_BOTTOM",
        "value": net,
        "keyVisible": False,
        "valueVisible": True,
        "key": "NET",
        "fillColor": None,
        "parentId": parent_id,
        "zIndex": z,
        "locked": False,
        "yAxisDirection": "up",
    }


def attr_fp(
    key: str,
    value: Any,
    z: int,
    *,
    parent_id: str = "",
    value_visible: bool = False,
) -> dict:
    """Footprint-doc ATTR payload (Footprint / Designator)."""
    return {
        "groupId": 0,
        "parentId": parent_id,
        "layerId": 3,
        "x": None,
        "y": None,
        "key": key,
        "value": value,
        "keyVisible": False,
        "valueVisible": value_visible,
        "fontFamily": "default",
        "fontSize": 67.5,
        "strokeWidth": 6,
        "bold": False,
        "italic": False,
        "origin": "LEFT_BOTTOM",
        "angle": 0,
        "reverse": False,
        "expansion": 0,
        "mirror": False,
        "locked": False,
        "zIndex": z,
    }


def attr_pcb(
    parent_id: str,
    key: str,
    value: Any,
    z: int,
    *,
    x: Optional[float] = None,
    y: Optional[float] = None,
    value_visible: bool = False,
) -> dict:
    """PCB-doc component ATTR payload (Footprint / Designator / Device)."""
    return {
        "partitionId": "",
        "groupID": 0,
        "parentId": parent_id,
        "layerId": 3,
        "x": x,
        "y": y,
        "key": key,
        "value": value,
        "keyVisible": False,
        "valueVisible": value_visible,
        "fontFamily": "default",
        "fontSize": 45,
        "strokeWidth": 6,
        "bold": 0,
        "italic": 0,
        "origin": "LEFT_BOTTOM",
        "angle": 0,
        "reverse": False,
        "expansion": 0,
        "mirror": False,
        "locked": False,
        "zIndex": z,
        "specialColor": None,
    }
