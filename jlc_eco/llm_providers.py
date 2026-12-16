"""
Universal Multi-Model Provider Gateway for JLC-AutoECO Agent.

Supports 12+ global and domestic LLM vendors out-of-the-box using zero external dependencies
(pure Python urllib.request HTTPS JSON client) + a built-in deterministic Neuro-Symbolic mode
for 100% reproducible offline CI / contest judging verification.

Supported Vendors (赛事多模型兼容性核验矩阵):
  1. deterministic : Built-in Neuro-Symbolic Hardware Planner (No API key needed, 100% offline)
  2. openai        : OpenAI (gpt-4o, gpt-4.1-mini, o3-mini) -> OPENAI_API_KEY
  3. anthropic     : Anthropic (claude-sonnet-4-20250514, claude-3-7-sonnet-latest) -> ANTHROPIC_API_KEY
  4. gemini        : Google Gemini (gemini-2.5-flash, gemini-2.5-pro) -> GEMINI_API_KEY
  5. deepseek      : DeepSeek (deepseek-chat, deepseek-reasoner) -> DEEPSEEK_API_KEY
  6. qwen          : Alibaba Qwen / DashScope (qwen-plus, qwen-max) -> DASHSCOPE_API_KEY
  7. glm           : Zhipu GLM (glm-4-plus, glm-4-flash) -> ZHIPUAI_API_KEY
  8. kimi          : Moonshot Kimi (moonshot-v1-32k, kimi-k2-0711-preview) -> MOONSHOT_API_KEY
  9. doubao        : ByteDance Volcengine Ark (doubao-1-5-pro-32k-250115) -> ARK_API_KEY
 10. qianfan       : Baidu Wenxin Qianfan v2 (ernie-4.5-8k-preview) -> QIANFAN_API_KEY
 11. minimax       : MiniMax (MiniMax-Text-01) -> MINIMAX_API_KEY
 12. siliconflow   : SiliconFlow (Qwen/Qwen2.5-Coder-32B-Instruct) -> SILICONFLOW_API_KEY
 13. ollama        : Local Ollama / vLLM OpenAI-compatible server (qwen2.5-coder:7b) -> OLLAMA_HOST
"""
from __future__ import annotations

import json
import os
import platform
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple


def resolve_env_var(name: str) -> str:
    """Read env var from process environment, falling back to Windows User/Machine registry."""
    if not name:
        return ""
    val = os.environ.get(name, "")
    if val:
        return val
    if platform.system().lower() == "windows":
        try:
            import winreg  # type: ignore

            for hive, subkey in (
                (winreg.HKEY_CURRENT_USER, r"Environment"),
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            ):
                try:
                    with winreg.OpenKey(hive, subkey) as k:
                        reg_val, _ = winreg.QueryValueEx(k, name)
                        if reg_val:
                            return str(reg_val).strip()
                except OSError:
                    continue
        except ImportError:
            pass
    return ""


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    vendor_label: str
    protocol: str  # "openai_compat" | "anthropic" | "gemini" | "deterministic"
    base_url: str
    default_model: str
    env_key: str


