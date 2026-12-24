# Job Match Agent

A small AI agent built on the Claude API. Give it a job posting and it decides on its own how to compare the job to my resume. It fetches the posting, reads the resume, picks the skills that matter, checks them with plain code, and saves a short match report.

I built it to learn how tool use and agent loops work in the Claude API, and to speed up my own job search.

## What it does

```
$ .venv/bin/python agent.py knowbe4 8990318002
  step 1: Claude calls fetch_job({'board': 'knowbe4', 'job_id': '8990318002'})
  step 1: Claude calls read_resume({})
  step 2: Claude calls check_skills({'skills': ['variance analysis', 'forecasting', 'P&L', 'Excel', ...]})
  step 3: Claude calls save_report({'filename': 'knowbe4_financial_analyst', ...})

Tokens in: 16053 | out: 1842 | approx cost: $0.101
```

The script never tells Claude what order to do things in. It gets a goal and four tools. In step 1 it chose to fetch the job and read the resume at the same time (two tool calls in one turn).

The report it writes looks like this (trimmed):

```markdown
## Match: 60%, Medium fit
**Found:** variance analysis, financial modeling, forecasting, budgeting, P&L, Excel, PowerPoint
**Missing:** Workday Adaptive Planning, pivot tables, CPA, SaaS, international finance

## How to address gaps
- Workday Adaptive Planning: say you haven't used it, and show how Excel/Python forecasting transfers.
```

## How it works

```
 you ──> goal + tool list ──> Claude
                                │  "I want to call fetch_job"   (tool_use block)
                                ▼
                     agent.py runs the tool
                                │  result                        (tool_result block)
                                ▼
                             Claude ── repeat until stop_reason == "end_turn"
```

| Tool | What it does | Why it's built this way |
|---|---|---|
| `fetch_job` | Downloads a posting from the free Greenhouse job board API | Inputs are validated before any web request |
| `read_resume` | Reads `resume.txt` | The resume stays local and is git-ignored |
| `check_skills` | Checks which skills appear in the resume | **Plain Python, not the model.** Found/missing is a fact, so Claude can't make up a match |
| `save_report` | Writes the markdown report to `reports/` | The filename is sanitized |

## Design choices

- **Manual agent loop.** I wrote the loop myself instead of using the SDK's tool runner, so I'd understand each step: append Claude's full reply, run every requested tool, and return all results in one message, matched by `tool_use_id`.
- **The model decides, code checks.** Claude picks which skills matter, and deterministic code checks them against the resume.
- **Errors go back to the model.** A failed tool returns `is_error: true` instead of crashing, so Claude can explain or retry.
- **Every stop reason is handled:** `end_turn`, `tool_use`, `pause_turn`, `max_tokens` and `refusal`.
- **Server-side fallback.** Requests use the `server-side-fallback-2026-07-01` beta with `fallbacks="default"`, so the API retries on a fallback model if Opus declines.
- **Cost controls.** A cap of 10 steps, job descriptions trimmed to 12K characters, and token and dollar cost printed after every run (about $0.10 per run on Claude Opus 5.5).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ant auth login                      # or set ANTHROPIC_API_KEY
pdftotext -layout your_resume.pdf resume.txt
.venv/bin/python agent.py <greenhouse_board> <job_id>
```

`board` and `job_id` come from a Greenhouse job URL: `job-boards.greenhouse.io/<board>/jobs/<job_id>`.

## Files

- `agent.py`: tools, tool descriptions, and the agent loop
- `step1_hello.py`: my first single Claude API call, kept as a learning step

## What I'd add next

- Support for Lever and Ashby job boards
- Run a whole shortlist and rank the jobs by match
- A small eval set (jobs with known good and bad fits) to measure the agent's verdicts
