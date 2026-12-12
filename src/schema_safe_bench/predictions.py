"""Capture a text-to-SQL application's answers without loading an evaluation suite."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import TypeAdapter

from schema_safe_bench.check import CheckError, Identifier, Text

_QUESTIONS = TypeAdapter(dict[Identifier, Text])
_ANSWER = TypeAdapter(Text)


def _unique(pairs):
    mapping = dict(pairs)
    if len(mapping) != len(pairs):
        raise CheckError("Duplicate task ID in questions JSON")
    return mapping


def _load_questions(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
        questions = _QUESTIONS.validate_python(data, strict=True)
    except CheckError:
        raise
    except (ValueError, RecursionError):
        raise CheckError("Expected a JSON object mapping task IDs to question strings") from None
    if not questions:
        raise CheckError("Expected at least one question")
    return questions


def save_predictions(questions: Path, output: Path, predict: Callable[[str], str]) -> None:
    """Call predict once per question and publish a fresh prediction JSON file.

    Use a question-only export, never a suite. The caller controls the callback's
    permissions and any network access. CheckError indicates invalid data or a
    callback failure. Filesystem problems raise OSError, including FileExistsError.
    """
    prompts = _load_questions(questions)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    # Stage beside the destination, then publish the complete file without
    # overwriting another writer that claimed the name during generation.
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=output.parent, delete_on_close=False
    ) as staged:
        answers = {}
        for task_id, question in prompts.items():
            try:
                answer = predict(question)
            except Exception:
                raise CheckError(f"Prediction failed for task {task_id}") from None
            try:
                _ANSWER.validate_python(answer, strict=True)
                # Match the checker for Python-only whitespace such as U+001C.
                if not answer.strip():
                    raise ValueError
            except ValueError:
                raise CheckError(f"Expected SQL or ABSTAIN for task {task_id}") from None
            # Preserve the exact response, including invalid SQL, for scoring.
            answers[task_id] = answer
        json.dump(answers, staged, indent=2, ensure_ascii=False)
        staged.write("\n")
        staged.close()
        os.link(staged.name, output)