PROVIDER_REGISTRY: Dict[str, ProviderSpec] = {
    "deterministic": ProviderSpec(
        name="deterministic",
        vendor_label="Built-in Neuro-Symbolic Hardware Engine",
        protocol="deterministic",
        base_url="local://neuro-symbolic",
        default_model="neuro-symbolic-eco-v3",
        env_key="",
    ),
    "openai": ProviderSpec(
        name="openai",
        vendor_label="OpenAI",
        protocol="openai_compat",
        base_url="https://api.openai.com/v1/chat/completions",
        default_model="gpt-4o-mini",
        env_key="OPENAI_API_KEY",
    ),
    "anthropic": ProviderSpec(
        name="anthropic",
        vendor_label="Anthropic",
        protocol="anthropic",
        base_url="https://api.anthropic.com/v1/messages",
        default_model="claude-3-7-sonnet-latest",
        env_key="ANTHROPIC_API_KEY",
    ),
    "gemini": ProviderSpec(
        name="gemini",
        vendor_label="Google Gemini",
        protocol="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/models",
        default_model="gemini-2.5-flash",
        env_key="GEMINI_API_KEY",
    ),
    "deepseek": ProviderSpec(
        name="deepseek",
        vendor_label="DeepSeek (深度求索)",
        protocol="openai_compat",
        base_url="https://api.deepseek.com/chat/completions",
        default_model="deepseek-chat",
        env_key="DEEPSEEK_API_KEY",
    ),
    "qwen": ProviderSpec(
        name="qwen",
        vendor_label="Alibaba Cloud Qwen (阿里云通义千问)",
        protocol="openai_compat",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        default_model="qwen-plus",
        env_key="DASHSCOPE_API_KEY",
    ),
    "glm": ProviderSpec(
        name="glm",
        vendor_label="Zhipu AI (智谱清言 GLM)",
        protocol="openai_compat",
        base_url="https://open.bigmodel.cn/api/paas/v4/chat/completions",
        default_model="glm-4.7-flash",
        env_key="ZHIPUAI_API_KEY",
    ),
    "kimi": ProviderSpec(
        name="kimi",
        vendor_label="Moonshot AI (月之暗面 Kimi)",
        protocol="openai_compat",
        base_url="https://api.moonshot.cn/v1/chat/completions",
        default_model="kimi-k3",
        env_key="MOONSHOT_API_KEY",
    ),
    "doubao": ProviderSpec(
        name="doubao",
        vendor_label="ByteDance Volcengine (字节豆包)",
        protocol="openai_compat",
        base_url="https://ark.cn-beijing.volces.com/api/v3/chat/completions",
        default_model="doubao-seed-2-1-pro-260915",
        env_key="ARK_API_KEY",
    ),
    "qianfan": ProviderSpec(
        name="qianfan",
        vendor_label="Baidu Qianfan (百度文心千帆)",
        protocol="openai_compat",
        base_url="https://qianfan.baidubce.com/v2/chat/completions",
        default_model="ernie-4.5-8k-preview",
        env_key="QIANFAN_API_KEY",
    ),
    "minimax": ProviderSpec(
        name="minimax",
        vendor_label="MiniMax (稀宇科技)",
        protocol="openai_compat",
        base_url="https://api.minimax.chat/v1/text/chatcompletion_v2",
        default_model="MiniMax-Text-01",
        env_key="MINIMAX_API_KEY",
    ),
    "siliconflow": ProviderSpec(
        name="siliconflow",
        vendor_label="SiliconFlow (硅基流动)",
        protocol="openai_compat",
        base_url="https://api.siliconflow.cn/v1/chat/completions",
        default_model="Qwen/Qwen2.5-Coder-32B-Instruct",
        env_key="SILICONFLOW_API_KEY",
    ),
    "ollama": ProviderSpec(
        name="ollama",
        vendor_label="Ollama Local Runtime",
        protocol="openai_compat",
        base_url="http://127.0.0.1:11434/v1/chat/completions",
        default_model="qwen2.5-coder:7b",
        env_key="",
    ),
}


@dataclass
class LlmCallMetadata:
    provider: str
    vendor_label: str
    model: str
    latency_ms: int
    used_fallback: bool
    retry_count: int
    status: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Extract a JSON object from LLM text, stripping Markdown code fences, reasoning tags, and trailing commas."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fence_match.group(1) if fence_match else cleaned
    if not fence_match:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start : end + 1]
        else:
            raise ValueError("No valid JSON object found in model output")
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        # Repair trailing commas before } or ] (common in smaller models)
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        return json.loads(repaired)


