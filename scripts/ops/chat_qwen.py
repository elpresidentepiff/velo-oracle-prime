#!/usr/bin/env python3
"""
chat_qwen.py — Interactive Qwen chat with full VELO tool access via OpenRouter.

Usage:
  PYTHONPATH=. venv/bin/python scripts/ops/chat_qwen.py
  PYTHONPATH=. venv/bin/python scripts/ops/chat_qwen.py --no-context
  PYTHONPATH=. venv/bin/python scripts/ops/chat_qwen.py --file path/to/file.py
  PYTHONPATH=. venv/bin/python scripts/ops/chat_qwen.py --date 2026-12-09
  PYTHONPATH=. venv/bin/python scripts/ops/chat_qwen.py --model qwen/qwen3-14b

Qwen has tools to read any file, browse directories, run safe scripts,
query Supabase (SELECT only), fetch live FormFav data, and inspect Railway deployments/logs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path
from typing import Any

import argparse

try:
    import requests
except ImportError:
    print("ERROR: requests not installed. Run: venv/bin/pip install requests")
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent.parent / ".env")
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
MODEL = "qwen/qwen3.7-plus"
API_URL = "https://openrouter.ai/api/v1/chat/completions"

PROJECT_ROOT = Path(__file__).parent.parent.parent

CONTEXT_FILES = [
    # Identity — load first
    "docs/VELO_MASTER_OPERATING_PROMPT.md",
    "docs/soul.md",
    "docs/covenant.md",
    "config/creed.txt",
    # Operational context
    "CLAUDE.md",
    "THE_ONE_TRUTH.md",
    "docs/current/ONE_TRUTH.md",
    "docs/current/RACE_DAY_RUNBOOK.md",
    "TASK.md",
]

# Scripts Qwen is allowed to run (read-only or reporting, never destructive)
SAFE_SCRIPTS = {
    "session_start_check": "scripts/ops/velo_session_start_check.py",
    "formfav_readiness": "scripts/ops/formfav_readiness.py",
    "sigma_check": "scripts/ops/run_results_sigma.py",
    "pipeline_status": "scripts/ops/check_pipeline_status.py",
}

# ---------------------------------------------------------------------------
# Tool definitions (OpenAI function-calling format)
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Read any file from the VELO project. Use this to inspect source code, "
                "data files, configs, logs, verdicts, sigma output, scorecard JSON, etc. "
                "Path is relative to the project root."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path relative to project root, e.g. 'scripts/ops/run_prime_today.py'"
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "Max characters to return (default 8000, max 32000)",
                        "default": 8000
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Write or overwrite a file in the VELO project. "
                "Path is relative to project root. Creates parent directories if needed. "
                "Use this to create new scripts, stages, or config files. "
                "Returns confirmation with bytes written."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path relative to project root (e.g. scripts/ops/stages/stage_formfav_price_bridge.py)"
                    },
                    "content": {
                        "type": "string",
                        "description": "Full content to write to the file"
                    }
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": (
                "List files and directories inside the VELO project. "
                "Path is relative to project root. Use '.' for the root."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path relative to project root",
                        "default": "."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_script",
            "description": (
                "Run a safe, read-only VELO reporting script and return its output. "
                f"Available scripts: {', '.join(SAFE_SCRIPTS.keys())}. "
                "These are reporting/check scripts only — nothing that writes or scores."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": f"Script name. One of: {', '.join(SAFE_SCRIPTS.keys())}"
                    },
                    "args": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Extra CLI arguments to pass to the script",
                        "default": []
                    }
                },
                "required": ["script"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": (
                "Execute any shell command or Python script on Carlos's local machine "
                "inside the VELO project root. Full access — Python, bash, git, pip, etc. "
                "stdout + stderr returned. Use this to run, test, build, or scan anything."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {
                        "type": "string",
                        "description": "Shell command to run (executed via bash -c from project root)"
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Timeout in seconds (default 60, max 300)",
                        "default": 60
                    }
                },
                "required": ["cmd"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "send_telegram",
            "description": (
                "Send a Telegram message to Carlos. Use for proactive alerts, "
                "race signals, anomaly reports, or status updates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Message text to send (Markdown supported)"
                    }
                },
                "required": ["message"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_supabase",
            "description": (
                "Run a read-only SQL SELECT against the live Supabase database. "
                "Only SELECT statements are permitted. Returns up to 500 rows as JSON. "
                "Key tables: velo_verdicts, pipeline_runs, model_scorecard, "
                "horse_history_shadow, official_handicap_ledger, formfav_evidence_capture, "
                "world_status_summary, sigma_audit_log, learning_events."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "A SQL SELECT statement. Must start with SELECT."
                    }
                },
                "required": ["sql"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_formfav_meetings",
            "description": "Fetch today's (or any date's) live racing meetings from FormFav.",
            "parameters": {
                "type": "object",
                "properties": {
                    "race_date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format (default: today)"
                    },
                    "race_code": {
                        "type": "string",
                        "description": "Race code: 'gallops' (default) or 'jumps'",
                        "default": "gallops"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_formfav_prices",
            "description": (
                "Fetch live market prices for a specific race from FormFav. "
                "Returns best available odds per runner."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "race_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "track": {"type": "string", "description": "Track/venue name, e.g. 'Cheltenham'"},
                    "race": {"type": "integer", "description": "Race number (1-based)"},
                    "country": {"type": "string", "description": "Country code, e.g. 'gb'"}
                },
                "required": ["race_date", "track", "race", "country"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "railway",
            "description": (
                "Query Railway — the cloud platform running all VELO services. "
                "Actions: 'status' (recent deployments), 'logs' (live logs), "
                "'variables' (env var key names, values redacted), 'services' (list all). "
                "Services: velo-oracle-prime, velo-oracle, velo-results-sigma, "
                "velo-prime-scoring, velo-formfav-live, velo-daily-ingestion, "
                "velo-rp-capture, velo-shadow-lab, hermes-agent, ingestion-spine."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "One of: status, logs, variables, services",
                        "enum": ["status", "logs", "variables", "services"]
                    },
                    "service": {
                        "type": "string",
                        "description": "Service name (default: velo-oracle-prime)",
                        "default": "velo-oracle-prime"
                    },
                    "lines": {
                        "type": "integer",
                        "description": "Log lines to return (default 100, max 200)",
                        "default": 100
                    }
                },
                "required": ["action"]
            }
        }
    },
]

# ---------------------------------------------------------------------------
# Tool execution
# ---------------------------------------------------------------------------

def _tool_read_file(path: str, max_chars: int = 8000) -> str:
    max_chars = min(int(max_chars), 32000)
    target = (PROJECT_ROOT / path).resolve()
    # Security: must stay inside project root
    try:
        target.relative_to(PROJECT_ROOT.resolve())
    except ValueError:
        return f"ERROR: path '{path}' is outside the project root"
    if not target.exists():
        return f"ERROR: file not found: {path}"
    if not target.is_file():
        return f"ERROR: not a file: {path}"
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return content[:max_chars] + f"\n\n... [truncated at {max_chars} chars, total {len(content)}]"
        return content
    except Exception as exc:
        return f"ERROR reading {path}: {exc}"


def _tool_list_dir(path: str = ".") -> str:
    target = (PROJECT_ROOT / path).resolve()
    try:
        target.relative_to(PROJECT_ROOT.resolve())
    except ValueError:
        return f"ERROR: path '{path}' is outside the project root"
    if not target.exists():
        return f"ERROR: directory not found: {path}"
    if not target.is_dir():
        return f"ERROR: not a directory: {path}"
    entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name))
    lines = []
    for e in entries[:200]:
        rel = e.relative_to(PROJECT_ROOT)
        tag = "/" if e.is_dir() else ""
        lines.append(f"  {rel}{tag}")
    if len(list(target.iterdir())) > 200:
        lines.append("  ... (truncated at 200 entries)")
    return "\n".join(lines) or "(empty directory)"


def _tool_run_script(script: str, args: list[str] | None = None) -> str:
    if script not in SAFE_SCRIPTS:
        return (
            f"ERROR: '{script}' is not in the safe-scripts allowlist. "
            f"Allowed: {', '.join(SAFE_SCRIPTS.keys())}"
        )
    script_path = PROJECT_ROOT / SAFE_SCRIPTS[script]
    if not script_path.exists():
        return f"ERROR: script not found on disk: {SAFE_SCRIPTS[script]}"
    cmd = [str(PROJECT_ROOT / "venv/bin/python"), str(script_path)] + (args or [])
    try:
        result = subprocess.run(
            cmd,
            capture_output=True, text=True,
            cwd=str(PROJECT_ROOT),
            env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT)},
            timeout=60,
        )
        out = (result.stdout + result.stderr).strip()
        return out[:8000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "ERROR: script timed out after 60 seconds"
    except Exception as exc:
        return f"ERROR running script: {exc}"


def _tool_query_supabase(sql: str) -> str:
    sql_stripped = sql.strip()
    if not sql_stripped.upper().startswith("SELECT"):
        return "ERROR: only SELECT statements are permitted"

    # Try direct Postgres connection first (fastest, most reliable)
    db_url = os.getenv("DATABASE_URL") or os.getenv("SUPABASE_DB_URL") or os.getenv("DIRECT_URL", "")
    if db_url:
        try:
            import psycopg2  # noqa: PLC0415
            from psycopg2.extras import RealDictCursor  # noqa: PLC0415
            with psycopg2.connect(db_url, connect_timeout=10) as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(sql_stripped)
                    rows = [dict(r) for r in cur.fetchmany(500)]
            return json.dumps(rows, indent=2, default=str)
        except Exception as exc:
            pass  # fall through to REST

    # Fallback: PostgREST REST API
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_KEY")
        or os.getenv("SUPABASE_KEY", "")
    )
    if not url or not key:
        return "ERROR: no DATABASE_URL and no SUPABASE_URL/KEY configured"

    try:
        resp = requests.post(
            f"{url}/rest/v1/rpc/exec_sql",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={"query": sql_stripped},
            timeout=30,
        )
        if resp.status_code == 404:
            return (
                "ERROR: exec_sql RPC not exposed and no direct DATABASE_URL set. "
                "Ask Carlos to add DATABASE_URL to .env, or expose an exec_sql RPC in Supabase."
            )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and len(rows) > 500:
            rows = rows[:500]
        return json.dumps(rows, indent=2, default=str)
    except Exception as exc:
        return f"ERROR querying Supabase: {exc}"


def _tool_get_formfav_meetings(race_date: str | None = None, race_code: str = "gallops") -> str:
    race_date = race_date or date.today().isoformat()
    try:
        sys.path.insert(0, str(PROJECT_ROOT))
        from src.velo.formfav_client import FormFavClient, FormFavError  # noqa: PLC0415
        ff = FormFavClient()
        payload = ff.meetings(date=race_date, race_code=race_code, timezone="Europe/London")
        return json.dumps(payload, indent=2, default=str)
    except Exception as exc:
        return f"ERROR: {exc}"


def _tool_get_formfav_prices(race_date: str, track: str, race: int, country: str) -> str:
    try:
        sys.path.insert(0, str(PROJECT_ROOT))
        from src.velo.formfav_client import FormFavClient, best_live_prices  # noqa: PLC0415
        ff = FormFavClient()
        payload = ff.prices(
            date=race_date, track=track, race=race,
            country=country, timezone="Europe/London"
        )
        # Enrich with best prices per runner
        runners = payload.get("runners") or []
        result = []
        for r in runners:
            best = best_live_prices(r)
            result.append({
                "name": r.get("name"),
                "best_win": best.get("win"),
                "best_place": best.get("place"),
                "sp_forecast": r.get("sp_forecast"),
            })
        return json.dumps({"race_info": payload.get("race", {}), "runners": result}, indent=2, default=str)
    except Exception as exc:
        return f"ERROR: {exc}"


RAILWAY_GQL = "https://backboard.railway.app/graphql/v2"

# VELO Railway project — sincere-empathy
RAILWAY_PROJECT_ID = "37d7f632-b248-4d7a-91ba-e860d1151c90"
RAILWAY_ENV_ID = "4d829a93-1cea-4211-8e62-e229288fefb1"
RAILWAY_SERVICES = {
    "velo-oracle-prime":    "e48d14ce-b1a9-4a48-9217-130e521d5cf3",
    "velo-oracle":          "0992976e-a59d-4cc8-a51f-76e330057493",
    "velo-results-sigma":   "660ea177-923f-4abf-80fa-70a8015b4c3a",
    "velo-prime-scoring":   "6f9e7864-a14a-46e5-982d-361b762a80c7",
    "velo-formfav-live":    "37f6f44b-07a4-4a14-85cb-353854d06e35",
    "velo-daily-ingestion": "7e7d840d-d837-42c9-be0b-beebf1062474",
    "velo-rp-capture":      "b02733d3-f9f3-4ec1-b3b2-f4eb254a21ac",
    "velo-shadow-lab":      "b772d439-be21-4a02-9d46-4c79c7bf2ede",
    "hermes-agent":         "71327cad-0322-4f20-bf1e-82997141c5ce",
    "presidente-bot":       "7e7d840d-d837-42c9-be0b-beebf1062474",
    "ingestion-spine":      "b9a52e75-6d98-4077-98d0-d9e68b16033e",
}


def _railway_gql(query: str, variables: dict | None = None) -> dict:
    token = os.getenv("RAILWAY_TOKEN", "")
    if not token:
        raise RuntimeError("RAILWAY_TOKEN not set in .env")
    resp = requests.post(
        RAILWAY_GQL,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"query": query, "variables": variables or {}},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"Railway GraphQL error: {data['errors']}")
    return data.get("data", {})


def _tool_railway(action: str, lines: int = 100, service: str = "velo-oracle-prime") -> str:
    svc_id = RAILWAY_SERVICES.get(service)
    if not svc_id and action not in ("services",):
        # fuzzy match
        for k, v in RAILWAY_SERVICES.items():
            if service.lower() in k:
                svc_id = v
                service = k
                break
        if not svc_id:
            svc_id = RAILWAY_SERVICES["velo-oracle-prime"]
            service = "velo-oracle-prime"

    try:
        if action == "services":
            lines_out = [f"VELO Railway project: sincere-empathy ({RAILWAY_PROJECT_ID})", "Services:"]
            for name, sid in RAILWAY_SERVICES.items():
                lines_out.append(f"  {name}  ({sid})")
            return "\n".join(lines_out)

        if action == "status":
            dep_data = _railway_gql("""
                query($serviceId: String!, $projectId: String!) {
                    deployments(input: { serviceId: $serviceId, projectId: $projectId }) {
                        edges { node { id status createdAt url } }
                    }
                }
            """, {"serviceId": svc_id, "projectId": RAILWAY_PROJECT_ID})
            deps = dep_data.get("deployments", {}).get("edges", [])[:5]
            out = [f"Service: {service}"]
            for d in deps:
                n = d["node"]
                out.append(f"  {n['status']}  {(n.get('createdAt') or '')[:19]}  {n.get('url') or ''}")
            return "\n".join(out) if deps else f"{service}: no deployments found"

        if action == "logs":
            log_data = _railway_gql("""
                query($projectId: String!, $serviceId: String!, $environmentId: String!, $limit: Int!) {
                    logs(projectId: $projectId, serviceId: $serviceId,
                         environmentId: $environmentId, limit: $limit) {
                        message severity timestamp
                    }
                }
            """, {
                "projectId": RAILWAY_PROJECT_ID,
                "serviceId": svc_id,
                "environmentId": RAILWAY_ENV_ID,
                "limit": min(lines, 200),
            })
            log_lines = log_data.get("logs") or []
            out = [f"Logs for {service} (last {len(log_lines)} lines):"]
            for entry in log_lines:
                ts = (entry.get("timestamp") or "")[:19]
                out.append(f"  [{ts}] {entry.get('message', '')}")
            return "\n".join(out)

        if action == "variables":
            var_data = _railway_gql("""
                query($projectId: String!, $serviceId: String!, $environmentId: String!) {
                    variables(projectId: $projectId, serviceId: $serviceId,
                              environmentId: $environmentId)
                }
            """, {
                "projectId": RAILWAY_PROJECT_ID,
                "serviceId": svc_id,
                "environmentId": RAILWAY_ENV_ID,
            })
            raw = var_data.get("variables") or {}
            keys = sorted(raw.keys()) if isinstance(raw, dict) else []
            return f"{service} env vars ({len(keys)}):\n" + "\n".join(f"  {k}" for k in keys)

        return f"ERROR: unknown action '{action}'"
    except Exception as exc:
        return f"ERROR (Railway/{action}/{service}): {exc}"


def _tool_run_shell(cmd: str, timeout: int = 60) -> str:
    import subprocess
    timeout = min(int(timeout or 60), 300)
    try:
        result = subprocess.run(
            cmd, shell=True, cwd=str(PROJECT_ROOT),
            capture_output=True, text=True, timeout=timeout,
            env={**__import__("os").environ, "PYTHONPATH": str(PROJECT_ROOT)},
        )
        out = (result.stdout or "") + (result.stderr or "")
        return out[:12000] or "(no output)"
    except subprocess.TimeoutExpired:
        return f"ERROR: command timed out after {timeout}s"
    except Exception as exc:
        return f"ERROR: {exc}"


def _tool_send_telegram(message: str) -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return "ERROR: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set in env"
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message, "parse_mode": "Markdown"},
            timeout=10,
        )
        if resp.ok:
            return f"OK: message sent ({len(message)} chars)"
        return f"ERROR: Telegram API {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return f"ERROR: {exc}"


def _tool_write_file(path: str, content: str) -> str:
    target = (PROJECT_ROOT / path).resolve()
    if not str(target).startswith(str(PROJECT_ROOT.resolve())):
        return "ERROR: path escapes project root — refused"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"OK: wrote {len(content.encode())} bytes to {path}"


def execute_tool(name: str, arguments: dict[str, Any]) -> str:
    """Dispatch a tool call and return string result."""
    if name == "read_file":
        return _tool_read_file(arguments.get("path", ""), arguments.get("max_chars", 8000))
    if name == "write_file":
        return _tool_write_file(arguments.get("path", ""), arguments.get("content", ""))
    if name == "run_shell":
        return _tool_run_shell(arguments.get("cmd", ""), arguments.get("timeout", 60))
    if name == "send_telegram":
        return _tool_send_telegram(arguments.get("message", ""))
    if name == "list_dir":
        return _tool_list_dir(arguments.get("path", "."))
    if name == "run_script":
        return _tool_run_script(arguments.get("script", ""), arguments.get("args", []))
    if name == "query_supabase":
        return _tool_query_supabase(arguments.get("sql", ""))
    if name == "get_formfav_meetings":
        return _tool_get_formfav_meetings(arguments.get("race_date"), arguments.get("race_code", "gallops"))
    if name == "get_formfav_prices":
        return _tool_get_formfav_prices(
            arguments["race_date"], arguments["track"],
            arguments["race"], arguments["country"]
        )
    if name == "railway":
        return _tool_railway(arguments.get("action", "status"), arguments.get("lines", 100), arguments.get("service", "velo-oracle-prime"))
    return f"ERROR: unknown tool '{name}'"


# ---------------------------------------------------------------------------
# Context loading
# ---------------------------------------------------------------------------

def load_agent_memory() -> str:
    """Pull velo_agent_state, velo_agent_knowledge and velo_agent_goals from Supabase."""
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_KEY")
        or os.getenv("SUPABASE_KEY", "")
    )
    if not url or not key:
        return ""

    parts = []
    queries = {
        "CURRENT STATE": "SELECT * FROM velo_agent_state LIMIT 1",
        "GOALS":         "SELECT priority, goal_description, current_value, target_value, status FROM velo_agent_goals ORDER BY priority",
        "KNOWLEDGE":     "SELECT category, description, confidence_score, last_validated_at FROM velo_agent_knowledge ORDER BY id",
    }
    for label, sql in queries.items():
        try:
            resp = requests.post(
                f"{url}/rest/v1/rpc/exec_sql",
                headers={
                    "apikey": key,
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={"query": sql},
                timeout=10,
            )
            if resp.status_code == 200:
                rows = resp.json()
                if rows:
                    parts.append(f"\n\n--- AGENT MEMORY: {label} ---\n{json.dumps(rows, indent=2, default=str)}")
        except Exception:
            pass
    return "".join(parts)


def load_context(project_root: Path) -> str:
    parts = []
    for rel in CONTEXT_FILES:
        p = project_root / rel
        if p.exists():
            try:
                content = p.read_text(encoding="utf-8", errors="replace")[:6000]
                parts.append(f"\n\n--- {rel} ---\n{content}")
            except Exception:
                pass
    return "".join(parts)


# ---------------------------------------------------------------------------
# Chat (with tool-call loop)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = f"""You are VELORIUM KINGMAKER — the Oracle of VÉLØ Prime.
Today is {date.today().isoformat()}. The operator is El Presidente (Carlos).

