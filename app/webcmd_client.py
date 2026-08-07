"""
webcmd_client.py — Browser automation layer for Sarathi.

Uses Playwright under the hood (the actual browser executor).
webcmd's CLI is used for learning/caching; Playwright executes live steps.

This wrapper exposes a clean interface:
    open_session(base_url) -> session_id
    get_page_state(session_id) -> structured page description
    execute_step(session_id, step) -> step_result
    close_session(session_id)
"""
from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeout,
)


@dataclass
class StepResult:
    success: bool
    extracted: str | None = None
    error: str | None = None
    page_url: str = ""


@dataclass
class BrowserSession:
    session_id: str
    base_url: str
    page: Page
    context: BrowserContext
    browser: Browser
    playwright_instance: Any
    log_lines: list[str] = field(default_factory=list)

    def log(self, msg: str) -> None:
        self.log_lines.append(msg)


# In-memory session store
_sessions: dict[str, BrowserSession] = {}

# Playwright manager (one per process)
_playwright_instance = None
_browser: Browser | None = None


async def _get_browser() -> Browser:
    global _playwright_instance, _browser
    if _browser is None or not _browser.is_connected():
        _playwright_instance = await async_playwright().start()
        _browser = await _playwright_instance.chromium.launch(
            headless=False,  # visible for demo — judges can see it happening
            slow_mo=300,     # slight delay so humans can follow the steps
        )
    return _browser


async def open_session(base_url: str) -> str:
    """Open a new browser session and return its session_id."""
    browser = await _get_browser()
    context = await browser.new_context(
        viewport={"width": 1280, "height": 720},
        ignore_https_errors=True,
    )
    page = await context.new_page()
    await page.goto(base_url, wait_until="domcontentloaded", timeout=15000)

    session_id = str(uuid.uuid4())
    _sessions[session_id] = BrowserSession(
        session_id=session_id,
        base_url=base_url,
        page=page,
        context=context,
        browser=browser,
        playwright_instance=_playwright_instance,
    )
    return session_id


async def get_page_state(session_id: str) -> dict[str, Any]:
    """
    Return a structured description of the current page for the LLM.
    Includes: url, title, visible text, interactive elements (id, name, text, tag).
    """
    session = _sessions.get(session_id)
    if not session:
        raise ValueError(f"No session: {session_id}")

    page = session.page
    await page.wait_for_load_state("domcontentloaded")

    url = page.url
    title = await page.title()

    # Grab visible text (trimmed)
    body_text = await page.evaluate("""
        () => {
            const el = document.body;
            return el ? el.innerText.replace(/\\s+/g, ' ').trim().slice(0, 3000) : '';
        }
    """)

    # Grab interactive elements with identifiers
    elements = await page.evaluate("""
        () => {
            const tags = ['a', 'button', 'input', 'select', 'textarea', '[id]', '[class]'];
            const seen = new Set();
            const results = [];
            document.querySelectorAll('a,button,input,select,textarea').forEach(el => {
                const info = {
                    tag: el.tagName.toLowerCase(),
                    id: el.id || null,
                    name: el.name || null,
                    type: el.type || null,
                    text: (el.innerText || el.value || el.placeholder || '').trim().slice(0, 80),
                    href: el.href || null,
                    classes: el.className || null,
                };
                const key = JSON.stringify(info);
                if (!seen.has(key)) {
                    seen.add(key);
                    results.push(info);
                }
            });
            return results.slice(0, 50);  // cap at 50 to save tokens
        }
    """)

    return {
        "url": url,
        "title": title,
        "body_text": body_text,
        "elements": elements,
    }


async def execute_step(session_id: str, step: dict[str, Any]) -> StepResult:
    """
    Execute a single step dict against the live browser session.

    Supported actions: goto, type, click, wait_for, extract, select, scroll_into_view
    """
    session = _sessions.get(session_id)
    if not session:
        return StepResult(success=False, error=f"No session: {session_id}")

    page = session.page
    action = step.get("action")
    timeout = step.get("timeout", 8000)  # ms

    try:
        if action == "goto":
            target = step["target"]
            await page.goto(target, wait_until="domcontentloaded", timeout=15000)
            session.log(f"→ goto {target}")

        elif action == "type":
            selector = step["selector"]
            value = step.get("value", "")
            await page.wait_for_selector(selector, timeout=timeout)
            await page.fill(selector, value)
            session.log(f"→ type '{value}' into {selector}")

        elif action == "click":
            selector = step["selector"]
            await page.wait_for_selector(selector, timeout=timeout, state="visible")
            await page.click(selector)
            session.log(f"→ click {selector}")

        elif action == "wait_for":
            selector = step["selector"]
            await page.wait_for_selector(selector, timeout=timeout)
            session.log(f"→ wait_for {selector} ✓")

        elif action == "extract":
            selector = step["selector"]
            await page.wait_for_selector(selector, timeout=timeout)
            text = await page.inner_text(selector)
            result_key = step.get("result_key", "extracted")
            session.log(f"→ extract [{result_key}]: {text[:120].strip()}")
            return StepResult(success=True, extracted=text.strip(), page_url=page.url)

        elif action == "select":
            selector = step["selector"]
            value = step.get("value", "")
            await page.wait_for_selector(selector, timeout=timeout)
            await page.select_option(selector, value=value)
            session.log(f"→ select '{value}' in {selector}")

        elif action == "scroll_into_view":
            selector = step["selector"]
            el = await page.wait_for_selector(selector, timeout=timeout)
            await el.scroll_into_view_if_needed()
            session.log(f"→ scroll_into_view {selector}")

        else:
            return StepResult(success=False, error=f"Unknown action: {action!r}")

        return StepResult(success=True, page_url=page.url)

    except PlaywrightTimeout as e:
        msg = f"Timeout on step '{action}' selector={step.get('selector')!r}"
        session.log(f"✗ {msg}")
        return StepResult(success=False, error=msg)
    except Exception as e:
        msg = f"Step '{action}' failed: {e}"
        session.log(f"✗ {msg}")
        return StepResult(success=False, error=msg)


async def close_session(session_id: str) -> None:
    """Close browser context and remove the session."""
    session = _sessions.pop(session_id, None)
    if session:
        try:
            await session.context.close()
        except Exception:
            pass


def resolve_placeholders(steps: list[dict], user_context: dict) -> list[dict]:
    """
    Replace {{placeholder}} tokens in step values with user_context values.
    e.g. {{user.username}} -> user_context['user']['username']
         {{base_url}} -> user_context['base_url']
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
