# Autonomous Multi-Agent Research Report Generator

A Gradio-based Hugging Face Spaces app that generates research reports using an autonomous multi-agent workflow.

The app asks clarification questions, performs web research, writes a Markdown report, evaluates the report with multiple models, lets a supervisor agent decide whether to finalize, rewrite, or research more, and allows the user to export the report as PDF or DOCX.

---

## Features

- Chat-based Gradio interface
- Small-talk and help-question handling
- Clarifier Agent asks 3–4 questions one by one
- Planner Agent creates a structured research plan
- Research Agent searches the web using Tavily, Brave Search, or SerpAPI
- Writer Agent creates a Markdown report
- Evaluator Manager runs multiple evaluators:
  - OpenAI evaluator
  - Gemini evaluator
  - optional Claude evaluator
- Supervisor Agent decides:
  - finalize
  - rewrite
  - research more
- Automatic retry/rewrite/research cycles
- Stops when confidence is high enough or max cycles are reached
- Markdown report displayed in the right-side panel
- PDF and DOCX export
- Optional SendGrid email backend through Email Manager Agents
- Hugging Face Spaces compatible

---

## `.env` example

```env
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GEMINI_API_KEY=

SEARCH_PROVIDER=tavily
TAVILY_API_KEY=
BRAVE_API_KEY=
SERPAPI_API_KEY=
MAX_SEARCH_RESULTS=2

PLANNER_MODEL=gpt-4o-mini
RESEARCHER_MODEL=gpt-4o-mini
SUPERVISOR_MODEL=gpt-4o-mini
EVALUATOR_OPENAI_MODEL=gpt-4o-mini

CLARIFIER_MODEL=litellm/anthropic/claude-sonnet-4-6
WRITER_MODEL=litellm/gemini/gemini-3.5-flash
EVALUATOR_GEMINI_MODEL=litellm/gemini/gemini-3.5-flash
EVALUATOR_CLAUDE_MODEL=litellm/anthropic/claude-sonnet-4-6
USE_CLAUDE_EVALUATOR=true

MAX_CYCLES=3
MIN_CONFIDENCE=0.7

SENDGRID_API_KEY=
SENDER_EMAIL=
REPORT_TO_EMAIL=
SEND_EMAIL_AFTER_REPORT=true
```

---

## Project Structure

```text
autonomous-report-agents/
├── app.py
├── requirements.txt
├── README.md
├── .env.example
└── src/
    ├── __init__.py
    ├── agents.py
    ├── config.py
    ├── prompts.py
    ├── search_tools.py
    ├── exports.py
    └── email_manager.py
