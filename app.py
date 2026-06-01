from __future__ import annotations

import re
from typing import Any

import gradio as gr

from src.agents import AgentState, ask_clarifying_questions, run_autonomous_report
from src.config import settings
from src.exports import markdown_to_docx, markdown_to_pdf

try:
    from src.email_manager import send_report_email
except Exception:
    send_report_email = None


APP_TITLE = "Autonomous Multi-Agent Research Report Generator"
MAX_CLARIFYING_QUESTIONS = 4
DEBUG_LOGS = True

EMPTY_REPORT_TEXT = (
    "## Report will appear here\n\n"
    "After the final clarification answer, the generated Markdown report will display here."
)


def log_step(step: str, detail: str = ""):
    if DEBUG_LOGS:
        text = f"[APP] {step}"
        if detail:
            text += f" | {detail}"
        print(text, flush=True)


def state_dict(s: AgentState | dict | None) -> dict:
    if isinstance(s, dict):
        return s
    if s is None:
        return {}
    return s.__dict__


def bot_message(text: str) -> dict[str, str]:
    return {"role": "assistant", "content": text}


def user_message(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def is_small_talk(message: str) -> bool:
    text = (message or "").strip().lower()
    return text in {
        "hi",
        "hello",
        "hey",
        "hiya",
        "good morning",
        "good afternoon",
        "good evening",
        "how are you",
        "how are you?",
        "how are you ?",
        "thanks",
        "thank you",
        "ok",
        "okay",
    }


def is_help_question(message: str) -> bool:
    text = (message or "").strip().lower()
    patterns = [
        "what is this",
        "what is this doing",
        "what does this do",
        "how does this work",
        "how can it help",
        "how can this help",
        "how can you help",
        "what can it search",
        "what can you search",
        "what can you do",
        "what topics can you research",
        "what reports can you create",
        "explain this app",
        "help",
    ]
    return any(pattern in text for pattern in patterns)


def ask_for_research_topic() -> str:
    return (
        "Hello! Please enter the research topic or report request you want me to work on.\n\n"
        "You can also ask:\n"
        "- What can you do?\n"
        "- What can you search?\n"
        "- How does this app work?\n\n"
        "Example topics:\n"
        "- Compare Tavily, Brave Search, and SerpAPI for AI agents in 2026\n"
        "- Latest data analyst job market trends in Australia\n"
        "- Best tools for deploying Gradio apps on Hugging Face Spaces"
    )


def app_help_message() -> str:
    return (
        "I create research reports using multiple agents.\n\n"
        "### How it works\n"
        "1. You enter a research topic.\n"
        "2. Claude Clarifier asks 3–4 questions one by one.\n"
        "3. OpenAI Planner creates a structured plan.\n"
        "4. Research Agent searches the web.\n"
        "5. Gemini Writer creates a markdown report.\n"
        "6. OpenAI/Gemini/optional Claude evaluators score the report.\n"
        "7. Supervisor decides whether to finalize, rewrite, or research more.\n"
        "8. You can export the report as PDF or DOCX.\n\n"
        "Please enter your research topic when ready."
    )


def parse_questions(raw: str) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []

    questions = []

    for line in raw.splitlines():
        line = re.sub(r"^[-*•\s]*\d+[\.)\:]\s*", "", line.strip())
        line = re.sub(r"^[-*•]\s*", "", line).strip()
        if line.endswith("?"):
            questions.append(line)

    if not questions:
        parts = re.split(r"(?<=\?)\s+", raw)
        questions = [part.strip() for part in parts if part.strip().endswith("?")]

    if not questions:
        questions = [
            "Who is the target audience for this report?",
            "Which region, industry, or date range should the research focus on?",
            "How detailed should the report be?",
            "Do you have any preferred sources or output style requirements?",
        ]

    cleaned = []
    seen = set()

    for question in questions:
        question = question.strip()
        if not question:
            continue
        if not question.endswith("?"):
            question += "?"

        key = question.lower()
        if key not in seen:
            cleaned.append(question)
            seen.add(key)

    return cleaned[:MAX_CLARIFYING_QUESTIONS]


def build_answer_summary(questions: list[str], answers: list[str]) -> str:
    return "\n\n".join(
        [
            f"Q{idx}: {question}\nA{idx}: {answer}"
            for idx, (question, answer) in enumerate(
                zip(questions, answers),
                start=1,
            )
        ]
    )


async def prepare_first_question(task: str) -> tuple[list[str], str]:
    log_step("clarifier started")
    raw_questions = await ask_clarifying_questions(task)
    questions = parse_questions(raw_questions)

    if not questions:
        questions = [
            "Who is the target audience for this report?",
            "Which region, industry, or date range should the research focus on?",
            "How detailed should the report be?",
            "Do you have any preferred sources or output style requirements?",
        ]

    log_step("clarifier completed", f"questions={len(questions)}")
    return questions, questions[0]


async def maybe_send_email(report_md: str) -> str:
    send_enabled = getattr(settings, "send_email_after_report", False)
    to_email = getattr(settings, "report_to_email", "")

    if not send_enabled:
        return ""

    if not to_email:
        return "\n\nEmail was not sent because `REPORT_TO_EMAIL` is missing."

    if send_report_email is None:
        return "\n\nEmail was not sent because `src.email_manager` could not be imported."

    try:
        log_step("email sending started", f"to={to_email}")
        email_status = await send_report_email(to_email, report_md)
        log_step("email sending completed", email_status)
        return f"\n\nEmail status: {email_status}"
    except Exception as exc:
        log_step("email sending failed", str(exc))
        return f"\n\nEmail failed: `{exc}`"


async def chat_workflow(message: str, history: list[dict[str, Any]], state: dict):
    """
    Returns 7 outputs:
    1. chatbot
    2. app_state
    3. visible report markdown
    4. hidden report markdown
    5. pdf_file
    6. docx_file
    7. user_input
    """
    state = state_dict(state)
    message = (message or "").strip()
    history = history or []

    log_step("chat_workflow called", f"status={state.get('status')}")

    if not message:
        history.append(bot_message("Please enter a research topic or answer the current question."))
        return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

    history.append(user_message(message))

    if not state or state.get("status") in {None, "idle", "complete"}:
        if is_small_talk(message):
            history.append(bot_message(ask_for_research_topic()))
            return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

        if is_help_question(message):
            history.append(bot_message(app_help_message()))
            return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

        try:
            questions, first_question = await prepare_first_question(message)
        except Exception as exc:
            history.append(
                bot_message(
                    "Clarifier failed.\n\n"
                    f"Error: `{exc}`\n\n"
                    "Check Claude/LiteLLM model configuration and API keys."
                )
            )
            return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

        state = {
            "status": "asking_clarification",
            "original_task": message,
            "clarification_questions_list": questions,
            "clarification_answers_list": [],
            "current_question_index": 0,
            "final_report": "",
        }

        history.append(
            bot_message(
                f"Before I start the research, I’ll ask {len(questions)} quick questions one by one.\n\n"
                f"**Question 1/{len(questions)}:** {first_question}"
            )
        )

        return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

    if state.get("status") == "asking_clarification":
        questions = state.get("clarification_questions_list", [])
        answers = state.get("clarification_answers_list", [])
        current_idx = int(state.get("current_question_index", 0))

        answers.append(message)

        next_idx = current_idx + 1
        state["clarification_answers_list"] = answers
        state["current_question_index"] = next_idx

        if next_idx < len(questions):
            history.append(
                bot_message(
                    f"**Question {next_idx + 1}/{len(questions)}:** {questions[next_idx]}"
                )
            )
            return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

        state["status"] = "running"
        history.append(bot_message("Thanks. Starting the autonomous research workflow now."))

        task = state.get("original_task", "")
        clarification_summary = build_answer_summary(questions, answers)

        try:
            result = await run_autonomous_report(task, clarification_summary)
        except Exception as exc:
            state["status"] = "error"
            error_text = str(exc)

            if "Insufficient Balance" in error_text or "402" in error_text:
                user_error = (
                    "The workflow failed because one of the model provider accounts has insufficient balance or credits.\n\n"
                    "Check your OpenAI, Gemini, Claude, or other provider billing/credits."
                )
            elif "429" in error_text or "quota" in error_text.lower():
                user_error = (
                    "The workflow failed because one of the model providers hit a quota or rate limit.\n\n"
                    f"Error: `{exc}`\n\n"
                    "Try again later, reduce MAX_CYCLES, or switch that model to gpt-4o-mini temporarily."
                )
            else:
                user_error = (
                    "The workflow failed.\n\n"
                    f"Error: `{exc}`\n\n"
                    "Check API keys, model names, LiteLLM provider setup, and search provider secrets."
                )

            history.append(bot_message(user_error))
            return history, state, EMPTY_REPORT_TEXT, "", None, None, ""

        state = result.__dict__
        email_note = await maybe_send_email(result.final_report)

        history.append(
            bot_message(
                "## Final report generated\n\n"
                "The report is displayed on the right."
                f"{email_note}"
            )
        )

        return (
            history,
            state,
            result.final_report,
            result.final_report,
            None,
            None,
            "",
        )

    if state.get("status") == "running":
        current_report = state.get("final_report", "") or EMPTY_REPORT_TEXT
        history.append(bot_message("A report is already running. Please wait for it to finish."))
        return history, state, current_report, state.get("final_report", ""), None, None, ""

    current_report = state.get("final_report", "") or EMPTY_REPORT_TEXT
    history.append(bot_message("Please click **Reset chat** to start a new report."))
    return history, state, current_report, state.get("final_report", ""), None, None, ""


def reset_chat():
    return [], {}, EMPTY_REPORT_TEXT, "", None, None, ""


def download_pdf(report_md: str):
    if not report_md:
        return None
    return markdown_to_pdf(report_md)


def download_docx(report_md: str):
    if not report_md:
        return None
    return markdown_to_docx(report_md)


force_dark_mode = """
function() {
    const url = new URL(window.location.href);
    if (url.searchParams.get('__theme') !== 'dark') {
        url.searchParams.set('__theme', 'dark');
        window.location.replace(url.toString());
    }
}
"""


with gr.Blocks(title=APP_TITLE) as demo:
    gr.Markdown(f"# {APP_TITLE}")

    gr.Markdown(
        f"**Planner:** `{settings.planner_model}` | "
        f"**Clarifier:** `{settings.clarifier_model}` | "
        f"**Writer:** `{settings.writer_model}` | "
        f"**Max cycles:** `{settings.max_cycles}`"
    )

    app_state = gr.State({})

    with gr.Row():
        with gr.Column(scale=1):
            chatbot = gr.Chatbot(
                label="Research Assistant Chat",
                elem_classes=["chatbot"],
            )

            user_input = gr.Textbox(
                label="Message",
                placeholder="Enter your report topic. You can also ask: What can you do?",
                lines=1,
            )

            with gr.Row():
                send_btn = gr.Button("Send / Continue", elem_id="send_btn")
                reset_btn = gr.Button("Reset chat")

            with gr.Row():
                pdf_btn = gr.Button("Generate PDF")
                docx_btn = gr.Button("Generate DOCX")

            with gr.Row(elem_id="download_files_row"):
                pdf_file = gr.File(
                        label="PDF",
                        elem_id="pdf_file_box",
                        height=80,
                )

                docx_file = gr.File(
                        label="DOCX",
                        elem_id="docx_file_box",
                        height=80,
                )
            hidden_report_md = gr.Textbox(visible=False)

        with gr.Column(scale=1):
            report = gr.Markdown(
                value=EMPTY_REPORT_TEXT,
                label="Markdown Report",
                elem_id="report_box",
            )

    send_btn.click(
        chat_workflow,
        inputs=[user_input, chatbot, app_state],
        outputs=[
            chatbot,
            app_state,
            report,
            hidden_report_md,
            pdf_file,
            docx_file,
            user_input,
        ],
    )

    user_input.submit(
        chat_workflow,
        inputs=[user_input, chatbot, app_state],
        outputs=[
            chatbot,
            app_state,
            report,
            hidden_report_md,
            pdf_file,
            docx_file,
            user_input,
        ],
    )

    reset_btn.click(
        reset_chat,
        outputs=[
            chatbot,
            app_state,
            report,
            hidden_report_md,
            pdf_file,
            docx_file,
            user_input,
        ],
    )

    pdf_btn.click(
        download_pdf,
        inputs=[hidden_report_md],
        outputs=[pdf_file],
    )

    docx_btn.click(
        download_docx,
        inputs=[hidden_report_md],
        outputs=[docx_file],
    )

    demo.load(fn=None, js=force_dark_mode)


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=2).launch(inbrowser=True, js=force_dark_mode)