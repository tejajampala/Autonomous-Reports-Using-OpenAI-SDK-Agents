from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal

from agents import Agent, Runner, function_tool
from pydantic import BaseModel, Field

from .config import settings
from .prompts import (
    CLARIFIER_INSTRUCTIONS,
    PLANNER_INSTRUCTIONS,
    RESEARCHER_INSTRUCTIONS,
    WRITER_INSTRUCTIONS,
    EVALUATOR_INSTRUCTIONS,
    SUPERVISOR_INSTRUCTIONS,
    REWRITER_INSTRUCTIONS,
)
from .search_tools import multi_search

DEBUG_AGENT_LOGS = True

def log_agent(agent: str, msg: str, detail: str = ""):
    if DEBUG_AGENT_LOGS:
        text = f"[AGENT] {agent} | {msg}"
        if detail:
            text += f" | {detail}"
        print(text, flush=True)

def err_text(exc: Exception) -> str:
    return str(exc) if str(exc) else repr(exc)

def err_type(text: str) -> str:
    t = text.lower()
    if "insufficient balance" in t or "402" in t:
        return "billing/credit issue"
    if "401" in t or "unauthorized" in t or "invalid_api_key" in t or "authentication" in t:
        return "api key/auth issue"
    if "404" in t or ("model" in t and "not found" in t):
        return "model/base_url issue"
    if "429" in t or "rate limit" in t:
        return "rate limit issue"
    if "timeout" in t or "timed out" in t:
        return "timeout/network issue"
    return "unknown error"

@dataclass
class AgentState:
    original_task: str = ""
    clarification_questions: str = ""
    clarification_answers: str = ""
    plan: str = ""
    cycles: List[Dict[str, Any]] = field(default_factory=list)
    final_report: str = ""
    confidence: float = 0.0
    status: str = "idle"

class ClarifierOutput(BaseModel):
    questions: List[str] = Field(description="3 to 4 clarification questions")

class PlannerOutput(BaseModel):
    task_understanding: str
    research_queries: List[str]
    report_sections: List[str]
    risks: List[str]
    success_criteria: List[str]

class SearchResult(BaseModel):
    query: str
    title: str = ""
    url: str = ""
    snippet: str = ""

class ResearchOutput(BaseModel):
    key_findings: List[str]
    source_notes: List[str]
    gaps: List[str]
    suggested_followup_queries: List[str]
    search_results: List[SearchResult]

class WriterOutput(BaseModel):
    markdown_report: str

class EvaluatorOutput(BaseModel):
    accuracy: float
    completeness: float
    clarity: float
    citation_quality: float
    usefulness: float
    confidence: float
    issues: List[str]
    recommended_action: Literal["finalize", "research_more", "rewrite"]

class SupervisorOutput(BaseModel):
    decision: Literal["finalize", "research_more", "rewrite"]
    reason: str
    instructions: str

class RewriteOutput(BaseModel):
    markdown_report: str

@function_tool
def web_search(queries: List[str]) -> List[Dict[str, Any]]:
    """Search the web using the configured search provider."""
    log_agent("Research Tool", "web_search called", f"queries={len(queries)}")
    return multi_search(queries)

clarifier_agent = Agent(
    name="Clarifier Agent",
    instructions=CLARIFIER_INSTRUCTIONS,
    model=settings.clarifier_model,
    output_type=ClarifierOutput,
)

planner_agent = Agent(
    name="Planner Agent",
    instructions=PLANNER_INSTRUCTIONS,
    model=settings.planner_model,
    output_type=PlannerOutput,
)

research_agent = Agent(
    name="Research Agent",
    instructions=RESEARCHER_INSTRUCTIONS,
    model=settings.researcher_model,
    tools=[web_search],
    output_type=ResearchOutput,
)

writer_agent = Agent(
    name="Writer Agent",
    instructions=WRITER_INSTRUCTIONS,
    model=settings.writer_model,
    output_type=WriterOutput,
)

openai_evaluator_agent = Agent(
    name="OpenAI Evaluator Agent",
    instructions=EVALUATOR_INSTRUCTIONS,
    model=settings.evaluator_openai_model,
    output_type=EvaluatorOutput,
)

gemini_evaluator_agent = Agent(
    name="Gemini Evaluator Agent",
    instructions=EVALUATOR_INSTRUCTIONS,
    model=settings.evaluator_gemini_model,
    output_type=EvaluatorOutput,
)

