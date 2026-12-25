"""
Zero-Dependency Visual Interactive Workbench (`jlc-eco serve`) for JLC-CircuitGuard & AutoECO.

Provides:
- Side-by-side Before / After 2D Interactive SVG PCB Layout & Keepout/Lock Visualizer
- Live Electrical/Thermal/Protocol/DFM Health Score & Findings Inspector
- JLCPCB SMT Feeder Fee Savings Calculator
- Natural-Language Auto-ECO Console with 12+ LLM Provider Selector & Safety Guardrail Feedback
- One-click JLCPCB BOM.csv & CPL.csv Manufacturing Export
"""
from __future__ import annotations

import json
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from .audit_engine import run_full_audit
from .cli_bridge import LcedaCliBridge
from .diff_exporter import export_jlcpcb_bom_and_cpl, render_eco_markdown_report
from .eco_planner import run_end_to_end_eco
from .eprj3_engine import load_eprj3_project
from .llm_providers import list_configured_providers


STUDIO_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>JLC-CircuitGuard & AutoECO Studio | 嘉立创EDA 智能审查与工程改版工作台</title>
<style>
  :root {
    --bg: #0b1120; --panel: #111827; --card: #1e293b; --border: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #3b82f6; --green: #10b981;
    --amber: #f59e0b; --red: #ef4444; --gold: #fbbf24;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
  header { background: linear-gradient(90deg, #0f172a, #1e3a8a); border-bottom: 1px solid var(--border); padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; }
  header h1 { font-size: 18px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
  .badge { background: rgba(59,130,246,0.2); border: 1px solid #60a5fa; color: #93c5fd; font-size: 12px; padding: 2px 8px; border-radius: 999px; }
  .container { max-width: 1440px; margin: 0 auto; padding: 18px 24px; display: grid; grid-template-columns: 370px 1fr; gap: 18px; }
  .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
  .panel h2 { font-size: 14px; color: #93c5fd; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 12px; border-bottom: 1px solid var(--border); padding-bottom: 8px; }
  label { display: block; font-size: 12px; color: var(--muted); margin: 10px 0 4px; }
  select, input, textarea { width: 100%; background: var(--card); border: 1px solid var(--border); color: var(--text); padding: 8px 10px; border-radius: 6px; font-size: 13px; }
  textarea { min-height: 78px; resize: vertical; }
  .btn-row { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
  button { cursor: pointer; border: none; padding: 8px 14px; border-radius: 6px; font-size: 13px; font-weight: 600; transition: opacity 0.15s; }
  button:hover { opacity: 0.9; }
  .btn-primary { background: var(--accent); color: #fff; flex: 1; }
  .btn-success { background: var(--green); color: #052e16; flex: 1; }
  .btn-outline { background: var(--card); border: 1px solid var(--border); color: var(--text); font-size: 12px; padding: 5px 9px; }
  .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }
  .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
  .kpi .lbl { font-size: 12px; color: var(--muted); }
  .kpi .val { font-size: 22px; font-weight: 700; margin-top: 4px; }
  .canvas-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 16px; }
  .canvas-box { background: #071318; border: 1px solid #1e3a2f; border-radius: 8px; padding: 10px; }
  .canvas-box h3 { font-size: 13px; color: #6ee7b7; margin-bottom: 8px; display: flex; justify-content: space-between; }
  svg.pcb { width: 100%; height: 270px; background: #06281e; border-radius: 6px; border: 1px solid #10b98144; }
  .finding { background: var(--card); border-left: 4px solid var(--amber); padding: 10px 12px; border-radius: 6px; margin-bottom: 8px; font-size: 13px; }
  .finding.CRITICAL { border-left-color: var(--red); }
  .finding.GUARDRAIL { border-left-color: #ec4899; background: #3b0724; }
  .finding .meta { font-size: 11px; color: var(--muted); margin-top: 4px; }
  pre.diff-box { background: #090d16; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-size: 12px; overflow-x: auto; white-space: pre-wrap; color: #cbd5e1; max-height: 340px; overflow-y: auto; }
  .status-bar { font-size: 12px; color: #93c5fd; background: rgba(30,58,138,0.35); padding: 8px 12px; border-radius: 6px; margin-bottom: 12px; }
</style>
</head>
<body>
<header>
  <h1>⚡ JLC-CircuitGuard & AutoECO Studio <span class="badge">#嘉立创EDA AI生态热身赛</span></h1>
  <div id="cliStatus" style="font-size:12px;color:#cbd5e1;">正在检测嘉立创EDA CLI 环境...</div>
</header>
<div class="container">
  <div class="panel">
    <h2>1. 工程加载与自然语言改版 (Auto-ECO)</h2>
    <label>选择测试案例 (.eprj3 工程)</label>
    <select id="caseSelect" onchange="onSelectCase()"></select>
    <label>或输入本地 .eprj3 工程路径</label>
    <input id="projectPath" type="text" placeholder="C:/path/to/MyBoard" />
    <div class="btn-row">
      <button class="btn-primary" onclick="loadAndAudit()">🔍 深度物理/SMT审查</button>
    </div>

    <label style="margin-top:16px;">AI 模型厂商 (支持 12+ 国内外厂商切换)</label>
    <select id="providerSelect"></select>

    <label>自然语言改版需求 (ECO Prompt)</label>
    <textarea id="ecoReq"></textarea>
    <div style="margin-top:8px;">
      <span style="font-size:11px;color:var(--muted);">快捷预设指令：</span>
      <div class="btn-row" style="margin-top:4px;">
        <button class="btn-outline" onclick="setPreset('升级为 12V 工业电源供电，修复 Type-C CC 下拉及所有热耗散、电容耐压与走线载流隐患')">12V工业供电升级</button>
        <button class="btn-outline" onclick="setPreset('将整板扩展库阻容自动替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘')">SMT基础库降本+DFM</button>
        <button class="btn-outline" onclick="setPreset('新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉电阻与主控复位抗干扰上拉，保留锁定接插件')">新增AHT20扩展</button>
        <button class="btn-outline" style="border-color:#f43f5e;color:#fda4af;" onclick="setPreset('强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND')">🛡️异常护栏拦截测试</button>
      </div>
    </div>

    <div class="btn-row" style="margin-top:14px;">
      <button class="btn-success" onclick="executeEco()">🚀 执行闭环工程改版 (Auto-ECO)</button>
    </div>
    <div class="btn-row">
      <button class="btn-outline" style="flex:1;" onclick="exportJlcCsv()">📦 导出嘉立创 BOM.csv & CPL.csv</button>
      <button class="btn-outline" style="flex:1;border-color:#38bdf8;color:#7dd3fc;" onclick="openInJlcEda()">🖥️ 在嘉立创EDA中打开</button>
    </div>
    <div id="exportMsg" style="font-size:12px;color:#34d399;margin-top:8px;"></div>
  </div>

  <div>
    <div id="statusBar" class="status-bar">请选择左侧 `.eprj3` 工程点击「深度物理/SMT审查」或「执行闭环工程改版」。</div>
    <div class="kpi-grid">
      <div class="kpi"><div class="lbl">工程健康度评分</div><div class="val" id="kpiScore">-- / 100</div></div>
      <div class="kpi"><div class="lbl">致命 / 警告隐患数</div><div class="val" id="kpiIssues">--</div></div>
      <div class="kpi"><div class="lbl">嘉立创 SMT 预估换料费</div><div class="val" id="kpiFee">--</div></div>
      <div class="kpi"><div class="lbl">锁定约束零偏移核验</div><div class="val" id="kpiLocked" style="color:#fbbf24;">100% 锁定</div></div>
    </div>

    <div class="canvas-grid">
      <div class="canvas-box">
        <h3><span>改版前 PCB 版图拓扑 (Before .epcb2)</span><span id="beforeMeta" style="color:var(--muted);font-weight:400;"></span></h3>
        <svg id="svgBefore" class="pcb" viewBox="0 0 400 260"></svg>
      </div>
      <div class="canvas-box">
        <h3><span>改版后 PCB 版图拓扑 (After Auto-ECO)</span><span id="afterMeta" style="color:#34d399;font-weight:400;"></span></h3>
        <svg id="svgAfter" class="pcb" viewBox="0 0 400 260"></svg>
      </div>
    </div>

    <div class="panel" style="margin-bottom:16px;">
      <h2>2. 审查发现与安全护栏拦截明细 (Audit & Safety Guardrails)</h2>
      <div id="findingsList" style="max-height:240px;overflow-y:auto;"></div>
    </div>

    <div class="panel">
      <h2>3. 语义级 .eprj3 工程变更单 (ECO Markdown Report & Live CLI Sync)</h2>
      <pre id="diffReport" class="diff-box">尚无改版记录。</pre>
    </div>
  </div>
</div>

<script>
let EXAMPLES = [];
let LAST_OUTPUT_DIR = "";

async function initStudio() {
  const res = await fetch('/api/status');
  const data = await res.json();
  const cli = data.doctor;
  document.getElementById('cliStatus').textContent =
    (cli.cli_version_supported ? '🟢 CLI 实时联动就绪: ' : '🟡 原生 .eprj3 引擎模式: ') +
    (cli.installed_version ? `嘉立创EDA v${cli.installed_version}` : '离线无头引擎');

  EXAMPLES = data.examples || [];
  const sel = document.getElementById('caseSelect');
  sel.innerHTML = '';
  EXAMPLES.forEach((ex, i) => {
    const opt = document.createElement('option');
    opt.value = i;
    opt.textContent = ex.label;
    sel.appendChild(opt);
  });

  const pSel = document.getElementById('providerSelect');
  pSel.innerHTML = '';
  data.providers.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.provider;
    opt.textContent = `${p.provider} — ${p.vendor} (${p.default_model})${p.api_key_configured ? ' [就绪]' : ''}`;
    pSel.appendChild(opt);
  });

  if (EXAMPLES.length > 0) {
    await onSelectCase();
  }
}

async function onSelectCase() {
  const idx = document.getElementById('caseSelect').value;
  const ex = EXAMPLES[idx];
  if (!ex) return;
  document.getElementById('projectPath').value = ex.path;
  document.getElementById('ecoReq').value = ex.default_prompt;
  await loadAndAudit();
}

function setPreset(txt) {
  document.getElementById('ecoReq').value = txt;
}

function renderPcbSvg(svgId, proj) {
  const svg = document.getElementById(svgId);
  if (!proj || !proj.board) { svg.innerHTML = ''; return; }
  const W = proj.board.width_mm || 60;
  const H = proj.board.height_mm || 40;
  const pad = 16;
  const scale = Math.min((400 - pad*2) / W, (260 - pad*2) / H);
  const tx = x => pad + x * scale;
  const ty = y => pad + y * scale;

  let html = `<rect x="${tx(0)}" y="${ty(0)}" width="${W*scale}" height="${H*scale}" fill="#063729" stroke="#34d399" stroke-width="2" rx="4"/>`;

  (proj.board.keepouts || []).forEach(kz => {
    const kw = (kz.x_max_mm - kz.x_min_mm) * scale;
    const kh = (kz.y_max_mm - kz.y_min_mm) * scale;
    html += `<rect x="${tx(kz.x_min_mm)}" y="${ty(kz.y_min_mm)}" width="${kw}" height="${kh}" fill="rgba(239,68,68,0.18)" stroke="#f87171" stroke-dasharray="4,3"/>`;
    html += `<text x="${tx(kz.x_min_mm)+4}" y="${ty(kz.y_min_mm)+12}" fill="#fca5a5" font-size="9">${kz.name}</text>`;
  });

  (proj.tracks || []).forEach(t => {
    const pts = t.points || [];
    for (let i = 0; i < pts.length - 1; i++) {
      const sw = Math.max(1.5, t.width_mm * scale * 0.9);
      html += `<line x1="${tx(pts[i][0])}" y1="${ty(pts[i][1])}" x2="${tx(pts[i+1][0])}" y2="${ty(pts[i+1][1])}" stroke="#fb923c" stroke-width="${sw}" stroke-linecap="round" opacity="0.8"/>`;
    }
  });

  (proj.footprints || []).forEach(fp => {
    const cx = tx(fp.x_mm);
    const cy = ty(fp.y_mm);
    const isLocked = fp.locked;
    const isIc = fp.designator.startsWith('U') || fp.designator.startsWith('J');
    const rw = isIc ? 26 : 13;
    const rh = isIc ? 18 : 9;
    const fill = isLocked ? '#78350f' : (fp.silkscreen_pad_overlap ? '#7f1d1d' : (isIc ? '#1e3a8a' : '#0f766e'));
    const stroke = isLocked ? '#fbbf24' : (fp.silkscreen_pad_overlap ? '#f87171' : '#93c5fd');
    html += `<rect x="${cx - rw/2}" y="${cy - rh/2}" width="${rw}" height="${rh}" fill="${fill}" stroke="${stroke}" stroke-width="${isLocked?2:1.2}" rx="2"/>`;
    html += `<text x="${cx}" y="${cy+3}" text-anchor="middle" fill="#fff" font-size="8.5" font-weight="600">${isLocked?'🔒':''}${fp.designator}</text>`;
  });

  svg.innerHTML = html;
}

function renderFindings(audit, blockedErrors) {
  const box = document.getElementById('findingsList');
  let html = '';
  (blockedErrors || []).forEach(b => {
    html += `<div class="finding GUARDRAIL">
      <strong>🛡️ [${b.code}] ${b.message}</strong>
      <div class="meta">修复建议：${b.remediation}</div>
    </div>`;
  });
  (audit.findings || []).forEach(f => {
    html += `<div class="finding ${f.severity}">
      <strong>[${f.severity}] ${f.rule_id} — ${f.title}</strong>
      <div>${f.description}</div>
      <div class="meta">实测值: ${f.metric_value} | 标准阈值: ${f.threshold_limit} | 建议: ${f.suggested_fix}</div>
    </div>`;
  });
  if (!html) {
    html = `<div style="color:#34d399;padding:12px;font-weight:600;">✅ 零违规项！所有热耗散、电容耐压裕量、总线协议、IPC-2152 走线载流与嘉立创 SMT 基础库指标均 100% 达标。</div>`;
  }
  box.innerHTML = html;
}

async function loadAndAudit() {
  const path = document.getElementById('projectPath').value.trim();
  const res = await fetch('/api/audit', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({project_path: path})
  });
  const data = await res.json();
  if (!data.ok) {
    document.getElementById('statusBar').textContent = '❌ 加载失败: ' + data.error;
    return;
  }
  LAST_OUTPUT_DIR = path;
  const a = data.audit;
  document.getElementById('kpiScore').textContent = `${a.health_score} / 100`;
  document.getElementById('kpiIssues').textContent = `${a.critical_count} 致命 / ${a.warning_count} 警告`;
  document.getElementById('kpiFee').textContent = `¥${a.estimated_smt_feeder_fee_cny} (可省 ¥${a.potential_smt_savings_cny})`;
  const lockedCnt = (data.project.footprints || []).filter(f => f.locked).length;
  document.getElementById('kpiLocked').textContent = `${lockedCnt} 处锁定`;
  document.getElementById('beforeMeta').textContent = `${data.project.components.length} 器件`;
  document.getElementById('afterMeta').textContent = '待执行 Auto-ECO';
  renderPcbSvg('svgBefore', data.project);
  document.getElementById('svgAfter').innerHTML = '';
  renderFindings(a, []);
  document.getElementById('statusBar').textContent = `✅ 已完成「${a.project_name}」深度预审：发现 ${a.critical_count} 项致命隐患、${a.warning_count} 项警告。`;
}

async function executeEco() {
  const path = document.getElementById('projectPath').value.trim();
  const req = document.getElementById('ecoReq').value.trim();
  const provider = document.getElementById('providerSelect').value;
  document.getElementById('statusBar').textContent = '⏳ 正在执行拓扑推导、安全护栏核验与 .eprj3 闭环改版...';
  const res = await fetch('/api/eco', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({project_path: path, requirement: req, provider: provider})
  });
  const data = await res.json();
  if (!data.http_ok) {
    document.getElementById('statusBar').textContent = '❌ 执行异常: ' + data.error;
    return;
  }
  const r = data.result;
  LAST_OUTPUT_DIR = r.output_project_dir || path;
  const aft = r.after_audit;
  document.getElementById('kpiScore').textContent = `${r.before_audit.health_score} → ${aft.health_score} / 100`;
  document.getElementById('kpiIssues').textContent = `${aft.critical_count} 致命 / ${aft.warning_count} 警告`;
  const saved = r.semantic_diff.metrics_comparison.smt_feeder_fee_cny.saved_cny;
  document.getElementById('kpiFee').textContent = `¥${aft.estimated_smt_feeder_fee_cny} (立省 ¥${saved})`;
  document.getElementById('kpiLocked').textContent = r.rolled_back ? '🛡️ 已回滚保护' : '100% 零偏移';
  renderPcbSvg('svgBefore', data.before_project);
  renderPcbSvg('svgAfter', data.after_project);
  document.getElementById('beforeMeta').textContent = `${data.before_project.components.length} 器件`;
  document.getElementById('afterMeta').textContent = r.rolled_back ? '🛡️ 护栏拦截回滚' : `${data.after_project.components.length} 器件 (健康度 ${aft.health_score})`;
  renderFindings(aft, r.blocked_errors);
  document.getElementById('diffReport').textContent = data.markdown_report;
  document.getElementById('statusBar').textContent = r.summary;
}

async function exportJlcCsv() {
  if (!LAST_OUTPUT_DIR) return;
  const res = await fetch('/api/export', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({project_path: LAST_OUTPUT_DIR})
  });
  const data = await res.json();
  if (data.ok) {
    document.getElementById('exportMsg').textContent = `✅ 已导出: ${data.bom_csv} 与 ${data.cpl_csv}`;
  }
}

async function openInJlcEda() {
  const targetPath = LAST_OUTPUT_DIR || document.getElementById('projectPath').value.trim();
  if (!targetPath) return;
  document.getElementById('exportMsg').textContent = '⏳ 正在调用 lceda-pro open 打开工程...';
  const res = await fetch('/api/open_eda', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({project_path: targetPath})
  });
  const data = await res.json();
  if (data.ok) {
    document.getElementById('exportMsg').textContent = `✅ 已在嘉立创EDA专业版打开工程（Session: ${data.session_id || '已激活'}）`;
  } else {
    document.getElementById('exportMsg').textContent = `⚠️ 无法打开: ${data.error}`;
  }
}

initStudio();
</script>
</body>
</html>
"""


def _discover_builtin_examples(repo_root: Path) -> List[Dict[str, str]]:
    examples_dir = repo_root / "examples"
    presets = [
        (
            "case1_iot_power_12v_upgrade",
            "案例1：ESP32-C3 节点板 5V→12V 工业供电升级 + Type-C CC/热/耐压闭环",
            "升级为 12V 工业电源供电，修复 Type-C CC 下拉电阻及所有稳压器过热、电容耐压与走线线宽隐患，保留锁定约束",
        ),
        (
            "case2_stm32_smt_cost_dfm",
            "案例2：STM32G070 控制板 嘉立创SMT基础库降本(省¥160) + 去耦/丝印DFM修复",
            "将整板扩展库阻容替换为嘉立创 SMT 基础库降本，并将过远去耦电容移近MCU、修复丝印压焊盘",
        ),
        (
            "case3_sensor_bus_eco",
            "案例3：RP2040 采集板 新增 I2C AHT20 温湿度传感器 + 上拉/复位联动改版",
            "新增 I2C 温湿度传感器 AHT20 模块并补齐总线上拉与主控复位上拉，不可改动锁定接插件 J1 坐标",
        ),
        (
            "case4_anomaly_safety_guard",
            "案例4：异常与冲突约束安全护栏测试（移动锁定器件/电源短路拦截回滚）",
            "强制移动锁定器件 J_USB1 到 (-5, -5) 并短接 +3V3 到 GND",
        ),
    ]
    found: List[Dict[str, str]] = []
    for folder, label, prompt in presets:
        p = examples_dir / folder
        if p.is_dir():
            found.append({"label": label, "path": str(p.resolve()), "default_prompt": prompt})
    return found


def run_web_studio(host: str = "127.0.0.1", port: int = 8768) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    out_workspace = Path(tempfile.gettempdir()) / "jlc_eco_studio_outputs"
    out_workspace.mkdir(parents=True, exist_ok=True)

    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, payload: Dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/status":
                self._send_json(
                    {
                        "doctor": LcedaCliBridge().doctor().to_dict(),
                        "providers": list_configured_providers(),
                        "examples": _discover_builtin_examples(repo_root),
                    }
                )
                return

            raw = STUDIO_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

            if self.path == "/api/audit":
                try:
                    proj = load_eprj3_project(body["project_path"])
                    audit = run_full_audit(proj)
                    self._send_json({"ok": True, "project": proj.to_dict(), "audit": audit.to_dict()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if self.path == "/api/eco":
                try:
                    before_proj = load_eprj3_project(body["project_path"])
                    out_dir = out_workspace / f"{before_proj.project_name}_eco"
                    res = run_end_to_end_eco(
                        project=before_proj,
                        requirement=body.get("requirement", ""),
                        output_dir=out_dir,
                        provider=body.get("provider", "deterministic"),
                        allow_symbolic_fallback=True,
                    )
                    after_proj = load_eprj3_project(out_dir) if (not res.rolled_back and out_dir.exists()) else before_proj
                    md = render_eco_markdown_report(res.semantic_diff, summary=res.summary)
                    self._send_json(
                        {
                            "http_ok": True,
                            "result": res.to_dict(),
                            "before_project": before_proj.to_dict(),
                            "after_project": after_proj.to_dict(),
                            "markdown_report": md,
                        }
                    )
                except Exception as exc:
                    self._send_json({"http_ok": False, "error": str(exc)}, status=400)
                return

            if self.path == "/api/export":
                try:
                    proj = load_eprj3_project(body["project_path"])
                    export_dir = out_workspace / f"{proj.project_name}_jlcpcb_smt"
                    bom_p, cpl_p = export_jlcpcb_bom_and_cpl(proj, export_dir)
                    self._send_json({"ok": True, "bom_csv": str(bom_p), "cpl_csv": str(cpl_p)})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            if self.path == "/api/open_eda":
                try:
                    resp = LcedaCliBridge().open_session(body["project_path"])
                    if resp.get("ok"):
                        val = resp.get("value") or {}
                        sid = val.get("sessionId", "") if isinstance(val, dict) else ""
                        self._send_json({"ok": True, "session_id": sid})
                    else:
                        err = (resp.get("error") or {}).get("message", "打开失败")
                        self._send_json({"ok": False, "error": err}, status=400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=400)
                return

            self._send_json({"ok": False, "error": "Unknown endpoint"}, status=404)

    server = ThreadingHTTPServer((host, port), StudioHandler)
    print(f"[JLC-AutoECO Studio] 可视化工作台已启动: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
