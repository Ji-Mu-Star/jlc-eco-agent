"""
Native EasyEDA Pro `.eprj3` Folder-Based Project Parser & Transactional Writer.

Supports the modern EasyEDA Pro V3/V4 folder architecture:
  ProjectDir/
  ├── <ProjectName>.eprj3           # JSON project metadata & index
  ├── sch/<SchemTitle>/<Sheet>.esch2 # Log-structured shell||payload| or JSONL schematic records
  ├── sch/<SchemTitle>/<Schem>.ecfg  # Schematic design rules & net classes
  └── pcb/<BoardTitle>.epcb2         # Log-structured shell||payload| or JSONL PCB layout records
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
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


class Eprj3FormatError(Exception):
    """Raised when an .eprj3 / .esch2 / .epcb2 file fails strict structural validation."""


def _short_uuid(seed: str) -> str:
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:16]


def format_log_record(shell: Dict[str, Any], payload: Dict[str, Any]) -> str:
    """
    Serialize an atomic record using EasyEDA Pro's `shell||payload|` log record convention.
    Example:
      {"type": "DOCHEAD", "ticket": 1}||{"docType": "SCH_PAGE", "uuid": "4a2b1c3d4e5f6a7b"}|
    """
    shell_json = json.dumps(shell, ensure_ascii=False, separators=(",", ":"))
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"{shell_json}||{payload_json}|"


def parse_log_record_line(line: str, line_no: int = 0) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Parse either:
      1) EasyEDA Pro shell||payload| format: `{"type":...}||{"docType":...}|`
      2) Pure JSONL record format: `{"type":..., "docType":...}`
    """
    stripped = line.strip()
    if not stripped:
        return {}, {}

    if "||" in stripped:
        if stripped.endswith("|"):
            stripped_body = stripped[:-1]
        else:
            stripped_body = stripped
        parts = stripped_body.split("||", 1)
        if len(parts) != 2:
            raise Eprj3FormatError(f"Line {line_no}: Invalid shell||payload delimiter")
        try:
            shell = json.loads(parts[0])
            payload = json.loads(parts[1])
        except json.JSONDecodeError as exc:
            raise Eprj3FormatError(f"Line {line_no}: Malformed JSON in shell||payload record: {exc}") from exc
        if not isinstance(shell, dict) or not isinstance(payload, dict):
            raise Eprj3FormatError(f"Line {line_no}: Record shell and payload must be JSON objects")
        return shell, payload

    # Fallback: single JSON object line
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise Eprj3FormatError(f"Line {line_no}: Malformed JSON record: {exc}") from exc
    if not isinstance(obj, dict):
        raise Eprj3FormatError(f"Line {line_no}: Record must be a JSON object")
    shell = {
        "type": obj.get("type", "UNKNOWN"),
        "id": obj.get("id", ""),
        "ticket": obj.get("ticket", 1),
    }
    payload = {k: v for k, v in obj.items() if k not in ("type", "ticket")}
    return shell, payload


