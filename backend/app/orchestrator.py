from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from .config import ProviderConfig, get_settings
from .llm import LLMClient, LLMError
from .prompts import openai_judge_messages, question_generation_messages, solution_messages
from .schemas import RunRequest


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _event(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"type": event_type, "at": _now(), **payload}


def _provider_status(provider: ProviderConfig, *, role_name: str | None = None) -> dict[str, Any]:
    live = provider.configured
    return {
        "name": role_name or provider.name,
        "model": provider.model,
        "api_kind": provider.api_kind,
        "timeout_seconds": provider.timeout_seconds,
        "live": live,
        "mode": "live" if live else "missing",
    }


def _api_event(
    event_type: str,
    provider: dict[str, Any],
    *,
    operation: str,
    label: str,
    index: int | None = None,
    question_id: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "agent": provider["name"].lower(),
        "operation": operation,
        "mode": provider["mode"],
        "model": provider["model"],
        "api_kind": provider["api_kind"],
        "timeout_seconds": provider["timeout_seconds"],
        "label": label,
    }
    if index is not None:
        payload["index"] = index
    if question_id:
        payload["question_id"] = question_id
    return _event(event_type, payload)


def _error_detail(exc: Exception) -> str:
    return str(exc).replace("\n", " ")[:800]


def _extract_json(raw: str) -> dict[str, Any] | None:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None


def _normalize_solution(raw: str, *, agent: str, language: str) -> dict[str, Any]:
    parsed = _extract_json(raw)
    if not parsed:
        return {
            "agent": agent,
            "language": language,
            "approach": "The model returned free-form text instead of JSON.",
            "code": raw.strip(),
            "time_complexity": "unknown",
            "space_complexity": "unknown",
            "edge_cases": ["Could not parse structured edge cases."],
        }

    edge_cases = parsed.get("edge_cases") if isinstance(parsed.get("edge_cases"), list) else []
    return {
        "agent": agent,
        "language": str(parsed.get("language") or language),
        "approach": str(parsed.get("approach") or "No approach provided."),
        "code": str(parsed.get("code") or ""),
        "time_complexity": str(parsed.get("time_complexity") or "unknown"),
        "space_complexity": str(parsed.get("space_complexity") or "unknown"),
        "edge_cases": [str(item) for item in edge_cases],
    }


def _normalize_judgment(raw: str) -> dict[str, Any]:
    parsed = _extract_json(raw)
    if not parsed:
        raise LLMError("OpenAI judgment returned invalid JSON.")

    scores = parsed.get("scores") if isinstance(parsed.get("scores"), dict) else {}
    test_cases = parsed.get("test_cases") if isinstance(parsed.get("test_cases"), list) else []
    rationale = parsed.get("rationale") if isinstance(parsed.get("rationale"), list) else []
    return {
        "winner": str(parsed.get("winner") or "no_winner"),
        "summary": str(parsed.get("summary") or "Judgment completed."),
        "scores": {
            "glm": _score(scores.get("glm", 0)),
            "gemini": _score(scores.get("gemini", 0)),
        },
        "glm_feedback": str(parsed.get("glm_feedback") or ""),
        "gemini_feedback": str(parsed.get("gemini_feedback") or ""),
        "test_cases": [_normalize_test_case(item) for item in test_cases if isinstance(item, dict)],
        "rationale": [str(item) for item in rationale],
    }


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "generated-question"


def _normalize_questions(raw: str, *, count: int) -> list[dict[str, Any]]:
    parsed = _extract_json(raw)
    if not parsed:
        raise LLMError("OpenAI question generation returned invalid JSON.")

    raw_questions = parsed.get("questions") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_questions, list):
        raise LLMError("OpenAI question generation did not return a questions list.")

    questions: list[dict[str, Any]] = []
    for index, item in enumerate(raw_questions, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or f"Generated Challenge {index}")
        topics = item.get("topics") if isinstance(item.get("topics"), list) else ["generated"]
        examples = item.get("examples") if isinstance(item.get("examples"), list) else []
        normalized_examples = []
        for example in examples:
            if isinstance(example, dict):
                normalized_examples.append(
                    {
                        "input": str(example.get("input") or ""),
                        "output": str(example.get("output") or ""),
                    }
                )
        if not normalized_examples:
            normalized_examples = [{"input": "see prompt", "output": "see prompt"}]

        questions.append(
            {
                "id": str(item.get("id") or _slug(title)),
                "title": title,
                "difficulty": str(item.get("difficulty") or "Medium"),
                "topics": [str(topic) for topic in topics],
                "prompt": str(item.get("prompt") or "Solve the generated coding challenge."),
                "signature": str(item.get("signature") or "def solve(*args):"),
                "examples": normalized_examples,
                "source": "openai_generated",
            }
        )
        if len(questions) >= count:
            break

    if len(questions) < count:
        raise LLMError("OpenAI question generation returned fewer parseable questions than requested.")
    return questions


