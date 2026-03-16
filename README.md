# Job Auto-Applier

Automated job application flow: scrape a job search page, evaluate fit with AI, fill forms from your profile (and AI for open-ended questions), upload resume, and log applications.

## Setup

### 1. Virtual environment

- **Windows:** `.\venv\Scripts\activate`
- **Mac/Linux:** `source venv/bin/activate`

### 2. Install dependencies

```bash
pip install playwright zhipuai python-dotenv pydantic
playwright install
```

### 3. Environment

Create a `.env` in the project root:

```
ZHIPUAI_API_KEY=your_glm_api_key_here
```

### 4. Profile and resume

- Edit `master_profile.json` with your name, contact, experience, education, and Q&A (visa, veteran, disability, etc.).
- Place an ATS-friendly PDF resume in the project folder as `Mohamed_Awadalla's_Resume.pdf`.

## Safety limits (Phase 6)

- The script **stops after 10 successful applications** per run.
- Random delays (2–5 s before typing, 1–4 s before clicks) are used to mimic human behavior.
- **Run the script manually once a day** to avoid rate limits and bot detection.

## Usage

1. Activate the venv, then run:

   ```bash
   python main.py
   ```

2. The browser runs in **headed** mode by default so you can watch; switch to headless in `browser_engine.launch_browser(headed=False)` when you no longer need to observe.

3. After logging in to your job board once, use `save_session(context)` (e.g. after a manual login in a small script) so cookies are stored in `browser_session_state.json` and you don’t have to log in every run.

4. Applications are logged to `logs.csv` (columns: `applied_at`, `title`, `company`, `url`).

## Files

| File | Purpose |
|------|--------|
| `master_profile.json` | Your demographic data, experience, education, Q&A. |
| `browser_engine.py` | Playwright launch, session save/load, optional login helper. |
| `ai_logic.py` | `evaluate_job_fit()` (Yes/No) and `answer_question()` (tailored text). |
| `main.py` | Orchestration: search URL → scrape → evaluate → apply → fill → submit → log. |
| `Mohamed_Awadalla's_Resume.pdf` | Your resume (you add this). |
| `logs.csv` | Log of applied jobs. |

## Customization

- **Job search URL:** Set `JOB_SEARCH_URL` in `main.py` (e.g. pre-filtered LinkedIn/Indeed).
- **Selectors:** Scraping and form selectors in `main.py` and `browser_engine.py` are tuned for generic job boards; adjust for your target site (e.g. LinkedIn, Indeed).
- **AI models:** In `ai_logic.py`, `MODEL_FAST` is used for fit check, `MODEL_PREMIUM` for open-ended answers; change if your Zhipu account uses different model IDs (e.g. `glm-5`).
