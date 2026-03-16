"""
AI Integration – Zhipu AI for job fit evaluation and open-ended answers.
Uses a cheap/fast model for Yes/No fit and a premium model for tailored text.
"""

import json
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from zhipuai import ZhipuAI

load_dotenv()

# Model names – adjust if your Zhipu account uses different identifiers
MODEL_FAST = "glm-4.7-flash"   # For evaluate_job_fit and extract_job_listings_from_page
MODEL_PREMIUM = "glm-4.7-flash"  # For answer_question

PROFILE_PATH = Path(__file__).resolve().parent / "master_profile.json"


def _get_client() -> ZhipuAI:
    api_key = os.environ.get("ZHIPUAI_API_KEY")
    if not api_key or api_key == "your_glm_api_key_here":
        raise ValueError("Set ZHIPUAI_API_KEY in .env with your Zhipu AI API key.")
    return ZhipuAI(api_key=api_key)


def _load_profile() -> dict:
    if not PROFILE_PATH.exists():
        raise FileNotFoundError(f"Create {PROFILE_PATH} with your profile data.")
    return json.loads(PROFILE_PATH.read_text())


def evaluate_job_fit(job_description_html: str, job_context: str = "") -> str:
    """
    Use GLM to compare job requirements with master_profile.json.
    Returns "Yes" for reasonable fits, "No" only for clear mismatches.
    Logs verdict and AI reason to the "jaa" logger (run.log) for tracing.
    job_context: optional string like "Senior Data Analyst | NYC DoF" for the log.
    """
    client = _get_client()
    profile = _load_profile()
    profile_str = json.dumps(profile, indent=2)

    prompt = f"""You are a job-match evaluator. Your goal is to say Yes when the candidate is a reasonable fit, so they get more applications to consider.

Candidate profile:
{profile_str}

Job description (HTML):
{job_description_html[:12000]}

Rules:
- Say Yes if the job is in tech, data, software, IT, or analytics and the candidate's skills (Python, SQL, data, ML, etc.) or education (CS degree) are relevant, even if not every requirement is met. Transferable skills count.
- Say Yes for entry-level, student, or "no exam required" roles when the candidate's background is in the same general area.
- Say Yes when in doubt; only say No for a clear mismatch (e.g. senior/executive when candidate is early-career, or a completely unrelated field like nursing or trades).
- Ignore strict years-of-experience numbers if the candidate has relevant projects, coursework, or internship experience.

You MUST reply with exactly two lines so we can log your reasoning:
Line 1: Yes or No
Line 2: Reason: (one short sentence explaining why; e.g. "Candidate has Python and CS degree; role is tech." or "Role requires 10+ years executive experience.")

If the job description text is missing or very short, assume a tech/government role and prefer Yes with reason "Job text unclear; assuming tech role." """

    response = client.chat.completions.create(
        model=MODEL_FAST,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=150,
    )
    raw = (response.choices[0].message.content or "").strip()
    answer_upper = raw.upper()

    # Parse verdict (first word or first line)
    verdict = "No"
    if answer_upper.startswith("YES") or " YES " in answer_upper or answer_upper == "YES":
        verdict = "Yes"

    # Parse reason: after "Reason:", or second line, or rest of response after Yes/No
    reason = ""
    for sep in ["Reason:", "reason:", "REASON:"]:
        if sep in raw:
            reason = raw.split(sep, 1)[-1].strip().strip('."')
            break
    if not reason and "\n" in raw:
        lines = [l.strip() for l in raw.split("\n") if l.strip()]
        if len(lines) >= 2:
            reason = lines[-1]
            if reason.lower().startswith("reason:"):
                reason = reason[7:].strip()
    # Use everything after the first word as reason (e.g. "No. Role is executive level." or "Yes. Skills align.")
    if not reason and len(raw) > 3:
        parts = raw.split(None, 1)
        first = (parts[0] or "").upper()
        if first.startswith("YES") or first.startswith("NO"):
            rest = (parts[1] or "").strip() if len(parts) > 1 else ""
            if rest:
                reason = re.sub(r"^Reason:\s*", "", rest, flags=re.I).strip().strip('."')
    if not reason:
        reason = "(no reason given)"

    log = logging.getLogger("jaa")
    log.debug("[Job fit] raw response: %r", raw)
    log.info("[Job fit] verdict=%s | reason=%s | job=%s", verdict, reason, job_context or "(no context)")

    return verdict