def _score(value: Any) -> int:
    if not isinstance(value, int | float):
        return 0
    return max(0, min(100, round(value)))


def _normalize_test_case(item: dict[str, Any]) -> dict[str, str]:
    return {
        "case": str(item.get("case") or ""),
        "expected": str(item.get("expected") or ""),
        "glm_assessment": str(item.get("glm_assessment") or ""),
        "gemini_assessment": str(item.get("gemini_assessment") or ""),
    }


def _build_match_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    glm_wins = 0
    gemini_wins = 0
    ties = 0
    no_winner = 0
    glm_score_total = 0
    gemini_score_total = 0

    for result in results:
        judgment = result["judgment"]
        winner = judgment.get("winner")
        if winner == "glm":
            glm_wins += 1
        elif winner == "gemini":
            gemini_wins += 1
        elif winner == "tie":
            ties += 1
        else:
            no_winner += 1

        scores = judgment.get("scores", {})
        glm_score_total += _score(scores.get("glm", 0))
        gemini_score_total += _score(scores.get("gemini", 0))

    if glm_wins > gemini_wins:
        match_winner = "glm"
    elif gemini_wins > glm_wins:
        match_winner = "gemini"
    elif glm_score_total > gemini_score_total:
        match_winner = "glm"
    elif gemini_score_total > glm_score_total:
        match_winner = "gemini"
    elif ties:
        match_winner = "tie"
    else:
        match_winner = "no_winner"

    round_count = len(results)
    glm_average = round(glm_score_total / round_count) if round_count else 0
    gemini_average = round(gemini_score_total / round_count) if round_count else 0
    return {
        "winner": match_winner,
        "round_count": round_count,
        "scoreline": {
            "glm": glm_wins,
            "gemini": gemini_wins,
            "tie": ties,
            "no_winner": no_winner,
        },
        "average_scores": {"glm": glm_average, "gemini": gemini_average},
        "summary": (
            f"Match complete: GLM won {glm_wins} round(s), Gemini won {gemini_wins} round(s), "
            f"with {ties} tie(s). Overall winner: {match_winner.replace('_', ' ').upper()}."
        ),
    }


def _missing_provider_message(statuses: dict[str, dict[str, Any]]) -> str:
    missing = [status["name"] for status in statuses.values() if not status["live"]]
    return f"Missing required provider configuration: {', '.join(missing)}."