claude_evaluator_agent = Agent(
    name="Claude Evaluator Agent",
    instructions=EVALUATOR_INSTRUCTIONS,
    model=settings.evaluator_claude_model,
    output_type=EvaluatorOutput,
)

supervisor_agent = Agent(
    name="Supervisor Agent",
    instructions=SUPERVISOR_INSTRUCTIONS,
    model=settings.supervisor_model,
    output_type=SupervisorOutput,
)

rewriter_agent = Agent(
    name="Rewrite Agent",
    instructions=REWRITER_INSTRUCTIONS,
    model=settings.planner_model,
    output_type=RewriteOutput,
)

async def run_agent(agent: Agent, prompt: str, label: str):
    log_agent(label, "started", f"model={agent.model}")
    try:
        result = await Runner.run(agent, prompt)
        log_agent(label, "completed")
        return result.final_output
    except Exception as exc:
        text = err_text(exc)
        log_agent(label, "FAILED", f"type={err_type(text)}, error={text}")
        raise

async def ask_clarifying_questions(task: str) -> str:
    output: ClarifierOutput = await run_agent(
        clarifier_agent,
        f"Research topic:\n{task}\n\nAsk 3 to 4 clarification questions.",
        "Clarifier Agent",
    )
    questions = output.questions[:4]
    return "\n".join([f"{i + 1}. {q}" for i, q in enumerate(questions)])

async def make_plan(task: str, answers: str) -> PlannerOutput:
    prompt = f"Task:\n{task}\n\nClarification answers:\n{answers}"
    return await run_agent(planner_agent, prompt, "Planner Agent")

async def run_research(task: str, answers: str, plan: PlannerOutput, extra_instruction: str = "") -> ResearchOutput:
    prompt = (
        f"Task:\n{task}\n\n"
        f"Clarification answers:\n{answers}\n\n"
        f"Research queries:\n{plan.research_queries}\n\n"
        f"Report sections:\n{plan.report_sections}\n\n"
        f"Extra supervisor instruction:\n{extra_instruction}"
    )
    print(prompt)
    return await run_agent(research_agent, prompt, "Research Agent")

async def write_report(task: str, answers: str, plan: PlannerOutput, research: ResearchOutput, prior: str = "") -> str:
    prompt = (
        f"Task:\n{task}\n\n"
        f"Clarification answers:\n{answers}\n\n"
        f"Plan:\n{plan.model_dump_json(indent=2)}\n\n"
        f"Research:\n{research.model_dump_json(indent=2)}\n\n"
        f"Prior draft:\n{prior}"
    )
    output: WriterOutput = await run_agent(writer_agent, prompt, "Writer Agent")
    return output.markdown_report

async def run_one_evaluator(agent_obj: Agent, provider: str, report: str, task: str, answers: str) -> Dict[str, Any]:
    prompt = f"Task:\n{task}\n\nClarification answers:\n{answers}\n\nReport:\n{report}"
    try:
        output: EvaluatorOutput = await run_agent(agent_obj, prompt, f"{provider} Evaluator")
        data = output.model_dump()
        data["provider"] = provider
        data["status"] = "success"
        return data
    except Exception as exc:
        text = err_text(exc)
        return {
            "provider": provider,
            "status": "failed",
            "confidence": 0.0,
            "issues": [text],
            "recommended_action": "rewrite",
            "error_type": err_type(text),
        }