def call_llm_json(
    provider_name: str,
    system_prompt: str,
    user_prompt: str,
    model_override: Optional[str] = None,
    api_key_override: Optional[str] = None,
    base_url_override: Optional[str] = None,
    timeout_sec: int = 180,
    max_retries: int = 2,
) -> Tuple[Dict[str, Any], LlmCallMetadata]:
    """
    Call any of the 12+ configured LLM providers and parse structured JSON output
    with automatic schema-repair retry.
    """
    key = provider_name.strip().lower()
    if key not in PROVIDER_REGISTRY:
        raise ValueError(f"Unsupported provider '{provider_name}'. Supported: {list(PROVIDER_REGISTRY.keys())}")

    spec = PROVIDER_REGISTRY[key]
    model = model_override or spec.default_model
    base_url = base_url_override or (
        os.environ.get("OLLAMA_HOST", "").rstrip("/") + "/v1/chat/completions"
        if key == "ollama" and os.environ.get("OLLAMA_HOST")
        else spec.base_url
    )
    api_key = api_key_override or (resolve_env_var(spec.env_key) if spec.env_key else "")

    if spec.protocol != "deterministic" and spec.env_key and not api_key:
        raise RuntimeError(
            f"Provider '{spec.name}' ({spec.vendor_label}) requires environment variable {spec.env_key} to be set."
        )

    t0 = time.perf_counter()
    last_err = ""
    current_user_prompt = user_prompt
    total_attempts = max_retries + 2

    for attempt in range(total_attempts):
        try:
            raw_reply = _dispatch_http_request(
                protocol=spec.protocol,
                base_url=base_url,
                api_key=api_key,
                model=model,
                system_prompt=system_prompt,
                user_prompt=current_user_prompt,
                timeout_sec=timeout_sec,
            )
            parsed = extract_json_object(raw_reply)
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return parsed, LlmCallMetadata(
                provider=spec.name,
                vendor_label=spec.vendor_label,
                model=model,
                latency_ms=elapsed_ms,
                used_fallback=False,
                retry_count=attempt,
                status="ok",
            )
        except urllib.error.HTTPError as http_exc:
            err_body = ""
            try:
                err_body = http_exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            last_err = f"HTTP {http_exc.code} {http_exc.reason}: {err_body}".strip()
            if http_exc.code in (429, 502, 503, 504) and attempt < total_attempts - 1:
                time.sleep(min(20.0, 4.0 * (2 ** attempt)))
                continue
            break
        except Exception as exc:
            last_err = str(exc)
            if attempt >= max_retries:
                break
            current_user_prompt = (
                f"{user_prompt}\n\n[SCHEMA REPAIR NOTICE]: Your previous response failed JSON parsing "
                f"with error: {last_err}. Return ONLY a single valid JSON object with key 'actions'."
            )

    raise RuntimeError(f"LLM provider '{spec.name}' ({model}) failed after {attempt + 1} attempts: {last_err}")


def _dispatch_http_request(
    protocol: str,
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_sec: int,
) -> str:
    headers = {"Content-Type": "application/json", "User-Agent": "JLC-AutoECO-Agent/0.3"}

    if protocol == "openai_compat":
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        temp_val = 1.0 if ("moonshot.cn" in base_url and "k3" in model.lower()) else 0.1
        body: Dict[str, Any] = {
            "model": model,
            "temperature": temp_val,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if any(dom in base_url for dom in ("openai.com", "bigmodel.cn", "dashscope.aliyuncs.com", "deepseek.com", "moonshot.cn", "volces.com", "siliconflow.cn")):
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(base_url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"])

    if protocol == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
        body = {
            "model": model,
            "max_tokens": 4096,
            "temperature": 0.1,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        req = urllib.request.Request(base_url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        blocks = data.get("content", [])
        return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")

    if protocol == "gemini":
        url = f"{base_url.rstrip('/')}/{model}:generateContent?key={api_key}"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["candidates"][0]["content"]["parts"][0]["text"])

    raise ValueError(f"Unsupported protocol: {protocol}")


def probe_ollama_server(timeout_sec: float = 1.5) -> Tuple[bool, str]:
    """Real network probe of the local Ollama service.

    GETs ``/api/tags`` on ``OLLAMA_HOST`` (default 127.0.0.1:11434) and only
    reports READY when the service answers with a JSON model list.
    """
    host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        req = urllib.request.Request(f"{host}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = [str(m.get("name", "")) for m in data.get("models", [])]
        if models:
            return True, ", ".join(models[:5])
        return False, "Ollama service responded but has no models pulled"
    except Exception as exc:
        return False, f"unreachable: {type(exc).__name__}"


def list_configured_providers() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for name, spec in PROVIDER_REGISTRY.items():
        if name == "ollama":
            ready, detail = probe_ollama_server()
        else:
            ready = True if not spec.env_key else bool(resolve_env_var(spec.env_key))
            detail = ""
        rows.append(
            {
                "provider": name,
                "vendor": spec.vendor_label,
                "default_model": spec.default_model,
                "env_key": spec.env_key or "(none / local)",
                "api_key_configured": ready,
                "probe_detail": detail,
            }
        )
    return rows
