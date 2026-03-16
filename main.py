"""
Main execution loop: navigate job search, scrape URLs, evaluate fit with AI,
apply when Yes, fill forms (profile + AI answers), upload resume, submit, log to logs.csv.
Safety: max 10 applications per run, randomized delays.
"""

import csv
import logging
import random
import re
import sys
import time
from pathlib import Path

from browser_engine import launch_browser, save_session
from ai_logic import evaluate_job_fit, answer_question, extract_job_listings_from_page

# Config
MAX_APPLICATIONS = 10
# NYC City Jobs – tech-only filter (options=188). Add page=2, page=3, ... to scrape more pages in one run.
JOB_SEARCH_URLS = [
    "https://cityjobs.nyc.gov/jobs?options=188&page=1",
    "https://cityjobs.nyc.gov/jobs?options=188&page=2",
    "https://cityjobs.nyc.gov/jobs?options=188&page=3",
]
RESUME_PATH = Path(__file__).resolve().parent / "Mohamed_Awadalla_Resume.pdf"
LOGS_CSV = Path(__file__).resolve().parent / "logs.csv"
RUN_LOG_FILE = Path(__file__).resolve().parent / "run.log"

# Human-like delay range (seconds)
DELAY_TYPING = (2, 5)
DELAY_NAV = (1, 3)
DELAY_CLICK = (1, 4)
RUN_HEADED = True  # If True, pause before closing browser so you can inspect


def setup_logging() -> logging.Logger:
    """Configure logging to console and run.log. Returns the logger."""
    log = logging.getLogger("jaa")
    log.setLevel(logging.DEBUG)
    log.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    # Console
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    log.addHandler(ch)
    # File (append)
    fh = logging.FileHandler(RUN_LOG_FILE, encoding="utf-8", mode="a")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    log.addHandler(fh)
    return log


def random_sleep(bounds: tuple[float, float]) -> None:
    time.sleep(random.uniform(*bounds))


def ensure_logs_header() -> None:
    if not LOGS_CSV.exists():
        LOGS_CSV.write_text("applied_at,title,company,url\n")
    else:
        line = LOGS_CSV.read_text().splitlines()[0]
        if "url" not in line.lower():
            LOGS_CSV.write_text("applied_at,title,company,url\n" + LOGS_CSV.read_text())


