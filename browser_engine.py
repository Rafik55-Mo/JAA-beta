"""
Browser Engine – Playwright-based automation for job boards.
Launch Chromium in headed mode for testing; save/load session to avoid repeated logins.
"""

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page, Playwright

# Path to persist cookies/session (so we don't trigger bot detection every run)
SESSION_STATE_PATH = Path(__file__).resolve().parent / "browser_session_state.json"


def launch_browser(headed: bool = True) -> tuple[Playwright, Browser, BrowserContext, Page]:
    """
    Launch Chromium. Use headed=True to watch the browser during testing.
    Returns (playwright, browser, context, page). Call playwright.stop() when done.
    """
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(headless=not headed)
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    )
    if SESSION_STATE_PATH.exists():
        try:
            context.add_cookies(json.loads(SESSION_STATE_PATH.read_text()))
        except Exception:
            pass
    page = context.new_page()
    return playwright, browser, context, page


def save_session(context: BrowserContext) -> None:
    """Persist cookies so next run can skip login."""
    cookies = context.cookies()
    SESSION_STATE_PATH.write_text(json.dumps(cookies, indent=2))


def login_to_job_board(
    page: Page,
    login_url: str,
    username_selector: str,
    password_selector: str,
    username: str,
    password: str,
    submit_selector: str = "button[type='submit'], input[type='submit'], [data-testid='login-submit']",
) -> bool:
    """
    Navigate to login URL, fill credentials, submit. Call save_session(context) after success.
    Adjust selectors for your target job board (e.g. LinkedIn, Indeed).
    """
    page.goto(login_url, wait_until="domcontentloaded")
    page.wait_for_selector(username_selector, timeout=15000)
    page.fill(username_selector, username)
    page.fill(password_selector, password)
    page.click(submit_selector)
    page.wait_for_load_state("networkidle", timeout=30000)
    return True
