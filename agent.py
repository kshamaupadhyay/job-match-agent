"""
Job Match Agent
---------------
Give it a job posting (a Greenhouse board name + job id). Claude reads the job, reads your resume,
checks which required skills your resume shows, and saves a short match report.

Run:  .venv/bin/python agent.py <greenhouse_board> <job_id>
e.g.  .venv/bin/python agent.py knowbe4 8990318002

How it works (the "agent loop"):
  1. We send Claude the task plus a list of TOOLS it may use.
  2. Claude replies. If it wants a tool, the reply contains a tool_use block (tool name + inputs).
  3. OUR code runs that tool and sends the result back as a tool_result.
  4. Repeat until Claude says it is done (stop_reason == "end_turn").
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

import anthropic

MODEL = "claude-opus-5-5"
MAX_STEPS = 10                      # safety cap: never loop forever
HERE = Path(__file__).parent
RESUME_FILE = HERE / "resume.txt"   # plain-text copy of your resume (kept out of git)
REPORTS_DIR = HERE / "reports"


# ---------------------------------------------------------------------------
# 1. THE TOOLS: plain Python functions. Claude never runs these itself; it asks, we run them.
# ---------------------------------------------------------------------------

def fetch_job(board: str, job_id: str) -> str:
    """Download one job posting from Greenhouse's free public API."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", board) or not re.fullmatch(r"\d+", job_id):
        raise ValueError("board must be letters/numbers/dashes and job_id must be digits")
    url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "job-match-agent"})
    with urllib.request.urlopen(req, timeout=20) as r:
        job = json.load(r)
    import html
    text = re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(job.get("content", ""))))
    text = re.sub(r"\s+", " ", text).strip()
    return json.dumps({
        "title": job.get("title"),
        "location": (job.get("location") or {}).get("name"),
        "url": job.get("absolute_url"),
        "description": text[:12000],   # trim very long postings to keep cost down
    })


def read_resume() -> str:
    """Return the resume as plain text."""
    if not RESUME_FILE.exists():
        raise FileNotFoundError("resume.txt not found next to agent.py")
    return RESUME_FILE.read_text()


def check_skills(skills: list) -> str:
    """For each skill, check (case-insensitive) whether the resume text mentions it.
    This is deterministic code, so the 'found / missing' answer is a fact, not a guess by the model."""
    resume = read_resume().lower()
    found = [s for s in skills if s.lower() in resume]
    missing = [s for s in skills if s.lower() not in resume]
    pct = round(100 * len(found) / len(skills)) if skills else 0
    return json.dumps({"found": found, "missing": missing, "match_percent": pct})


def save_report(filename: str, markdown: str) -> str:
    """Save the final report as a markdown file in reports/."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", Path(filename).stem)[:60] or "report"
    REPORTS_DIR.mkdir(exist_ok=True)
    path = REPORTS_DIR / f"{safe}.md"
    path.write_text(markdown)
    return f"saved to {path}"


# Tool DESCRIPTIONS: this is what Claude sees. Clear descriptions = better tool use.
TOOLS = [
    {
        "name": "fetch_job",
        "description": "Fetch a job posting from a company's Greenhouse job board. Returns title, location, url and the full description text.",
        "input_schema": {
            "type": "object",
            "properties": {
                "board": {"type": "string", "description": "Greenhouse board name, e.g. 'knowbe4'"},
                "job_id": {"type": "string", "description": "Numeric Greenhouse job id"},
            },
            "required": ["board", "job_id"],
        },
    },
    {
        "name": "read_resume",
        "description": "Read the candidate's resume as plain text.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "check_skills",
        "description": "Given a list of short skill keywords required by the job (e.g. 'SQL', 'Power BI', 'variance analysis'), "
                       "report which ones appear in the resume and which are missing. Use short keywords, not sentences.",
        "input_schema": {
            "type": "object",
            "properties": {"skills": {"type": "array", "items": {"type": "string"}}},
            "required": ["skills"],
        },
    },
    {
        "name": "save_report",
        "description": "Save the final match report as a markdown file. Call this once, at the end.",
        "input_schema": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Short name, e.g. 'knowbe4_financial_analyst'"},
                "markdown": {"type": "string", "description": "The full report in markdown"},
            },
            "required": ["filename", "markdown"],
        },
    },
]

# Map tool names to the Python functions that run them.
TOOL_FUNCTIONS = {"fetch_job": fetch_job, "read_resume": read_resume,
                  "check_skills": check_skills, "save_report": save_report}


def run_tool(name: str, tool_input: dict) -> tuple[str, bool]:
    """Run one tool. Returns (result_text, is_error). Errors go back to Claude so it can recover."""
    try:
        return str(TOOL_FUNCTIONS[name](**tool_input)), False
    except Exception as e:
        return f"Error running {name}: {e}", True


# ---------------------------------------------------------------------------
# 2. THE AGENT LOOP
# ---------------------------------------------------------------------------

SYSTEM = """You are a job-match assistant for an entry-level data / financial analyst.
Steps: fetch the job, read the resume, pull out the 8-15 most important hard skills and tools the job asks for,
check them with check_skills, then save a short markdown report with:
- job title, company, location, link
- match percent and a one-line verdict (strong / medium / weak fit)
- skills found vs missing (from check_skills, do not guess)
- the 3 resume points most relevant to this job
- for each missing skill: one honest sentence on how to address it in an interview
Never invent experience the resume does not show. Keep the report under 300 words."""


def main(board: str, job_id: str):
    client = anthropic.Anthropic()   # uses your `ant auth login` sign-in automatically
    messages = [{"role": "user", "content": f"Analyze Greenhouse job {job_id} on board '{board}' against my resume."}]
    total_in = total_out = 0

    for step in range(1, MAX_STEPS + 1):
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=SYSTEM,
            tools=TOOLS,
            messages=messages,
            # Server-side fallback: if Opus 5.5 declines a request, the API retries on a fallback model automatically.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        total_in += response.usage.input_tokens
        total_out += response.usage.output_tokens

        # Always save Claude's full reply (all blocks) into the conversation history.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":            # Claude is finished
            break
        if response.stop_reason == "refusal":             # declined (even after fallback)
            print("Claude declined this request.")
            break
        if response.stop_reason == "max_tokens":          # reply cut off; tool inputs may be incomplete
            print("Reply was cut off (max_tokens). Try again or raise max_tokens.")
            break
        if response.stop_reason == "pause_turn":          # long turn paused; send it back to continue
            continue

        # stop_reason == "tool_use": run every tool Claude asked for, send all results back together
        results = []
        for block in response.content:
            if block.type == "tool_use":
                shown = {k: (v[:40] + "...") if isinstance(v, str) and len(v) > 40 else v for k, v in block.input.items()}
                print(f"  step {step}: Claude calls {block.name}({shown})")
                output, is_error = run_tool(block.name, block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": output, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    else:
        print(f"Stopped after {MAX_STEPS} steps (safety cap).")

    for block in response.content:
        if block.type == "text":
            print("\n" + block.text)
    cost = total_in / 1e6 * 4 + total_out / 1e6 * 20     # Opus 5.5: $4 in / $20 out per million tokens
    print(f"\nTokens in: {total_in} | out: {total_out} | approx cost: ${cost:.3f}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: .venv/bin/python agent.py <greenhouse_board> <job_id>")
    main(sys.argv[1], sys.argv[2])