async def run_review_loop(request: RunRequest) -> AsyncIterator[dict[str, Any]]:
    settings = get_settings()
    openai_status = _provider_status(settings.codex)
    glm_status = _provider_status(settings.glm)
    gemini_status = _provider_status(settings.gemini)
    statuses = {"openai": openai_status, "glm": glm_status, "gemini": gemini_status}

    if any(not status["live"] for status in statuses.values()):
        raise LLMError(_missing_provider_message(statuses))

    openai = LLMClient(settings.codex)
    glm = LLMClient(settings.glm)
    gemini = LLMClient(settings.gemini)

    yield _event(
        "agent_started",
        {"agent": "openai", "label": "OpenAI judge is generating random match questions"},
    )
    yield _api_event(
        "api_call_started",
        openai_status,
        operation="question_generation",
        label=f"Live API call started: OpenAI generating {request.question_count} questions",
    )
    try:
        question_raw = await openai.complete(
            question_generation_messages(
                count=request.question_count,
                difficulty=request.difficulty,
                language=request.language,
                instructions=request.instructions,
            ),
            max_output_tokens=6000,
            temperature=0.9,
        )
        questions = _normalize_questions(question_raw, count=request.question_count)
        yield _api_event(
            "api_call_finished",
            openai_status,
            operation="question_generation",
            label="Live API call finished: OpenAI generated match questions",
        )
    except LLMError as exc:
        yield _api_event(
            "api_call_failed",
            openai_status,
            operation="question_generation",
            label=f"Live API call failed: OpenAI question generation. {_error_detail(exc)}",
        )
        raise

    yield _event(
        "run_started",
        {
            "question_count": len(questions),
            "question_source": "openai_generated",
            "providers": statuses,
        },
    )
    yield _event("questions_selected", {"questions": questions})

    results: list[dict[str, Any]] = []

    for index, question in enumerate(questions, start=1):
        yield _event(
            "agent_started",
            {"agent": "glm", "question_id": question["id"], "index": index, "label": f"GLM is solving {question['title']}"},
        )
        yield _api_event(
            "api_call_started",
            glm_status,
            operation="solution",
            index=index,
            question_id=question["id"],
            label=f"Live API call started: GLM solving round {index}",
        )
        try:
            glm_raw = await glm.complete(
                solution_messages(
                    agent_name="GLM",
                    question=question,
                    language=request.language,
                    instructions=request.instructions,
                ),
                max_output_tokens=5000,
                temperature=0.2,
            )
            yield _api_event(
                "api_call_finished",
                glm_status,
                operation="solution",
                index=index,
                question_id=question["id"],
                label=f"Live API call finished: GLM submitted round {index}",
            )
            glm_solution = _normalize_solution(glm_raw, agent="glm", language=request.language)
        except LLMError as exc:
            yield _api_event(
                "api_call_failed",
                glm_status,
                operation="solution",
                index=index,
                question_id=question["id"],
                label=f"Live API call failed: GLM round {index}. {_error_detail(exc)}",
            )
            raise
        yield _event("glm_solution", {"question": question, "index": index, "solution": glm_solution})

        yield _event(
            "agent_started",
            {"agent": "gemini", "question_id": question["id"], "index": index, "label": f"Gemini is solving {question['title']}"},
        )
        yield _api_event(
            "api_call_started",
            gemini_status,
            operation="solution",
            index=index,
            question_id=question["id"],
            label=f"Live API call started: Gemini solving round {index}",
        )
        try:
            gemini_raw = await gemini.complete(
                solution_messages(
                    agent_name="Gemini",
                    question=question,
                    language=request.language,
                    instructions=request.instructions,
                ),
                max_output_tokens=5000,
                temperature=0.2,
            )
            yield _api_event(
                "api_call_finished",
                gemini_status,
                operation="solution",
                index=index,
                question_id=question["id"],
                label=f"Live API call finished: Gemini submitted round {index}",
            )
            gemini_solution = _normalize_solution(gemini_raw, agent="gemini", language=request.language)
        except LLMError as exc:
            yield _api_event(
                "api_call_failed",
                gemini_status,
                operation="solution",
                index=index,
                question_id=question["id"],
                label=f"Live API call failed: Gemini round {index}. {_error_detail(exc)}",
            )
            raise
        yield _event("gemini_solution", {"question": question, "index": index, "solution": gemini_solution})

        yield _event(
            "agent_started",
            {"agent": "openai", "question_id": question["id"], "index": index, "label": f"OpenAI is judging {question['title']}"},
        )
        yield _api_event(
            "api_call_started",
            openai_status,
            operation="judgment",
            index=index,
            question_id=question["id"],
            label=f"Live API call started: OpenAI judging round {index}",
        )
        try:
            judgment_raw = await openai.complete(
                openai_judge_messages(
                    question=question,
                    language=request.language,
                    glm_solution=glm_solution,
                    gemini_solution=gemini_solution,
                ),
                max_output_tokens=5000,
                temperature=0.1,
            )
            yield _api_event(
                "api_call_finished",
                openai_status,
                operation="judgment",
                index=index,
                question_id=question["id"],
                label=f"Live API call finished: OpenAI judged round {index}",
            )
            judgment = _normalize_judgment(judgment_raw)
        except LLMError as exc:
            yield _api_event(
                "api_call_failed",
                openai_status,
                operation="judgment",
                index=index,
                question_id=question["id"],
                label=f"Live API call failed: OpenAI judging round {index}. {_error_detail(exc)}",
            )
            raise

        result = {
            "index": index,
            "question": question,
            "glm_solution": glm_solution,
            "gemini_solution": gemini_solution,
            "judgment": judgment,
        }
        results.append(result)
        yield _event("openai_judgment", result)

    match_summary = _build_match_summary(results)
    yield _event("match_summary", {"match_summary": match_summary})

    yield _event(
        "run_finished",
        {
            "question_count": len(questions),
            "results": results,
            "match_summary": match_summary,
            "summary": match_summary["summary"],
        },
    )
