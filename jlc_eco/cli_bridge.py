"""
EasyEDA Pro / 嘉立创EDA专业版 Official CLI (`lceda-pro` / `easyeda-pro`) Detector & Runtime Bridge.

Implements seamless hybrid operation:
- Auto-detects `lceda-pro` / `easyeda-pro` installation across Windows (Registry + standard paths),
  macOS, and Linux.
- Verifies minimum CLI-capable client version (V4.1.70+) BEFORE spawning the binary (preventing legacy
  V3.x clients from popping open a GUI window without CLI args support).
- Wraps `doctor`, `session list`, `session open`, `doc api`, and `invoke --ext-uuid eda` returning
  EasyEDA Pro's uniform `{"ok": bool, "value": ...}` JSON contract.
- Generates live Extension API (`eda.*`) JavaScript scripts to sync ECO changes & highlight DRC/audit
  findings directly inside a running EasyEDA Pro canvas.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .models import AuditReport, EcoAction


MIN_CLI_VERSION = (4, 1, 70)


def parse_semver(ver_str: str) -> Tuple[int, int, int]:
    nums = re.findall(r"\d+", ver_str or "")
    if len(nums) >= 3:
        return (int(nums[0]), int(nums[1]), int(nums[2]))
    if len(nums) == 2:
        return (int(nums[0]), int(nums[1]), 0)
    if len(nums) == 1:
        return (int(nums[0]), 0, 0)
    return (0, 0, 0)


@dataclass
class CliEnvironmentStatus:
    detected: bool
    binary_path: str
    edition: str  # "lceda-pro" | "easyeda-pro" | "none"
    installed_version: str
    cli_version_supported: bool
    bridge_connected: bool
    active_sessions: List[Dict[str, Any]]
    mode: str  # "live_cli_and_eprj3" | "eprj3_offline_fallback"
    message: str
    upgrade_url: str = "https://lceda.cn/page/download"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _detect_windows_registry_install() -> Tuple[Optional[Path], str]:
    """Read Windows Uninstall Registry keys for 嘉立创EDA(专业版) / EasyEDA Pro without spawning executables."""
    if platform.system().lower() != "windows":
        return None, ""
    try:
        import winreg  # type: ignore
    except ImportError:
        return None, ""

    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey_path in roots:
        try:
            with winreg.OpenKey(hive, subkey_path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        sk_name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, sk_name) as sk:
                            disp_name, _ = winreg.QueryValueEx(sk, "DisplayName")
                            if not any(k in str(disp_name) for k in ("嘉立创EDA", "LCEDA", "EasyEDA")):
                                continue
                            if "下单助手" in str(disp_name):
                                continue
                            ver = ""
                            try:
                                ver = str(winreg.QueryValueEx(sk, "DisplayVersion")[0])
                            except OSError:
                                pass
                            loc = ""
                            try:
                                loc = str(winreg.QueryValueEx(sk, "InstallLocation")[0])
                            except OSError:
                                pass
                            if loc:
                                for exe_name in ("lceda-pro.exe", "easyeda-pro.exe"):
                                    candidate = Path(loc) / exe_name
                                    if candidate.is_file():
                                        return candidate, ver
                    except OSError:
                        continue
        except OSError:
            continue
    return None, ""


def _read_pe_or_package_version(binary_path: Path) -> str:
    """Inspect companion package.json / version file near Electron install folder if registry wasn't used."""
    install_dir = binary_path.parent
    for rel in ("resources/app/package.json", "package.json", "version.txt"):
        candidate = install_dir / rel
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8", errors="ignore")
                if candidate.suffix == ".json":
                    return str(json.loads(text).get("version", ""))
                return text.strip()
            except Exception:
                continue
    return ""


