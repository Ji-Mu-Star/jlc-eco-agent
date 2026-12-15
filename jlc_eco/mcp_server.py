"""
Standard Model Context Protocol (MCP) JSON-RPC 2.0 `stdio` Server for JLC-AutoECO.

Compatible with Claude Code, Claude Desktop, Cursor, Google Antigravity, Trae, QwenCode, and WorkBuddy.
Launch command:
  jlc-eco mcp
or:
  python -m jlc_eco mcp
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .audit_engine import run_full_audit
from .cli_bridge import LcedaCliBridge
from .diff_exporter import (
    compute_semantic_diff,
    export_jlcpcb_bom_and_cpl,
    render_eco_markdown_report,
)
from .eco_planner import run_end_to_end_eco
from .eprj3_engine import load_eprj3_project
from .llm_providers import list_configured_providers


MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "jlc_doctor",
        "description": "检测本地嘉立创EDA专业版客户端路径、版本(>=4.1.70)、CLI桥接连通性及12+大模型配置状态。",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "jlc_inspect_eprj3",
        "description": "解析嘉立创EDA .eprj3 文件夹工程，提取电源树、网络表、BOM器件列表与PCB锁定结构约束。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": ".eprj3 工程目录或索引文件路径"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "jlc_audit_project",
        "description": "对 .eprj3 工程执行10大类联合审查：LDO热耗散结温、电容耐压降额、Type-C CC/I2C上拉/复位协议、去耦距离、IPC-2152走线载流及嘉立创SMT基础库换料费精算。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": ".eprj3 工程目录路径"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "jlc_apply_auto_eco",
        "description": "根据自然语言需求对 .eprj3 工程执行带6道硬件安全护栏的事务级自动工程改版(Auto-ECO)，输出新版 .eprj3 并完成二次闭环复核与语义Diff。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "源 .eprj3 工程目录路径"},
                "requirement": {"type": "string", "description": "自然语言改版需求（如：升级12V输入供电并修复热与耐压隐患、SMT基础库降本等）"},
                "output_dir": {"type": "string", "description": "输出新版 .eprj3 目录路径"},
                "provider": {"type": "string", "description": "模型厂商（默认 deterministic，可选 deepseek/qwen/gemini/openai/anthropic 等12+厂商）"},
            },
            "required": ["project_path", "requirement", "output_dir"],
        },
    },
    {
        "name": "jlc_semantic_diff",
        "description": "对比改版前后两个 .eprj3 工程，输出语义级工程变更单（含器件变更、锁定约束零偏移核验、SMT省钱对比）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before_path": {"type": "string", "description": "改版前 .eprj3 工程目录"},
                "after_path": {"type": "string", "description": "改版后 .eprj3 工程目录"},
            },
            "required": ["before_path", "after_path"],
        },
    },
    {
        "name": "jlc_export_smt",
        "description": "从 .eprj3 工程一键导出可直接上传嘉立创SMT贴片下单的标准 BOM.csv 与 CPL.csv 贴片坐标文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": ".eprj3 工程目录路径"},
                "output_dir": {"type": "string", "description": "CSV 导出目录"},
            },
            "required": ["project_path", "output_dir"],
        },
    },
    {
        "name": "jlc_sync_live_canvas",
        "description": "通过嘉立创EDA专业版内置 CLI (`lceda-pro invoke --ext-uuid eda`) 将改版脚本实时同步至当前打开的编辑器窗口并运行 DRC。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "活动会话 ID"},
                "js_code": {"type": "string", "description": "在扩展运行时执行的 JS 脚本"},
            },
            "required": ["session_id", "js_code"],
        },
    },
]


def dispatch_mcp_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    bridge = LcedaCliBridge()

    if name == "jlc_doctor":
        return {
            "eda_cli": bridge.doctor().to_dict(),
            "llm_providers": list_configured_providers(),
        }

    if name == "jlc_inspect_eprj3":
        proj = load_eprj3_project(arguments["project_path"])
        return {
            "project_name": proj.project_name,
            "board": proj.board.to_dict(),
            "power_rails": [r.to_dict() for r in proj.power_rails],
            "component_count": len(proj.components),
            "locked_footprints": [f.designator for f in proj.footprints if f.locked],
            "netlist": proj.build_netlist(),
        }

    if name == "jlc_audit_project":
        proj = load_eprj3_project(arguments["project_path"])
        return run_full_audit(proj).to_dict()

    if name == "jlc_apply_auto_eco":
        proj = load_eprj3_project(arguments["project_path"])
        res = run_end_to_end_eco(
            project=proj,
            requirement=arguments["requirement"],
            output_dir=arguments["output_dir"],
            provider=arguments.get("provider", "deterministic"),
        )
        return res.to_dict()

    if name == "jlc_semantic_diff":
        b_proj = load_eprj3_project(arguments["before_path"])
        a_proj = load_eprj3_project(arguments["after_path"])
        diff = compute_semantic_diff(b_proj, a_proj)
        return {"diff": diff, "markdown": render_eco_markdown_report(diff)}

    if name == "jlc_export_smt":
        proj = load_eprj3_project(arguments["project_path"])
        bom_p, cpl_p = export_jlcpcb_bom_and_cpl(proj, arguments["output_dir"])
        return {"bom_csv": str(bom_p), "cpl_csv": str(cpl_p)}

    if name == "jlc_sync_live_canvas":
        return bridge.invoke_js(arguments["session_id"], arguments["js_code"])

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_jsonrpc_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = msg.get("method", "")
    msg_id = msg.get("id")

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "jlc-eco-agent", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        params = msg.get("params", {})
        t_name = params.get("name", "")
        t_args = params.get("arguments", {}) or {}
        try:
            payload = dispatch_mcp_tool(t_name, t_args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }

    if msg_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def run_mcp_stdio_server() -> None:
    """Run MCP server over stdin/stdout supporting newline-delimited JSON-RPC 2.0 (MCP stdio transport standard)."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line or line.lower().startswith("content-length:"):
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
