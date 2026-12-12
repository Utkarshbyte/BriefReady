import json
import os
import time
from pathlib import Path
from typing import TypeVar
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel
from app.schemas.analysis import (
    LLMExtractionResult,
    LLMImpactResult,
    LLMQuestionGenerationResult,
    LLMScopeComparisonResult,
    LLMReplyAssessment,
)

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

PROMPTS_DIR = Path(__file__).parent / "prompts"
PROMPT_PATH = PROMPTS_DIR / "extract_requirements.txt"
QUESTIONS_PROMPT_PATH = PROMPTS_DIR / "generate_questions.txt"
COMPARE_PROMPT_PATH = PROMPTS_DIR / "compare_scope.txt"
IMPACT_PROMPT_PATH = PROMPTS_DIR / "assess_impact.txt"

TRANSIENT_MARKERS = (
    "503",
    "504",
    "429",
    "UNAVAILABLE",
    "RESOURCE_EXHAUSTED",
    "DEADLINE_EXCEEDED",
    "TIMEOUT",
    "TIMED OUT",
    "READTIMEOUT",
)
FALLBACK_MARKERS = ("404", "NOT_FOUND")

TModel = TypeVar("TModel", bound=BaseModel)


class LLMProviderError(Exception):
    pass


class GeminiProvider:
    def __init__(self) -> None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key in ("paste_your_actual_key_here", "your_gemini_api_key_here"):
            raise LLMProviderError("GEMINI_API_KEY is missing or not configured in .env")

        self.model_name = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
        fallback_raw = os.getenv(
            "GEMINI_FALLBACK_MODELS",
            "gemini-2.5-flash,gemini-3.5-flash,gemini-4-hydrogen",
        )
        self.fallback_models = [m.strip() for m in fallback_raw.split(",") if m.strip() and m.strip() != self.model_name]
        self.last_used_model = self.model_name
        timeout_ms = int(os.getenv("GEMINI_TIMEOUT_MS", "60000"))
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
        self.questions_prompt = QUESTIONS_PROMPT_PATH.read_text(encoding="utf-8")
        self.compare_prompt = COMPARE_PROMPT_PATH.read_text(encoding="utf-8")
        self.impact_prompt = IMPACT_PROMPT_PATH.read_text(encoding="utf-8")

    def _call_model(
        self, model_name: str, system_instruction: str, user_content: str, schema_cls: type[TModel]
    ):
        config_kwargs = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_schema": schema_cls,
            "temperature": 0.1,
        }
        if "flash" in model_name.lower():
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

        return self.client.models.generate_content(
            model=model_name,
            contents=user_content,
            config=types.GenerateContentConfig(**config_kwargs),
        )

    def _generate_structured(
        self, system_instruction: str, user_content: str, schema_cls: type[TModel]
    ) -> TModel:
        candidate_models = [self.model_name, *self.fallback_models]
        response = None
        last_exc: Exception | None = None

        for model_name in candidate_models:
            max_attempts = 2 if model_name == self.model_name else 1
            for attempt in range(max_attempts):
                try:
                    response = self._call_model(model_name, system_instruction, user_content, schema_cls)
                    self.last_used_model = model_name
                    break
                except Exception as exc:
                    last_exc = exc
                    err_upper = str(exc).upper()
                    is_transient = any(marker in err_upper for marker in TRANSIENT_MARKERS)
                    is_fast_fallback = any(marker in err_upper for marker in ("429", "RESOURCE_EXHAUSTED", "504", "DEADLINE_EXCEEDED", "TIMEOUT", "TIMED OUT", "READTIMEOUT"))
                    is_unavailable_model = any(marker in err_upper for marker in FALLBACK_MARKERS)
                    if is_transient and not is_fast_fallback and attempt + 1 < max_attempts:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    if is_transient or is_unavailable_model:
                        break
                    raise LLMProviderError(f"Gemini API call failed: {exc}") from exc
            if response is not None:
                break

        if response is None:
            raise LLMProviderError(f"Gemini API call failed: {last_exc}") from last_exc

        if not response.text:
            raise LLMProviderError("Gemini returned an empty response.")

        try:
            return schema_cls.model_validate_json(response.text)
        except Exception as exc:
            raise LLMProviderError(f"Failed to parse Gemini output into schema: {exc}") from exc

    def extract_requirements(self, client_text: str) -> LLMExtractionResult:
        wrapped_input = (
            "Analyze the following client request and return structured JSON.\n\n"
            f"<client_request>\n{client_text}\n</client_request>"
        )
        return self._generate_structured(self.system_prompt, wrapped_input, LLMExtractionResult)

    def generate_questions(self, unresolved_items: list[dict]) -> LLMQuestionGenerationResult:
        wrapped_input = (
            "Generate clarification questions for these unresolved requirements:\n\n"
            f"{json.dumps(unresolved_items, indent=2)}"
        )
        return self._generate_structured(
            self.questions_prompt, wrapped_input, LLMQuestionGenerationResult
        )

    def assess_reply(self, context: dict) -> LLMReplyAssessment:
        prompt = (PROMPTS_DIR / "assess_reply.txt").read_text(encoding="utf-8")
        return self._generate_structured(prompt, json.dumps(context, ensure_ascii=False), LLMReplyAssessment)

    def compare_scope_pairs(self, candidate_pairs: list[dict]) -> LLMScopeComparisonResult:
        wrapped_input = (
            "Classify each candidate requirement pair from Version 1 and Version 2:\n\n"
            f"{json.dumps(candidate_pairs, indent=2)}"
        )
        return self._generate_structured(
            self.compare_prompt, wrapped_input, LLMScopeComparisonResult
        )

    def assess_scope_impact(self, changes: list[dict]) -> LLMImpactResult:
        wrapped_input = (
            "Provide brief advisory impact notes for these Added or Modified scope changes:\n\n"
            f"{json.dumps(changes, indent=2)}"
        )
        return self._generate_structured(
            self.impact_prompt, wrapped_input, LLMImpactResult
        )
