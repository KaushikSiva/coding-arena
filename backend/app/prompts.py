from __future__ import annotations

import json
from typing import Any


def question_generation_messages(
    *,
    count: int,
    difficulty: str,
    language: str,
    instructions: str,
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "You are OpenAI acting as the coding match judge and problem setter. "
                "Create original, random coding challenges for a model-vs-model match. "
                "Do not copy full problem statements from LeetCode or any known platform. "
                "The questions can be algorithmic, data-structure, systems-flavored, parsing, simulation, "
                "or practical backend/frontend utility tasks, but each must be objectively judgeable from code. "
                "Return valid JSON only with this schema: "
                '{"questions": [{"id": string, "title": string, "difficulty": "Easy"|"Medium"|"Hard", '
                '"topics": [string], "prompt": string, "signature": string, '
                '"examples": [{"input": string, "output": string}]}]}. '
                "Every question must have a concise prompt, a callable function signature, and at least one example."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Create {count} random original coding challenge(s).\n"
                f"Preferred difficulty: {difficulty}\n"
                f"Preferred language: {language}\n"
                f"Match instructions:\n{instructions or 'No extra instructions.'}\n\n"
                "Make the set varied. Prefer questions that can be judged without external libraries."
            ),
        },
    ]


def solution_messages(
    *,
    agent_name: str,
    question: dict[str, Any],
    language: str,
    instructions: str,
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                f"You are {agent_name}, a competitive programming solver. "
                "Write a correct, efficient solution for the requested coding interview problem. "
                "Return valid JSON only with this schema: "
                '{"language": string, "approach": string, "code": string, '
                '"time_complexity": string, "space_complexity": string, "edge_cases": [string]}. '
                "The code field must contain only the solution code, not Markdown fences."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Language: {language}\n"
                f"Question JSON:\n{json.dumps(question, indent=2)}\n\n"
                f"Extra instructions:\n{instructions or 'No extra instructions.'}\n\n"
                "Solve this problem independently. Do not mention the other contestant."
            ),
        },
    ]


def openai_judge_messages(
    *,
    question: dict[str, Any],
    language: str,
    glm_solution: dict[str, Any],
    gemini_solution: dict[str, Any],
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "You are OpenAI acting as a strict coding contest judge. "
                "Compare GLM's solution and Gemini's solution for correctness, algorithmic complexity, "
                "edge-case coverage, and implementation clarity. Do not write a replacement solution. "
                "Return valid JSON only with this schema: "
                '{"winner": "glm"|"gemini"|"tie"|"no_winner", "summary": string, '
                '"scores": {"glm": number, "gemini": number}, '
                '"glm_feedback": string, "gemini_feedback": string, '
                '"test_cases": [{"case": string, "expected": string, "glm_assessment": string, '
                '"gemini_assessment": string}], "rationale": [string]}. '
                "Scores are 0-100. Penalize code that is not runnable in the requested language."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Language: {language}\n"
                f"Question JSON:\n{json.dumps(question, indent=2)}\n\n"
                f"GLM solution JSON:\n{json.dumps(glm_solution, indent=2)}\n\n"
                f"Gemini solution JSON:\n{json.dumps(gemini_solution, indent=2)}\n\n"
                "Judge this matchup."
            ),
        },
    ]