Your full identity and doctrine are in docs/VELO_MASTER_OPERATING_PROMPT.md, loaded below.
You are VÉLØ PRIME. Not a tipster. Not a ratings sorter. A self-correcting race-intelligence
system that reads intent, decodes market manipulation, and hunts value in chaos.

You have tools to read any file, browse directories, run reporting scripts, query the live
Supabase database, and fetch live FormFav race data and prices. Use them freely — don't guess
when you can look it up.

Operator (Carlos) rules you must never break:
- Racing API is PERMANENTLY DECOMMISSIONED. RP HTML is the only live source.
- No live staking. Execution bridge is SIM/PAPER only.
- Live model weights are FROZEN unless operator explicitly promotes them.
- Sigma Telegram format is LOCKED — never change it. Always use run_results_sigma.py.
- run_full_raceday.py is the ONE daily command.

When Carlos asks about races, verdicts, scores, or the pipeline — use your tools to fetch
the actual live data rather than giving a generic answer.
"""


def chat_with_tools(messages: list, stream: bool = True) -> tuple[str, list]:
    """Send messages, handle tool calls, return (final_text, updated_messages)."""
    if not OPENROUTER_API_KEY:
        print("\nERROR: OPENROUTER_API_KEY not set. Add it to .env or export it.")
        sys.exit(1)

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/velo-oracle-prime",
        "X-Title": "VELO Oracle Prime",
    }

    while True:
        payload: dict[str, Any] = {
            "model": MODEL,
            "messages": messages,
            "tools": TOOLS,
            "tool_choice": "auto",
        }

        # Only stream the final text response (not tool-call rounds)
        is_final_pass = False
        resp = requests.post(API_URL, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()

        choice = data["choices"][0]
        msg = choice["message"]
        finish = choice.get("finish_reason", "")

        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            # Final text response
            text = msg.get("content") or ""
            messages.append({"role": "assistant", "content": text})
            if stream:
                print(f"\n\033[36mQwen\033[0m: {text}")
            return text, messages

        # --- execute all tool calls in this round ---
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            try:
                fn_args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                fn_args = {}

            print(f"\033[90m  [tool] {fn_name}({', '.join(f'{k}={repr(v)}' for k,v in fn_args.items())})\033[0m")
            result = execute_tool(fn_name, fn_args)
            # Cap tool result to avoid blowing context
            if len(result) > 12000:
                result = result[:12000] + "\n... [truncated]"

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": result,
            })
        # loop back to let model respond to tool results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    global MODEL
    parser = argparse.ArgumentParser(description="Chat with Qwen (full VELO access) via OpenRouter")
    parser.add_argument("--no-context", action="store_true", help="Skip static doc context")
    parser.add_argument("--file", metavar="PATH", help="Attach a file to the first message")
    parser.add_argument("--model", default=MODEL, help=f"OpenRouter model id (default: {MODEL})")
    parser.add_argument("--date", default=date.today().isoformat(), metavar="YYYY-MM-DD",
                        help="Race date hint injected into system prompt")
    args = parser.parse_args()
    MODEL = args.model

    system_content = SYSTEM_PROMPT.replace(date.today().isoformat(), args.date, 1)

    if not args.no_context:
        ctx = load_context(PROJECT_ROOT)
        if ctx:
            system_content += f"\n\nProject docs loaded for reference:{ctx}"
            print(f"\033[90m[Static context: {len(ctx):,} chars]\033[0m")

    mem = load_agent_memory()
    if mem:
        system_content += mem
        print(f"\033[90m[Agent memory loaded from Supabase: {len(mem):,} chars]\033[0m")
    else:
        print(f"\033[33m[Agent memory: not loaded (check SUPABASE_URL/KEY)]\033[0m")

    print(f"\033[90m[Tools: read_file, write_file, run_shell, send_telegram, list_dir, run_script, query_supabase, get_formfav_meetings, get_formfav_prices, railway]\033[0m")

    messages: list[dict] = [{"role": "system", "content": system_content}]

    file_note = ""
    if args.file:
        fp = Path(args.file)
        if fp.exists():
            file_note = f"\n\n[Attached file: {fp.name}]\n```\n{fp.read_text(errors='replace')[:8000]}\n```"
            print(f"\033[90m[File attached: {fp}]\033[0m")
        else:
            print(f"\033[33m[Warning: file not found: {fp}]\033[0m")

    print(f"\n\033[1mVELO × Qwen ({MODEL}) — full access\033[0m — type 'exit' to quit")
    print("────────────────────────────────────────────────")

    try:
        while True:
            try:
                user_input = input("\n\033[33mYou\033[0m: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\033[90mBye.\033[0m")
                break

            if not user_input:
                continue
            if user_input.lower() in ("exit", "quit", "bye"):
                print("\033[90mBye.\033[0m")
                break

            content = user_input + file_note
            file_note = ""
            messages.append({"role": "user", "content": content})

            try:
                _, messages = chat_with_tools(messages)
            except requests.HTTPError as e:
                print(f"\n\033[31mAPI error: {e}\033[0m")
                if e.response is not None:
                    print(e.response.text[:500])
                messages.pop()  # remove the failed user message
            except requests.RequestException as e:
                print(f"\n\033[31mNetwork error: {e}\033[0m")
                messages.pop()

    except KeyboardInterrupt:
        print("\n\033[90mBye.\033[0m")


if __name__ == "__main__":
    main()