async def evaluate_all(report: str, task: str, answers: str) -> tuple[List[Dict[str, Any]], float, str]:
    jobs = [
        run_one_evaluator(openai_evaluator_agent, "openai", report, task, answers),
        run_one_evaluator(gemini_evaluator_agent, "gemini", report, task, answers),
    ]

    if settings.use_claude_evaluator:
        jobs.append(run_one_evaluator(claude_evaluator_agent, "claude", report, task, answers))

    evals = await asyncio.gather(*jobs)
    print(f"evals output --- {evals}")
    usable = [e for e in evals if e.get("status") == "success"]

    if not usable:
        return evals, 0.0, "rewrite"

    confidence = sum(float(e.get("confidence", 0.0)) for e in usable) / len(usable)
    actions = [e.get("recommended_action", "rewrite") for e in usable]

    if confidence >= settings.min_confidence and actions.count("finalize") >= max(1, len(usable) // 2):
        action = "finalize"
    elif "research_more" in actions:
        action = "research_more"
    else:
        action = "rewrite"

    log_agent("Evaluator Manager", "completed", f"confidence={confidence:.2f}, action={action}")
    return evals, confidence, action

async def supervisor_decide(
    task: str,
    answers: str,
    plan: PlannerOutput,
    report: str,
    evals: List[Dict[str, Any]],
    confidence: float,
    action: str,
    cycle: int,
) -> SupervisorOutput:
    prompt = (
        f"Task:\n{task}\n\n"
        f"Clarification answers:\n{answers}\n\n"
        f"Plan:\n{plan.model_dump_json(indent=2)}\n\n"
        f"Current cycle: {cycle}\n"
        f"Max cycles: {settings.max_cycles}\n"
        f"Average confidence: {confidence}\n"
        f"Evaluator suggested action: {action}\n\n"
        f"Evaluator results:\n{evals}\n\n"
        f"Current report:\n{report[:8000]}"
    )
    return await run_agent(supervisor_agent, prompt, "Supervisor Agent")

async def rewrite_report(report: str, evals: List[Dict[str, Any]], instructions: str) -> str:
    prompt = (
        f"Supervisor instructions:\n{instructions}\n\n"
        f"Evaluator results:\n{evals}\n\n"
        f"Report:\n{report}"
    )
    output: RewriteOutput = await run_agent(rewriter_agent, prompt, "Rewrite Agent")
    return output.markdown_report

async def run_autonomous_report(task: str, answers: str) -> AgentState:
    state = AgentState(original_task=task, clarification_answers=answers, status="running")
    log_agent("Workflow", "started", f"max_cycles={settings.max_cycles}")

    try:
        plan = await make_plan(task, answers)
        state.plan = plan.model_dump_json(indent=2)
        log_agent("Workflow", "state plan", f"{state.plan}")

        report = ""
        research = await run_research(task, answers, plan)

        for cycle in range(1, settings.max_cycles + 1):
            log_agent("Workflow", "cycle started", f"cycle={cycle}")

            report = await write_report(task, answers, plan, research, prior=report)
            evals, confidence, suggested_action = await evaluate_all(report, task, answers)

            supervisor = await supervisor_decide(
                task=task,
                answers=answers,
                plan=plan,
                report=report,
                evals=evals,
                confidence=confidence,
                action=suggested_action,
                cycle=cycle,
            )

            decision = supervisor.decision
            if cycle >= settings.max_cycles and decision != "finalize":
                decision = "finalize"

            state.confidence = confidence
            state.cycles.append(
                {
                    "cycle": cycle,
                    "confidence": confidence,
                    "evaluator_action": suggested_action,
                    "supervisor_decision": decision,
                    "supervisor_reason": supervisor.reason,
                    "evaluations": evals,
                }
            )

            log_agent(
                "Workflow",
                "cycle completed",
                f"cycle={cycle}, confidence={confidence:.2f}, decision={decision}",
            )

            if confidence >= settings.min_confidence and decision != "research_more":
                log_agent(
                    "Workflow",
                    "stopping because confidence threshold met",
                    f"confidence={confidence:.2f}, min_confidence={settings.min_confidence}",
            )
                break

            if decision == "finalize":
                log_agent("Workflow", "supervisor finalized", f"cycle={cycle}")
                break

            if decision == "rewrite":
                log_agent("Workflow", "rewrite selected", f"cycle={cycle}")
                report = await rewrite_report(report, evals, supervisor.instructions)
                continue

            if decision == "research_more":
                log_agent("Workflow", "research_more selected", f"cycle={cycle}")
                research = await run_research(task, answers, plan, supervisor.instructions)
                continue

        summary = "\n".join(
            [
                f"- Cycle {c['cycle']}: confidence={c['confidence']:.2f}, decision={c['supervisor_decision']}"
                for c in state.cycles
            ]
        )

        state.final_report = report + "\n\n---\n\n## Evaluation Summary\n" + summary
        state.status = "complete"

        log_agent("Workflow", "completed", f"confidence={state.confidence:.2f}")
        return state

    except Exception as exc:
        text = err_text(exc)
        state.status = "error"
        log_agent("Workflow", "FAILED", f"type={err_type(text)}, error={text}")
        raise