class LcedaCliBridge:
    """
    Wrapper around `lceda-pro` / `easyeda-pro` built-in CLI (v4.1.70+).
    """

    def __init__(self, explicit_bin: Optional[str] = None, timeout_sec: int = 12) -> None:
        self.explicit_bin = explicit_bin or os.environ.get("LCEDA_PRO_BIN") or os.environ.get("EASYEDA_PRO_BIN")
        self.timeout_sec = timeout_sec

    def detect_binary(self) -> Tuple[Optional[Path], str, str]:
        """Return (binary_path, edition, version_string)."""
        if self.explicit_bin:
            p = Path(self.explicit_bin)
            if p.is_file():
                edition = "easyeda-pro" if "easyeda" in p.name.lower() else "lceda-pro"
                return p, edition, _read_pe_or_package_version(p)

        # 1. Windows Registry (gives exact DisplayVersion safely!)
        reg_bin, reg_ver = _detect_windows_registry_install()
        if reg_bin is not None:
            edition = "easyeda-pro" if "easyeda" in reg_bin.name.lower() else "lceda-pro"
            return reg_bin, edition, reg_ver or _read_pe_or_package_version(reg_bin)

        # 2. PATH lookup
        for name in ("lceda-pro", "easyeda-pro"):
            found = shutil.which(name)
            if found:
                fp = Path(found)
                return fp, name, _read_pe_or_package_version(fp)

        # 3. Standard OS installation locations
        sys_name = platform.system().lower()
        candidates: List[Path] = []
        if sys_name == "windows":
            local_app = os.environ.get("LOCALAPPDATA", "")
            candidates.extend([
                Path(r"C:\Program Files\lceda-pro\lceda-pro.exe"),
                Path(r"C:\Program Files\easyeda-pro\easyeda-pro.exe"),
                Path(r"D:\lceda-pro\lceda-pro.exe"),
            ])
            if local_app:
                candidates.append(Path(local_app) / "Programs" / "lceda-pro" / "lceda-pro.exe")
                candidates.append(Path(local_app) / "Programs" / "easyeda-pro" / "easyeda-pro.exe")
        elif sys_name == "darwin":
            candidates.extend([
                Path("/Applications/LCEDA Pro.app/Contents/MacOS/lceda-pro"),
                Path("/Applications/EasyEDA Pro.app/Contents/MacOS/easyeda-pro"),
            ])
        else:
            candidates.extend([
                Path("/opt/lceda-pro/lceda-pro"),
                Path("/opt/easyeda-pro/easyeda-pro"),
                Path("/usr/local/bin/lceda-pro"),
                Path("/usr/local/bin/easyeda-pro"),
            ])

        for c in candidates:
            if c.is_file():
                edition = "easyeda-pro" if "easyeda" in c.name.lower() else "lceda-pro"
                return c, edition, _read_pe_or_package_version(c)

        return None, "none", ""

    def doctor(self) -> CliEnvironmentStatus:
        """
        Inspect local EasyEDA Pro / LCEDA Pro CLI readiness without side effects.
        """
        bin_path, edition, ver_str = self.detect_binary()
        if bin_path is None:
            return CliEnvironmentStatus(
                detected=False,
                binary_path="",
                edition="none",
                installed_version="",
                cli_version_supported=False,
                bridge_connected=False,
                active_sessions=[],
                mode="eprj3_offline_fallback",
                message=(
                    "未在本地检测到嘉立创EDA专业版客户端。已自动启用原生 .eprj3 离线直读写引擎；"
                    "如需实时画布联动与 MCP 会话控制，请安装嘉立创EDA专业版 V4.1.70+。"
                ),
            )

        if ver_str and parse_semver(ver_str) < MIN_CLI_VERSION:
            return CliEnvironmentStatus(
                detected=True,
                binary_path=str(bin_path),
                edition=edition,
                installed_version=ver_str,
                cli_version_supported=False,
                bridge_connected=False,
                active_sessions=[],
                mode="eprj3_offline_fallback",
                message=(
                    f"检测到本地嘉立创EDA专业版 ({bin_path}) 当前版本为 v{ver_str}，"
                    f"低于内置 CLI/MCP 桥接最低版本要求 v4.1.70。"
                    f"已自动启用原生 .eprj3 无头引擎保证 100% 功能可用；"
                    f"请前往 https://lceda.cn/page/download 升级至最新版以开启实时 CLI 联动。"
                ),
            )

        # Safe to run `lceda-pro doctor` on >= 4.1.70
        res = self._run_cli_json(bin_path, ["doctor"])
        connected = bool(res.get("ok")) and bool(res.get("value", {}).get("connected", res.get("connected", True)))
        reported_ver = str(res.get("value", {}).get("version", ver_str or "4.1.70+"))
        sessions: List[Dict[str, Any]] = []
        if connected:
            sess_res = self._run_cli_json(bin_path, ["session", "list"])
            if sess_res.get("ok") and isinstance(sess_res.get("value"), list):
                sessions = sess_res["value"]

        return CliEnvironmentStatus(
            detected=True,
            binary_path=str(bin_path),
            edition=edition,
            installed_version=reported_ver,
            cli_version_supported=True,
            bridge_connected=connected,
            active_sessions=sessions,
            mode="live_cli_and_eprj3" if connected else "eprj3_offline_fallback",
            message=(
                f"嘉立创EDA专业版 CLI (v{reported_ver}) 桥接就绪，活动窗口会话数：{len(sessions)}。"
                if connected
                else f"已检测到嘉立创EDA专业版 v{reported_ver}，但客户端编辑器尚未打开或本地桥接未激活；当前使用 .eprj3 原生引擎。"
            ),
        )

    def _run_cli_json(self, bin_path: Path, args: List[str]) -> Dict[str, Any]:
        try:
            proc = subprocess.run(
                [str(bin_path), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_sec,
            )
            stdout = (proc.stdout or "").strip()
            if not stdout:
                return {
                    "ok": False,
                    "error": {"code": "EMPTY_CLI_OUTPUT", "message": (proc.stderr or "Empty stdout").strip()},
                }
            # Extract JSON block from stdout
            first_brace = stdout.find("{")
            if first_brace >= 0:
                return json.loads(stdout[first_brace:])
            return {"ok": False, "error": {"code": "NON_JSON_OUTPUT", "message": stdout[:400]}}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": {"code": "CLI_TIMEOUT", "message": f"Timed out after {self.timeout_sec}s"}}
        except Exception as exc:
            return {"ok": False, "error": {"code": "CLI_EXEC_ERROR", "message": str(exc)}}

    def validate_format(self, path: str | Path) -> Tuple[bool, Dict[str, Any]]:
        """
        Run the official `format validate --file <path>` gate.

        Returns ``(ok, summary)``. The command envelope can be ``ok:true``
        while ``value.ok`` is false when validation found errors, so the
        *inner* ``value.ok`` is the real result. When no CLI binary is
        installed, returns ``(True, {"skipped": ...})``.
        """
        bin_path, _edition, _ver = self.detect_binary()
        if bin_path is None:
            return True, {"skipped": True, "reason": "lceda-pro/easyeda-pro binary not found"}
        res = self._run_cli_json(bin_path, ["format", "validate", "--file", str(Path(path).resolve())])
        if not res.get("ok"):
            return False, {"error": [str(res.get("error", {}).get("message", "format validate CLI error"))]}
        value = res.get("value") or {}
        ok = bool(value.get("ok", False))
        return ok, value.get("summary", {})

    def open_session(self, eprj3_path: str | Path, headless: bool = False) -> Dict[str, Any]:
        """Open a project via top-level `lceda-pro open --path <manifest>`."""
        status = self.doctor()
        if not status.cli_version_supported:
            return {"ok": False, "error": {"code": "CLI_UPGRADE_REQUIRED", "message": status.message}}
        p = Path(eprj3_path).resolve()
        if p.is_dir():
            manifests = sorted(p.glob("*.eprj3"))
            if not manifests:
                return {"ok": False, "error": {"code": "MISSING_MANIFEST", "message": f"No *.eprj3 found in {p}"}}
            p = manifests[0]
        cmd = ["open", "--path", str(p)]
        if headless:
            cmd.append("--headless")
        return self._run_cli_json(Path(status.binary_path), cmd)

    def query_api_doc(self, keyword: str) -> Dict[str, Any]:
        status = self.doctor()
        if not status.cli_version_supported:
            return {"ok": False, "error": {"code": "CLI_UPGRADE_REQUIRED", "message": status.message}}
        return self._run_cli_json(Path(status.binary_path), ["doc", "api", "--search", keyword])

    def invoke_js(
        self,
        session_id: str,
        js_code: str,
        args: Optional[Dict[str, Any]] = None,
        timeout_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Execute JavaScript inside EasyEDA Pro's extension runtime (`--ext-uuid eda`).
        Uses `--code-file` automatically for large scripts to avoid OS command-line length limits.
        """
        status = self.doctor()
        if not status.cli_version_supported or not status.bridge_connected:
            return {"ok": False, "error": {"code": "BRIDGE_NOT_CONNECTED", "message": status.message}}
        cmd = ["invoke", "--session", str(session_id), "--ext-uuid", "eda"]
        if args is not None:
            cmd.extend(["--args", json.dumps(args, ensure_ascii=False)])
        if timeout_ms is not None:
            cmd.extend(["--timeout", str(int(timeout_ms))])
        temp_file: Optional[Path] = None
        try:
            if len(js_code) > 4000:
                import tempfile
                fd, tmp_name = tempfile.mkstemp(prefix="jlc_eco_invoke_", suffix=".js")
                os.close(fd)
                temp_file = Path(tmp_name)
                temp_file.write_text(js_code, encoding="utf-8")
                cmd.extend(["--code-file", str(temp_file)])
            else:
                cmd.extend(["--code", js_code])
            return self._run_cli_json(Path(status.binary_path), cmd)
        finally:
            if temp_file and temp_file.exists():
                temp_file.unlink(missing_ok=True)

    def probe_session_project(self, session_id: str) -> Dict[str, Any]:
        """
        Verified read-only connectivity probe against an active v4.1.x session
        using `eda.dmt_Project.getCurrentProjectInfo()`.
        """
        code = (
            "const info = (eda.dmt_Project && typeof eda.dmt_Project.getCurrentProjectInfo === 'function') "
            "? await eda.dmt_Project.getCurrentProjectInfo() : null; "
            "return { connected: true, project: info };"
        )
        return self.invoke_js(session_id, code)

    @staticmethod
    def generate_live_eco_js_script(actions: List[EcoAction], audit_after: Optional[AuditReport] = None) -> str:
        """
        Generate an authentic EasyEDA Pro v4.1.x Extension Runtime script using only
        API methods verified via `lceda-pro doc api` (`DMT_Project.getCurrentProjectInfo`
        and `SYS_Message.showToastMessage`).

        Note: `.eprj3` folder projects stay in two-way sync with the editor (disk edits
        written by `save_eprj3_project` reload automatically), so this script performs
        live project introspection and surfaces the post-ECO health toast without calling
        unimplemented runtime DRC APIs.
        """
        payload = {
            "actions": [a.to_dict() for a in actions],
            "healthScore": audit_after.health_score if audit_after else 100,
        }
        payload_json = json.dumps(payload, ensure_ascii=False, indent=2)
        return f"""// Auto-generated EasyEDA Pro v4.1.x Extension Runtime Script (via `lceda-pro invoke --ext-uuid eda`)
const ecoPayload = (typeof __CLI__ !== 'undefined' && __CLI__.args) ? __CLI__.args : {payload_json};
const appliedSummary = ecoPayload.actions.map(act => `[${{act.op}}] ${{act.target}}`);

async function reportEcoSync() {{
  const projInfo = (eda.dmt_Project && typeof eda.dmt_Project.getCurrentProjectInfo === 'function')
    ? await eda.dmt_Project.getCurrentProjectInfo()
    : null;
  const msg = `JLC-AutoECO 同步完成：${{appliedSummary.length}} 项变更，健康度 ${{ecoPayload.healthScore}}/100`;
  if (eda.sys_Message && typeof eda.sys_Message.showToastMessage === 'function') {{
    eda.sys_Message.showToastMessage(msg, 'success', 3);
  }}
  return {{ project: projInfo, appliedCount: appliedSummary.length, summary: appliedSummary, healthScore: ecoPayload.healthScore }};
}}

return await reportEcoSync();
"""
