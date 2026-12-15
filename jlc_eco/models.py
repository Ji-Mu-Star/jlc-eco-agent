"""
Core Domain Models for JLC-CircuitGuard & AutoECO (.eprj3 + CLI/MCP).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class PinSpec:
    number: str
    name: str
    net: str = ""
    elec_type: str = "PASSIVE"  # POWER_IN, POWER_OUT, GND, IO, I2C_SDA, I2C_SCL, USB_CC, RESET, PASSIVE

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PinSpec":
        return cls(
            number=str(data.get("number", "1")),
            name=str(data.get("name", data.get("number", "1"))),
            net=str(data.get("net", "")),
            elec_type=str(data.get("elec_type", "PASSIVE")),
        )


@dataclass
class SchematicComponent:
    id: str
    designator: str
    value: str
    footprint: str
    lcsc: str = ""
    category: str = "OTHER"  # R, C, L, LDO, DCDC, MCU, SENSOR, CONNECTOR, CRYSTAL, OTHER
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    sheet: str = "Main"
    pins: List[PinSpec] = field(default_factory=list)
    attributes: Dict[str, Any] = field(default_factory=dict)

    def get_pin(self, pin_key: str) -> Optional[PinSpec]:
        for p in self.pins:
            if p.number == pin_key or p.name.upper() == pin_key.upper():
                return p
        return None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["pins"] = [p.to_dict() for p in self.pins]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SchematicComponent":
        pins = [PinSpec.from_dict(p) for p in data.get("pins", [])]
        return cls(
            id=str(data.get("id", f"comp_{data.get('designator', 'X')}")),
            designator=str(data.get("designator", "U?")),
            value=str(data.get("value", "")),
            footprint=str(data.get("footprint", "")),
            lcsc=str(data.get("lcsc", "")),
            category=str(data.get("category", "OTHER")),
            x=float(data.get("x", 0.0)),
            y=float(data.get("y", 0.0)),
            rotation=float(data.get("rotation", 0.0)),
            sheet=str(data.get("sheet", "Main")),
            pins=pins,
            attributes=dict(data.get("attributes", {})),
        )


@dataclass
class PadSpec:
    number: str
    net: str = ""
    dx_mm: float = 0.0
    dy_mm: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PadSpec":
        return cls(
            number=str(data.get("number", "1")),
            net=str(data.get("net", "")),
            dx_mm=float(data.get("dx_mm", 0.0)),
            dy_mm=float(data.get("dy_mm", 0.0)),
        )


@dataclass
class PcbFootprint:
    id: str
    designator: str
    footprint: str
    x_mm: float
    y_mm: float
    rotation: float = 0.0
    layer: str = "TOP"
    locked: bool = False
    silkscreen_pad_overlap: bool = False
    pads: List[PadSpec] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["pads"] = [p.to_dict() for p in self.pads]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PcbFootprint":
        pads = [PadSpec.from_dict(p) for p in data.get("pads", [])]
        return cls(
            id=str(data.get("id", f"fp_{data.get('designator', 'X')}")),
            designator=str(data.get("designator", "U?")),
            footprint=str(data.get("footprint", "")),
            x_mm=float(data.get("x_mm", 10.0)),
            y_mm=float(data.get("y_mm", 10.0)),
            rotation=float(data.get("rotation", 0.0)),
            layer=str(data.get("layer", "TOP")),
            locked=bool(data.get("locked", False)),
            silkscreen_pad_overlap=bool(data.get("silkscreen_pad_overlap", False)),
            pads=pads,
        )


@dataclass
class PcbTrack:
    id: str
    net: str
    width_mm: float
    layer: str = "TOP"
    points: List[Tuple[float, float]] = field(default_factory=list)
    expected_current_ma: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "net": self.net,
            "width_mm": self.width_mm,
            "layer": self.layer,
            "points": [[pt[0], pt[1]] for pt in self.points],
            "expected_current_ma": self.expected_current_ma,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PcbTrack":
        pts = [(float(p[0]), float(p[1])) for p in data.get("points", [])]
        return cls(
            id=str(data.get("id", "trk_1")),
            net=str(data.get("net", "")),
            width_mm=float(data.get("width_mm", 0.254)),
            layer=str(data.get("layer", "TOP")),
            points=pts,
            expected_current_ma=float(data.get("expected_current_ma", 0.0)),
        )


@dataclass
class KeepoutZone:
    name: str
    x_min_mm: float
    y_min_mm: float
    x_max_mm: float
    y_max_mm: float

    def contains(self, x: float, y: float) -> bool:
        return self.x_min_mm <= x <= self.x_max_mm and self.y_min_mm <= y <= self.y_max_mm

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "KeepoutZone":
        return cls(
            name=str(data.get("name", "Keepout")),
            x_min_mm=float(data.get("x_min_mm", 0.0)),
            y_min_mm=float(data.get("y_min_mm", 0.0)),
            x_max_mm=float(data.get("x_max_mm", 0.0)),
            y_max_mm=float(data.get("y_max_mm", 0.0)),
        )


@dataclass
class BoardOutline:
    width_mm: float = 60.0
    height_mm: float = 40.0
    origin_x_mm: float = 0.0
    origin_y_mm: float = 0.0
    copper_oz: float = 1.0
    layers: int = 2
    keepouts: List[KeepoutZone] = field(default_factory=list)

    def in_bounds(self, x: float, y: float, margin_mm: float = 1.0) -> bool:
        return (
            self.origin_x_mm + margin_mm <= x <= self.origin_x_mm + self.width_mm - margin_mm
            and self.origin_y_mm + margin_mm <= y <= self.origin_y_mm + self.height_mm - margin_mm
        )

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["keepouts"] = [k.to_dict() for k in self.keepouts]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BoardOutline":
        keepouts = [KeepoutZone.from_dict(k) for k in data.get("keepouts", [])]
        return cls(
            width_mm=float(data.get("width_mm", 60.0)),
            height_mm=float(data.get("height_mm", 40.0)),
            origin_x_mm=float(data.get("origin_x_mm", 0.0)),
            origin_y_mm=float(data.get("origin_y_mm", 0.0)),
            copper_oz=float(data.get("copper_oz", 1.0)),
            layers=int(data.get("layers", 2)),
            keepouts=keepouts,
        )


@dataclass
class PowerRail:
    net: str
    voltage_v: float
    max_current_ma: float = 200.0
    source: str = "EXTERNAL"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PowerRail":
        return cls(
            net=str(data.get("net", "VCC")),
            voltage_v=float(data.get("voltage_v", 3.3)),
            max_current_ma=float(data.get("max_current_ma", 200.0)),
            source=str(data.get("source", "EXTERNAL")),
        )


@dataclass
class Eprj3Project:
    project_name: str
    project_dir: str = ""
    version: str = "3.0"
    editor_version: str = "4.1.118"
    description: str = ""
    ticket_counter: int = 1
    board: BoardOutline = field(default_factory=BoardOutline)
    power_rails: List[PowerRail] = field(default_factory=list)
    components: List[SchematicComponent] = field(default_factory=list)
    footprints: List[PcbFootprint] = field(default_factory=list)
    tracks: List[PcbTrack] = field(default_factory=list)
    parse_warnings: List[str] = field(default_factory=list)

    def get_component(self, designator: str) -> Optional[SchematicComponent]:
        for c in self.components:
            if c.designator.upper() == designator.upper():
                return c
        return None

    def get_footprint(self, designator: str) -> Optional[PcbFootprint]:
        for fp in self.footprints:
            if fp.designator.upper() == designator.upper():
                return fp
        return None

    def get_rail(self, net_name: str) -> Optional[PowerRail]:
        for r in self.power_rails:
            if r.net.upper() == net_name.upper():
                return r
        return None

    def build_netlist(self) -> Dict[str, List[str]]:
        nets: Dict[str, List[str]] = {}
        for comp in self.components:
            for pin in comp.pins:
                if pin.net:
                    nets.setdefault(pin.net, []).append(f"{comp.designator}.{pin.number}({pin.name})")
        return nets

    def clone(self) -> "Eprj3Project":
        return Eprj3Project.from_dict(self.to_dict())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_name": self.project_name,
            "project_dir": self.project_dir,
            "version": self.version,
            "editor_version": self.editor_version,
            "description": self.description,
            "ticket_counter": self.ticket_counter,
            "board": self.board.to_dict(),
            "power_rails": [r.to_dict() for r in self.power_rails],
            "components": [c.to_dict() for c in self.components],
            "footprints": [f.to_dict() for f in self.footprints],
            "tracks": [t.to_dict() for t in self.tracks],
            "parse_warnings": list(self.parse_warnings),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Eprj3Project":
        return cls(
            project_name=str(data.get("project_name", "UntitledProject")),
            project_dir=str(data.get("project_dir", "")),
            version=str(data.get("version", "3.0")),
            editor_version=str(data.get("editor_version", "4.1.118")),
            description=str(data.get("description", "")),
            ticket_counter=int(data.get("ticket_counter", 1)),
            board=BoardOutline.from_dict(data.get("board", {})),
            power_rails=[PowerRail.from_dict(r) for r in data.get("power_rails", [])],
            components=[SchematicComponent.from_dict(c) for c in data.get("components", [])],
            footprints=[PcbFootprint.from_dict(f) for f in data.get("footprints", [])],
            tracks=[PcbTrack.from_dict(t) for t in data.get("tracks", [])],
            parse_warnings=list(data.get("parse_warnings", [])),
        )


@dataclass
class AuditFinding:
    rule_id: str
    severity: str  # CRITICAL, WARNING, INFO
    category: str  # THERMAL, ELECTRICAL_MARGIN, PROTOCOL_BUS, PCB_DFM, JLCPCB_SMT_COST
    title: str
    description: str
    affected_items: List[str] = field(default_factory=list)
    metric_value: str = ""
    threshold_limit: str = ""
    suggested_fix: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    project_name: str
    health_score: int
    critical_count: int
    warning_count: int
    info_count: int
    extended_parts_count: int
    estimated_smt_feeder_fee_cny: float
    potential_smt_savings_cny: float
    findings: List[AuditFinding] = field(default_factory=list)
    power_summary: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def passed_clean(self) -> bool:
        return self.critical_count == 0 and self.warning_count == 0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["passed_clean"] = self.passed_clean
        d["findings"] = [f.to_dict() for f in self.findings]
        return d


@dataclass
class EcoAction:
    op: str  # UPDATE_COMPONENT, ADD_COMPONENT, REMOVE_COMPONENT, CONNECT_PIN_NET, MOVE_FOOTPRINT, RESIZE_TRACK, FIX_SILKSCREEN, SET_POWER_RAIL
    target: str
    params: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EcoAction":
        return cls(
            op=str(data.get("op", "")).upper(),
            target=str(data.get("target", "")),
            params=dict(data.get("params", {})),
            reason=str(data.get("reason", "")),
        )


@dataclass
class BlockedActionError:
    code: str  # LOCKED_VIOLATION, OUT_OF_BOUNDS, KEEPOUT_INTRUSION, POWER_GND_SHORT, HALLUCINATED_PIN, UNKNOWN_TARGET
    action: EcoAction
    message: str
    remediation: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "action": self.action.to_dict(),
            "message": self.message,
            "remediation": self.remediation,
        }