def load_eprj3_project(project_path: str | Path, strict: bool = False) -> Eprj3Project:
    """
    Load an `.eprj3` folder (or direct path to `<Name>.eprj3`) into an `Eprj3Project` semantic model.
    """
    p = Path(project_path).resolve()
    if p.is_file() and p.suffix.lower() == ".eprj3":
        project_dir = p.parent
        root_file = p
    elif p.is_dir():
        project_dir = p
        eprj3_files = sorted(project_dir.glob("*.eprj3"))
        if not eprj3_files:
            raise Eprj3FormatError(f"No *.eprj3 index file found in directory: {project_dir}")
        root_file = eprj3_files[0]
    else:
        raise Eprj3FormatError(f"Project path does not exist or is not an .eprj3 project: {p}")

    try:
        root_meta = json.loads(root_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise Eprj3FormatError(f"Failed to parse root .eprj3 JSON ({root_file}): {exc}") from exc

    project_name = str(root_meta.get("projectName", root_file.stem))
    version = str(root_meta.get("formatVersion", root_meta.get("version", "3.0")))
    editor_version = str(root_meta.get("editorVersion", "4.1.118"))
    description = str(root_meta.get("description", ""))
    max_ticket = int(root_meta.get("ticketCounter", 1))

    warnings: List[str] = []
    components: List[SchematicComponent] = []
    power_rails: List[PowerRail] = [
        PowerRail.from_dict(r) for r in root_meta.get("powerRails", [])
    ]
    board = BoardOutline.from_dict(root_meta.get("boardOutline", {}))
    footprints: List[PcbFootprint] = []
    tracks: List[PcbTrack] = []

    # Discover schematic sheets (.esch2)
    sch_files: List[Path] = []
    for rel in root_meta.get("schematics", []):
        candidate = project_dir / rel
        if candidate.is_file():
            sch_files.append(candidate)
    if not sch_files and (project_dir / "sch").is_dir():
        sch_files = sorted((project_dir / "sch").rglob("*.esch2"))

    for sch_file in sch_files:
        lines = sch_file.read_text(encoding="utf-8").splitlines()
        for idx, raw_line in enumerate(lines, start=1):
            if not raw_line.strip():
                continue
            try:
                shell, payload = parse_log_record_line(raw_line, line_no=idx)
            except Eprj3FormatError as err:
                if strict:
                    raise
                warnings.append(f"{sch_file.name}:{err}")
                continue

            rec_type = str(shell.get("type", "")).upper()
            ticket = int(shell.get("ticket", 1))
            max_ticket = max(max_ticket, ticket)

            if rec_type == "COMPONENT":
                comp_data = dict(payload)
                if "id" not in comp_data and shell.get("id"):
                    comp_data["id"] = shell["id"]
                # Normalize EasyEDA Pro native nested attributes if present
                if "props" in comp_data and isinstance(comp_data["props"], dict):
                    props = comp_data["props"]
                    comp_data.setdefault("designator", props.get("Designator", props.get("designator", "U?")))
                    comp_data.setdefault("value", props.get("Value", props.get("value", "")))
                    comp_data.setdefault("footprint", props.get("Footprint", props.get("footprint", "")))
                    comp_data.setdefault("lcsc", props.get("Supplier Part", props.get("LCSC", "")))
                components.append(SchematicComponent.from_dict(comp_data))
            elif rec_type == "POWER_RAIL":
                rail = PowerRail.from_dict(payload)
                if not any(r.net.upper() == rail.net.upper() for r in power_rails):
                    power_rails.append(rail)

    # Discover PCB layout files (.epcb2)
    pcb_files: List[Path] = []
    for rel in root_meta.get("pcbs", []):
        candidate = project_dir / rel
        if candidate.is_file():
            pcb_files.append(candidate)
    if not pcb_files and (project_dir / "pcb").is_dir():
        pcb_files = sorted((project_dir / "pcb").rglob("*.epcb2"))

    for pcb_file in pcb_files:
        lines = pcb_file.read_text(encoding="utf-8").splitlines()
        for idx, raw_line in enumerate(lines, start=1):
            if not raw_line.strip():
                continue
            try:
                shell, payload = parse_log_record_line(raw_line, line_no=idx)
            except Eprj3FormatError as err:
                if strict:
                    raise
                warnings.append(f"{pcb_file.name}:{err}")
                continue

            rec_type = str(shell.get("type", "")).upper()
            ticket = int(shell.get("ticket", 1))
            max_ticket = max(max_ticket, ticket)

            if rec_type in ("BOARD", "BOARD_OUTLINE"):
                board = BoardOutline.from_dict(payload)
            elif rec_type == "KEEPOUT":
                kz = KeepoutZone.from_dict(payload)
                board.keepouts.append(kz)
            elif rec_type in ("FOOTPRINT", "COMPONENT"):
                fp_data = dict(payload)
                if "id" not in fp_data and shell.get("id"):
                    fp_data["id"] = shell["id"]
                footprints.append(PcbFootprint.from_dict(fp_data))
            elif rec_type in ("TRACK", "WIRE"):
                trk_data = dict(payload)
                if "id" not in trk_data and shell.get("id"):
                    trk_data["id"] = shell["id"]
                tracks.append(PcbTrack.from_dict(trk_data))

    return Eprj3Project(
        project_name=project_name,
        project_dir=str(project_dir),
        version=version,
        editor_version=editor_version,
        description=description,
        ticket_counter=max_ticket,
        board=board,
        power_rails=power_rails,
        components=components,
        footprints=footprints,
        tracks=tracks,
        parse_warnings=warnings,
    )


def save_eprj3_project(project: Eprj3Project, target_dir: str | Path) -> Path:
    """
    Atomically write an `Eprj3Project` to disk in authentic `.eprj3` directory layout
    with incremented logical clock (`ticket`) records.
    """
    out_dir = Path(target_dir).resolve()
    parent_dir = out_dir.parent
    parent_dir.mkdir(parents=True, exist_ok=True)

    staging_dir = Path(tempfile.mkdtemp(prefix=".eprj3_stage_", dir=str(parent_dir)))
    try:
        ticket = project.ticket_counter + 1
        sch_rel = "sch/Main/Sheet1.esch2"
        ecfg_rel = "sch/Main/Main.ecfg"
        pcb_rel = "pcb/Board1.epcb2"

        (staging_dir / "sch" / "Main").mkdir(parents=True, exist_ok=True)
        (staging_dir / "pcb").mkdir(parents=True, exist_ok=True)

        # 1. Write schematic sheet (.esch2)
        sch_lines: List[str] = [
            format_log_record(
                {"type": "DOCHEAD", "ticket": ticket},
                {"docType": "SCH_PAGE", "uuid": _short_uuid(f"{project.project_name}_sch"), "title": "Sheet1"},
            ),
            format_log_record(
                {"type": "META", "ticket": ticket},
                {"editorVersion": project.editor_version, "grid": 10, "unit": "0.01inch"},
            ),
        ]
        for rail in project.power_rails:
            ticket += 1
            sch_lines.append(
                format_log_record(
                    {"type": "POWER_RAIL", "id": f"rail_{rail.net}", "ticket": ticket},
                    rail.to_dict(),
                )
            )
        for comp in project.components:
            ticket += 1
            sch_lines.append(
                format_log_record(
                    {"type": "COMPONENT", "id": comp.id, "ticket": ticket},
                    comp.to_dict(),
                )
            )
        # Emit explicit NET summary records for transparent Git diffs
        for net_name, endpoints in sorted(project.build_netlist().items()):
            ticket += 1
            sch_lines.append(
                format_log_record(
                    {"type": "NET", "id": f"net_{net_name}", "ticket": ticket},
                    {"net": net_name, "endpoints": endpoints},
                )
            )

        (staging_dir / sch_rel).write_text("\n".join(sch_lines) + "\n", encoding="utf-8")

        # 2. Write schematic rule config (.ecfg)
        ecfg_payload = {
            "docType": "SCH_CONFIG",
            "ercStrict": True,
            "netClasses": {
                "POWER": [r.net for r in project.power_rails] + ["GND"],
                "I2C": ["I2C_SDA", "I2C_SCL", "SDA", "SCL"],
            },
        }
        (staging_dir / ecfg_rel).write_text(
            json.dumps(ecfg_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        # 3. Write PCB layout (.epcb2)
        board_dict = project.board.to_dict()
        keepouts = board_dict.pop("keepouts", [])
        pcb_lines: List[str] = [
            format_log_record(
                {"type": "DOCHEAD", "ticket": ticket},
                {"docType": "PCB", "uuid": _short_uuid(f"{project.project_name}_pcb"), "title": "Board1"},
            ),
            format_log_record(
                {"type": "BOARD_OUTLINE", "id": "brd_outline", "ticket": ticket},
                board_dict,
            ),
        ]
        for idx, kz in enumerate(keepouts):
            ticket += 1
            pcb_lines.append(
                format_log_record(
                    {"type": "KEEPOUT", "id": f"kz_{idx}", "ticket": ticket},
                    kz,
                )
            )
        for fp in project.footprints:
            ticket += 1
            pcb_lines.append(
                format_log_record(
                    {"type": "FOOTPRINT", "id": fp.id, "ticket": ticket},
                    fp.to_dict(),
                )
            )
        for trk in project.tracks:
            ticket += 1
            pcb_lines.append(
                format_log_record(
                    {"type": "TRACK", "id": trk.id, "ticket": ticket},
                    trk.to_dict(),
                )
            )

        (staging_dir / pcb_rel).write_text("\n".join(pcb_lines) + "\n", encoding="utf-8")

        # 4. Write root index (<ProjectName>.eprj3)
        root_payload = {
            "docType": "PROJECT",
            "formatVersion": project.version,
            "editorVersion": project.editor_version,
            "projectName": project.project_name,
            "description": project.description,
            "ticketCounter": ticket,
            "schematics": [sch_rel],
            "configs": [ecfg_rel],
            "pcbs": [pcb_rel],
            "powerRails": [r.to_dict() for r in project.power_rails],
            "boardOutline": project.board.to_dict(),
        }
        root_filename = f"{project.project_name}.eprj3"
        (staging_dir / root_filename).write_text(
            json.dumps(root_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        # Verify staging folder round-trip loads cleanly before committing
        _ = load_eprj3_project(staging_dir, strict=True)

        # Commit staging folder to target_dir
        if out_dir.exists():
            shutil.rmtree(out_dir)
        shutil.move(str(staging_dir), str(out_dir))
        project.project_dir = str(out_dir)
        project.ticket_counter = ticket
        return out_dir
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
