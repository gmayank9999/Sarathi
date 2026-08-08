"""
webcmd_bridge.py — Browser automation layer for Sarathi v2.

Powered entirely by webcmd CLI.
"""
from __future__ import annotations

import asyncio
import json
import re
import shlex
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class StepResult:
    success: bool
    extracted: str | None = None
    error: str | None = None
    page_url: str = ""


async def _run_webcmd_cli(*args: str, stdin: str | None = None) -> tuple[int, str, str]:
    """Run webcmd CLI asynchronously."""
    cmd = ["webcmd"] + list(args)
    
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE if stdin is not None else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd="d:\\Mayank\\Sarathi"  # Ensure it runs in workspace
    )
    
    if stdin is not None:
        stdout, stderr = await process.communicate(input=stdin.encode('utf-8'))
    else:
        stdout, stderr = await process.communicate()
        
    return process.returncode, stdout.decode('utf-8'), stderr.decode('utf-8')


async def open_session(base_url: str, session_name: str = "sarathi") -> str:
    """Open a new browser session via webcmd."""
    # We use webcmd browser run with stdin to just navigate
    program = f'await page.goto("{base_url}");\nreturn "opened";'
    
    code, stdout, stderr = await _run_webcmd_cli(
        "browser", session_name, "run", "--stdin",
        stdin=program
    )
    
    if code != 0:
        raise RuntimeError(f"Failed to open webcmd session: {stderr}")
        
    return session_name


async def get_page_snapshot(session_name: str = "sarathi") -> dict[str, Any]:
    """
    Return a structured description of the current page for the LLM.
    Uses webcmd snapshot to get the accessibility tree.
    """
    # 1. Get URL and Title via a quick run
    program = 'return { url: page.url(), title: await page.title() };'
    code, stdout, stderr = await _run_webcmd_cli(
        "browser", session_name, "run", "--stdin", "--max-output", "10000",
        stdin=program
    )
    
    if code != 0:
        raise RuntimeError(f"Failed to get page state: {stderr}")
        
    try:
        page_info = json.loads(stdout.strip())
    except json.JSONDecodeError:
        # Fallback if stdout isn't clean JSON
        page_info = {"url": "unknown", "title": "unknown"}
        
    # 2. Get accessibility tree snapshot
    snap_code, snap_stdout, snap_stderr = await _run_webcmd_cli(
        "browser", session_name, "snapshot", "--snapshot-mode", "act"
    )
    
    if snap_code != 0:
        raise RuntimeError(f"Failed to get page snapshot: {snap_stderr}")
        
    return {
        "url": page_info.get("url", ""),
        "title": page_info.get("title", ""),
        "body_text": "", # We don't need body_text with snapshot
        "elements": snap_stdout.strip(), # This is the webcmd ref tree
    }


async def execute_step(session_name: str, step: dict[str, Any]) -> StepResult:
    """
    Execute a single step dict against the live browser session via webcmd.
    
    Supported actions: goto, type, click, wait_for, extract, select, scroll_into_view
    """
    action = step.get("action")
    timeout = step.get("timeout", 8000)  # ms
    
    program = ""
    log_msg = ""
    
    # We construct a playwright program to pipe into `webcmd browser run`
    if action == "goto":
        target = step["target"]
        program = f'await page.goto("{target}", {{ waitUntil: "domcontentloaded", timeout: 15000 }}); return "ok";'
        log_msg = f"→ goto {target}"

    elif action == "type":
        selector = step["selector"]
        value = step.get("value", "")
        # Convert ref= selectors to playwright standard
        pw_selector = _webcmd_ref_to_playwright(selector)
        program = f"""
            await page.waitForSelector('{pw_selector}', {{ timeout: {timeout} }});
            await page.fill('{pw_selector}', '{value}');
            return "ok";
        """
        log_msg = f"→ type '{value}' into {pw_selector}"

    elif action == "click":
        selector = step["selector"]
        pw_selector = _webcmd_ref_to_playwright(selector)
        program = f"""
            await page.waitForSelector('{pw_selector}', {{ timeout: {timeout}, state: "visible" }});
            await page.click('{pw_selector}');
            return "ok";
        """
        log_msg = f"→ click {pw_selector}"

    elif action == "wait_for":
        selector = step["selector"]
        pw_selector = _webcmd_ref_to_playwright(selector)
        program = f"""
            await page.waitForSelector('{pw_selector}', {{ timeout: {timeout} }});
            return "ok";
        """
        log_msg = f"→ wait_for {pw_selector} ✓"

    elif action == "extract":
        selector = step["selector"]
        pw_selector = _webcmd_ref_to_playwright(selector)
        program = f"""
            await page.waitForSelector('{pw_selector}', {{ timeout: {timeout} }});
            const text = await page.innerText('{pw_selector}');
            return text;
        """
        log_msg = f"→ extract {pw_selector}"

    elif action == "select":
        selector = step["selector"]
        pw_selector = _webcmd_ref_to_playwright(selector)
        value = step.get("value", "")
        program = f"""
            await page.waitForSelector('{pw_selector}', {{ timeout: {timeout} }});
            await page.selectOption('{pw_selector}', '{value}');
            return "ok";
        """
        log_msg = f"→ select '{value}' in {pw_selector}"

    elif action == "scroll_into_view":
        selector = step["selector"]
        pw_selector = _webcmd_ref_to_playwright(selector)
        program = f"""
            const el = await page.waitForSelector('{pw_selector}', {{ timeout: {timeout} }});
            await el.scrollIntoViewIfNeeded();
            return "ok";
        """
        log_msg = f"→ scroll_into_view {pw_selector}"

    else:
        return StepResult(success=False, error=f"Unknown action: {action!r}")

    # Run the program
    code, stdout, stderr = await _run_webcmd_cli(
        "browser", session_name, "run", "--stdin",
        stdin=program
    )
    
    if code != 0:
        return StepResult(success=False, error=stderr.strip())
        
    result_text = stdout.strip()
    
    if action == "extract":
        return StepResult(success=True, extracted=result_text)
        
    return StepResult(success=True)


async def close_session(session_name: str = "sarathi") -> None:
    """Close browser context."""
    await _run_webcmd_cli("browser", session_name, "close")


def _webcmd_ref_to_playwright(selector: str) -> str:
    """
    If the LLM outputs `[ref=s4e]` (from the webcmd snapshot),
    we convert it to the internal webcmd playwright test-id attribute,
    which is standard for these snapshots.
    Usually we can just pass [data-ref="s4e"] if webcmd binds it, 
    but for safety we can just allow whatever selector the LLM provides 
    and let Playwright handle it. If webcmd act snapshot includes refs, 
    we need to ensure the LLM outputs Playwright-compatible locators.
    """
    # For now, return as is, assuming the LLM generates valid Playwright locators
    # based on the snapshot we provide.
    return selector.replace("'", "\\'")


def resolve_placeholders(steps: list[dict], user_context: dict) -> list[dict]:
    """
    Replace {{placeholder}} tokens in step values with user_context values.
    """
    import copy
    resolved = copy.deepcopy(steps)
    for step in resolved:
        for key, val in step.items():
            if isinstance(val, str) and "{{" in val:
                step[key] = _resolve_str(val, user_context)
    return resolved


def _resolve_str(template: str, ctx: dict) -> str:
    def replacer(m: re.Match) -> str:
        path = m.group(1).strip()
        parts = path.split(".")
        val = ctx
        for p in parts:
            if isinstance(val, dict):
                val = val.get(p, m.group(0))
            else:
                return m.group(0)
        return str(val)

    return re.sub(r"\{\{(.+?)\}\}", replacer, template)
