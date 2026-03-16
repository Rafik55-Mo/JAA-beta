# Job Auto-Applier (JAA)

Automated job application flow: open a job search page, extract listings (AI or selectors), evaluate fit with AI (Zhipu/GLM), fill forms from your profile, upload resume, and log applications to CSV.

**Target:** NYC City Jobs (tech filter). Designed to be adaptable to other boards (e.g. LinkedIn, Indeed) with different URLs and selectors.

---

## Setup

1. **Virtual environment**  
   Mac/Linux: `source venv/bin/activate`  
   Windows: `.\venv\Scripts\activate`

2. **Dependencies**
   ```bash
   pip install playwright zhipuai python-dotenv pydantic
   playwright install
   ```

3. **Environment**  
   Create a `.env` in the project root with your Zhipu API key:
   ```
   ZHIPUAI_API_KEY=your_glm_api_key_here
   ```

4. **Profile and resume**
   - Edit `master_profile.json` (contact, experience, education, Q&A).
   - Add your resume PDF in the project folder (filename set in `main.py`, e.g. `Mohamed_Awadalla_Resume.pdf`).

---

## Usage

```bash
python main.py
```

- Browser runs in **headed** mode by default. After the run, press Enter in the terminal to close it.
- Job search URLs and max applications per run are set in `main.py` (`JOB_SEARCH_URLS`, `MAX_APPLICATIONS`).
- Applications are logged to `logs.csv`. Run logs (fit verdicts, reasons, errors) go to `run.log`.

---

## Project layout

| File / folder      | Purpose |
|--------------------|--------|
| `main.py`          | Orchestration: load search page → extract jobs → evaluate fit → apply → fill → submit → log. |
| `ai_logic.py`      | AI: job fit (Yes/No + reason), job listing extraction from HTML, form answers (Zhipu/GLM). |
| `browser_engine.py`| Playwright browser launch, session save/load. |
| `master_profile.json` | Your profile data and Q&A defaults. |
| `logs.csv`         | Log of applied jobs (created when at least one application is submitted). |
| `run.log`          | Detailed run log (fit verdicts, reasons, errors). |

---

## Known issue: scraping not working yet

**The scraping/application flow is currently not working end-to-end.**

- **Job listing extraction:** For [NYC City Jobs](https://cityjobs.nyc.gov/jobs) (e.g. tech filter `?options=188`), the page structure or selectors don’t reliably produce a list of job URLs. The script may report “No job listings found” or visit pages without successfully applying.
- **Apply / Submit buttons:** Even when jobs are found and the AI marks them as a fit, the logic that finds and clicks “Apply” and “Submit” on NYC City Jobs often fails (selectors or flow don’t match the live site).
- **Result:** The app opens the browser and runs through the pipeline, but **no (or very few) applications are actually submitted**. Fit verdicts and reasons are logged in `run.log` for debugging.

Fixing this will require:

1. Inspecting the live NYC City Jobs HTML/JS (and any redirects) to update **job listing selectors** or the **AI extraction** input.
2. Mapping the real **Apply** and **Submit** flow (buttons/links, modals, multi-step forms) and updating the selectors and steps in `main.py` / `browser_engine.py`.

Until then, treat this repo as **in development** and use the code and logs to adapt the logic to the current site behavior.

---

## License

Use and modify as you like. No warranty.