def append_log(title: str, company: str, url: str) -> None:
    ensure_logs_header()
    from datetime import datetime
    row = [datetime.utcnow().isoformat(), title, company, url]
    with open(LOGS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(row)


def get_search_page_html(page) -> str:
    """
    Get HTML of the current page for AI extraction.
    For cityjobs.nyc.gov we use full page content so the job list (often in a specific container) is included.
    """
    current_url = page.url
    if "cityjobs.nyc.gov" in current_url:
        return page.content()
    for sel in ["main", "article", "[role='main']", "#content", ".search-results", "body"]:
        el = page.query_selector(sel)
        if el:
            return el.inner_html()
    return page.content()


def scrape_job_listings(page) -> list[dict]:
    """
    Extract job listings from the current job search page.
    Uses GLM to parse the page when possible; falls back to selector-based URL extraction.
    Returns list of {"url", "title", "company"}.
    """
    current_url = page.url
    page_html = get_search_page_html(page)

    # Prefer GLM extraction so we get titles/companies and work across different site layouts
    log = logging.getLogger("jaa")
    try:
        listings = extract_job_listings_from_page(page_html, current_url, max_listings=25)
        if listings:
            log.debug("Job listings extracted via AI (%d listings)", len(listings))
            return listings
    except Exception as e:
        log.warning("AI extraction failed (%s), falling back to selectors.", e)

    # Fallback: selector-based URL extraction (no title/company)
    from urllib.parse import urljoin, urlparse
    base = f"{urlparse(current_url).scheme}://{urlparse(current_url).netloc}"
    urls = set()
    if "cityjobs.nyc.gov" in current_url:
        for a in page.query_selector_all('a[href*="/job/"], a[href*="jid-"]'):
            href = (a.get_attribute("href") or "").strip()
            if not href or "jid-" not in href:
                continue
            if not href.startswith("http"):
                href = urljoin(base, href)
            if "cityjobs.nyc.gov" in href and "/job/" in href:
                urls.add(href.split("?")[0] if "?" in href else href)
    if "linkedin.com" in current_url:
        for a in page.query_selector_all('a[href*="/jobs/"]'):
            href = a.get_attribute("href")
            if href and ("/jobs/view/" in href or "currentJobId" in href):
                urls.add(href.split("?")[0] if "?" in href else href)
    if "careers.mta.org" in current_url:
        for a in page.query_selector_all('a[href]'):
            href = a.get_attribute("href") or ""
            if "/job/" in href or "/search/jobs" in href:
                if href.startswith("/"):
                    href = "https://careers.mta.org" + href
                urls.add(href.split("?")[0] if "?" in href else href)
    if not urls:
        for a in page.query_selector_all("a[href]"):
            href = (a.get_attribute("href") or "").strip()
            if not href:
                continue
            if not href.startswith("http"):
                href = urljoin(base, href)
            if ("cityjobs.nyc.gov/job/" in href and "jid-" in href) or ("linkedin.com/jobs" in href and "view" in href):
                urls.add(href.split("?")[0] if "?" in href else href)

    return [{"url": u, "title": "Unknown", "company": "Unknown"} for u in list(urls)[:25]]


def get_job_description_html(page) -> str:
    """Get the main job description container HTML for AI evaluation."""
    # NYC City Jobs, MTA, LinkedIn, generic
    for sel in [
        "main",
        "article",
        "[role='main']",
        ".job-description",
        ".jobs-description__content",
        ".jobs-box__html-content",
        "[data-test-id='job-description']",
        ".description",
        ".job-details",
        ".job-content",
    ]:
        el = page.query_selector(sel)
        if el:
            return el.inner_html()[:15000]
    return page.content()[:15000]


def _personal(profile: dict, key: str, default: str = "") -> str:
    """Get value from personal_info (new format) or top-level (old format)."""
    info = profile.get("personal_info", profile)
    return info.get(key, profile.get(key, default))


def field_to_profile_value(label_lower: str, profile: dict) -> str | None:
    """Map common form labels to master_profile keys. Supports personal_info + qa_defaults format."""
    first = _personal(profile, "first_name", "").strip()
    last = _personal(profile, "last_name", "").strip()
    full_name = f"{first} {last}".strip() or profile.get("name", "")
    mapping = {
        "first name": first,
        "last name": last,
        "name": full_name,
        "email": _personal(profile, "email", ""),
        "phone": _personal(profile, "phone", ""),
        "location": _personal(profile, "location", ""),
        "linkedin": _personal(profile, "linkedin", "") or profile.get("linkedin_url", ""),
        "github": _personal(profile, "github", "") or profile.get("github_url", ""),
    }
    for key, value in mapping.items():
        if key in label_lower and value:
            return value
    qa = profile.get("qa_defaults", profile.get("Q&A", {}))
    if "visa" in label_lower or "sponsor" in label_lower:
        return qa.get("will_you_now_or_in_the_future_require_visa_sponsorship", qa.get("visa_sponsorship", ""))
    if "veteran" in label_lower:
        return qa.get("veteran_status", "")
    if "disability" in label_lower:
        return qa.get("disability_status", "")
    if "authorized" in label_lower or "legally" in label_lower or "work in the us" in label_lower:
        return qa.get("are_you_legally_authorized_to_work_in_the_us", "")
    if "gender" in label_lower:
        return qa.get("gender", "")
    if "race" in label_lower or "ethnicity" in label_lower:
        return qa.get("race_ethnicity", "")
    if "salary" in label_lower or "desired" in label_lower:
        return qa.get("desired_salary", "")
    return None


def fill_application_form(page, profile: dict) -> None:
    """Fill inputs from profile where possible; use AI for open-ended questions."""
    import json
    profile = profile or json.loads((Path(__file__).resolve().parent / "master_profile.json").read_text())

    # File input: resume
    file_input = page.query_selector('input[type="file"]')
    if file_input and RESUME_PATH.exists():
        random_sleep(DELAY_TYPING)
        file_input.set_input_files(str(RESUME_PATH))

    # Text inputs
    for inp in page.query_selector_all("input[type='text'], input[type='email'], input[type='tel'], textarea"):
        name = (inp.get_attribute("name") or inp.get_attribute("id") or inp.get_attribute("aria-label") or "").lower()
        label_el = page.query_selector(f"label[for='{inp.get_attribute('id')}']") if inp.get_attribute("id") else None
        label = (label_el.inner_text() if label_el else "").lower()
        combined = f"{name} {label}"
        value = field_to_profile_value(combined, profile)
        if value:
            random_sleep(DELAY_TYPING)
            inp.fill(value)
        else:
            # Open-ended: use AI
            if any(x in combined for x in ["why", "describe", "tell us", "cover", "additional"]):
                q = label or name or "Why do you want this role?"
                answer = answer_question(q)
                random_sleep(DELAY_TYPING)
                inp.fill(answer[:2000])


def click_apply(page) -> bool:
    """Find and click Apply (or Easy Apply). Returns True if clicked."""
    for text in ["Easy Apply", "Apply", "Apply now", "Apply for this job"]:
        btn = page.get_by_role("button", name=re.compile(text, re.I))
        if btn.count() > 0:
            random_sleep(DELAY_CLICK)
            btn.first.click()
            return True
    return False


def submit_application(page) -> bool:
    """Click Submit / Submit application."""
    for text in ["Submit", "Submit application", "Send application"]:
        btn = page.get_by_role("button", name=re.compile(text, re.I))
        if btn.count() > 0:
            random_sleep(DELAY_CLICK)
            btn.first.click()
            return True
    return False


def run():
    import json
    profile_path = Path(__file__).resolve().parent / "master_profile.json"
    profile = json.loads(profile_path.read_text()) if profile_path.exists() else {}

    if not RESUME_PATH.exists():
        print(f"Warning: {RESUME_PATH} not found. Add Mohamed_Awadalla_Resume.pdf for uploads.")

    log = setup_logging()
    log.info("========== Run starting ==========")
    log.info("Search URLs: %s", JOB_SEARCH_URLS)
    log.info("Max applications this run: %d", MAX_APPLICATIONS)

    playwright, browser, context, page = launch_browser(headed=True)
    applied_count = 0
    jobs_visited = 0
    jobs_skipped_fit = 0
    jobs_skipped_no_apply = 0
    jobs_skipped_no_submit = 0

    try:
        for search_url in JOB_SEARCH_URLS:
            if applied_count >= MAX_APPLICATIONS:
                break
            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
            except Exception as e:
                log.warning("Could not load %s: %s. Skipping.", search_url, e)
                continue
            log.info("Loaded search page: %s", search_url)
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            random_sleep(DELAY_NAV)
            # Wait for job links to appear (JS-rendered lists)
            if "cityjobs.nyc.gov" in search_url:
                try:
                    page.wait_for_selector('a[href*="/job/"], a[href*="jid-"]', timeout=10000)
                except Exception:
                    pass
            random_sleep((1, 2))

            job_listings = scrape_job_listings(page)
            if not job_listings:
                log.warning("No job listings found for %s", search_url)
                continue
            log.info("Found %d job listings on this page", len(job_listings))

            for job in job_listings:
                if applied_count >= MAX_APPLICATIONS:
                    print(f"Reached limit of {MAX_APPLICATIONS} applications. Stopping.")
                    break

                url = job["url"]
                list_title = job["title"]
                list_company = job["company"]
                jobs_visited += 1
                # Build job context for logging: use title|company, or slug from URL if both Unknown
                if (list_title or list_company) and (list_title != "Unknown" or list_company != "Unknown"):
                    job_context = f"{list_title} | {list_company}"
                else:
                    # e.g. .../job/application-developer-in-nyc-all-boros-jid-34154 -> "application developer in nyc all boros"
                    slug = re.search(r"/job/(.+)-jid-\d+", url)
                    job_context = slug.group(1).replace("-", " ") if slug else url
                log.info("--- Job %d: %s | %s | %s", jobs_visited, list_title, list_company, url)
                try:
                    page.goto(url, wait_until="domcontentloaded")
                    random_sleep(DELAY_NAV)

                    html = get_job_description_html(page)
                    verdict = evaluate_job_fit(html, job_context=job_context)
                    if verdict != "Yes":
                        jobs_skipped_fit += 1
                        log.info("  Fit: No (skipping - AI did not match)")
                        continue
                    log.info("  Fit: Yes")

                    if not click_apply(page):
                        jobs_skipped_no_apply += 1
                        log.warning("  Apply button: not found (skipping)")
                        continue
                    log.info("  Apply button: clicked")
                    random_sleep(DELAY_NAV)

                    fill_application_form(page, profile)
                    random_sleep(DELAY_CLICK)

                    if not submit_application(page):
                        jobs_skipped_no_submit += 1
                        log.warning("  Submit button: not found")
                        continue
                    random_sleep(DELAY_NAV)
                    title = page.title() or list_title or "Unknown"
                    company = list_company or "Unknown"
                    append_log(title, company, url)
                    applied_count += 1
                    log.info("  Submitted successfully. Applied #%d", applied_count)
                    print(f"Applied #{applied_count}: {title} | {company} | {url}")

                except Exception as e:
                    log.exception("  Error processing job: %s", e)
                    print(f"Error processing {url}: {e}")
                    continue

    finally:
        log.info("========== Run finished ==========")
        log.info("Applied: %d | Visited: %d | Skipped (fit=No): %d | Skipped (no Apply btn): %d | Skipped (no Submit): %d",
                 applied_count, jobs_visited, jobs_skipped_fit, jobs_skipped_no_apply, jobs_skipped_no_submit)
        if RUN_HEADED:
            print("\nRun finished. Press Enter to close the browser...")
            input()
        try:
            browser.close()
        except Exception:
            pass
        try:
            playwright.stop()
        except Exception:
            pass


if __name__ == "__main__":
    run()