def extract_job_listings_from_page(page_html: str, page_url: str, max_listings: int = 25) -> list[dict]:
    """
    Use GLM to extract job listing URLs, titles, and companies from a job search results page.
    Returns a list of dicts: [{"url": "...", "title": "...", "company": "..."}, ...].
    URLs are normalized to absolute form using page_url when needed.
    """
    from urllib.parse import urljoin, urlparse

    # Send more HTML so many job cards are visible (NYC City Jobs etc.)
    html_snippet = page_html[:45000].strip()
    if len(page_html) > 45000:
        html_snippet += "\n... [truncated]"

    client = _get_client()
    prompt = f"""You are extracting job listings from a job search results page.

Current page URL: {page_url}

HTML of the page:
{html_snippet}

From this HTML, find every link that goes to a single job's detail page. Look for:
- Links whose href contains "/job/" or "jid-" (e.g. cityjobs.nyc.gov/job/...-jid-12345)
- Any <a> tags that clearly point to one job posting

For each such link return:
- url: the full absolute URL (if href is relative like "/job/...", prepend the site origin from the current page URL)
- title: job title from the link text or nearby element
- company: employer name if visible, else "Unknown"

Return a JSON array only. Example:
[{{"url": "https://cityjobs.nyc.gov/job/engineer-jid-12345", "title": "Engineer", "company": "Unknown"}}]

Extract up to {max_listings} job listings. Skip duplicates. Output only the JSON array."""

    response = client.chat.completions.create(
        model=MODEL_FAST,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
    )
    raw = (response.choices[0].message.content or "").strip()
    # Remove markdown code block if present
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1] if "\n" in raw else raw[3:]
    if raw.endswith("```"):
        raw = raw.rsplit("```", 1)[0].strip()
    try:
        listings = json.loads(raw)
    except json.JSONDecodeError:
        return []

    if not isinstance(listings, list):
        return []

    base = f"{urlparse(page_url).scheme}://{urlparse(page_url).netloc}"
    seen = set()
    out = []
    for item in listings:
        if not isinstance(item, dict):
            continue
        url = (item.get("url") or "").strip()
        if not url:
            continue
        if not url.startswith("http"):
            url = urljoin(base, url)
        if url in seen:
            continue
        seen.add(url)
        out.append({
            "url": url,
            "title": (item.get("title") or "Unknown").strip() or "Unknown",
            "company": (item.get("company") or "Unknown").strip() or "Unknown",
        })
    return out[:max_listings]


def answer_question(question: str, context: str = "") -> str:
    """
    Use the premium model to generate a professional, tailored answer
    for an application form question (e.g. "Why do you want to work here?").
    """
    client = _get_client()
    profile = _load_profile()
    profile_str = json.dumps(profile, indent=2)
    qa = profile.get("qa_defaults", profile.get("Q&A", {}))

    prompt = f"""You are helping a job applicant write a short, professional form answer.

Candidate profile:
{profile_str}

Relevant Q&A (use for compliance-style questions):
{json.dumps(qa, indent=2)}

Application question: {question}
{f"Additional context (e.g. company/job): {context}" if context else ""}

Write a concise, professional answer (2–4 sentences). Use the profile and Q&A; do not invent facts. Output only the answer text, no preamble."""

    response = client.chat.completions.create(
        model=MODEL_PREMIUM,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=300,
    )
    return (response.choices[0].message.content or "").strip()
