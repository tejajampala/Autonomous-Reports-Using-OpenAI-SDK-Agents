from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")

    planner_model: str = os.getenv("PLANNER_MODEL", "gpt-4o-mini")
    researcher_model: str = os.getenv("RESEARCHER_MODEL", "gemini-3.5-flash")
    supervisor_model: str = os.getenv("SUPERVISOR_MODEL", "gpt-4o-mini")
    evaluator_openai_model: str = os.getenv("EVALUATOR_OPENAI_MODEL", "gpt-4o-mini")

    clarifier_model: str = os.getenv(
        "CLARIFIER_MODEL",
        "litellm/anthropic/claude-sonnet-4-6",
    )

    writer_model: str = os.getenv(
        "WRITER_MODEL",
        "litellm/gemini/gemini-3.5-flash",
    )

    evaluator_gemini_model: str = os.getenv(
        "EVALUATOR_GEMINI_MODEL",
        "litellm/gemini/gemini-3.5-flash",
    )

    evaluator_claude_model: str = os.getenv(
        "EVALUATOR_CLAUDE_MODEL",
        "litellm/anthropic/claude-sonnet-4-6",
    )

    use_claude_evaluator: bool = os.getenv("USE_CLAUDE_EVALUATOR", "false").lower() == "true"

    search_provider: str = os.getenv("SEARCH_PROVIDER", "tavily").lower()
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")
    brave_api_key: str = os.getenv("BRAVE_API_KEY", "")
    serpapi_api_key: str = os.getenv("SERPAPI_API_KEY", "")

    max_search_results: int = int(os.getenv("MAX_SEARCH_RESULTS", "4"))
    max_cycles: int = int(os.getenv("MAX_CYCLES", "4"))
    min_confidence: float = float(os.getenv("MIN_CONFIDENCE", "0.82"))

    sendgrid_api_key: str = os.getenv("SENDGRID_API_KEY", "")
    sender_email: str = os.getenv("SENDER_EMAIL", "")
    report_to_email: str = os.getenv("REPORT_TO_EMAIL", "")
    send_email_after_report: bool = os.getenv("SEND_EMAIL_AFTER_REPORT", "false").lower() == "true"

settings = Settings()