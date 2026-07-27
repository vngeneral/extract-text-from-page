#!/usr/bin/env python3
"""Ask the configured AI for clarifying questions about the specification, saved to outputs/questions_answers.txt.

Usage:
    python3 generate_questions.py [txt-file]

The input defaults to outputs/specification.txt (written by fetch_webpage.py),
but any plain .txt file (feature spec, requirements doc) works too.
Requires an AI API key: set AI_API_KEY (and optionally AI_PROVIDER / AI_MODEL,
see ai_client.py). The AI generates questions only - the answers are added by
the development team afterwards.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from ai_client import AIError, generate, model_label

TEMPLATE_FILE = Path("skills/question_gen_skill.md")
OUTPUT_FILE = Path("outputs/questions_answers.txt")
MAX_CHARS = 15000  # truncate content beyond this to stay within LLM context limits

QUESTIONS_START = "--- START OF QUESTIONS ---"
QUESTIONS_END = "--- END OF QUESTIONS ---"


def read_spec(path: Path) -> tuple[str, str, str]:
    """Return (url, title, content). Files without the URL/Title header are used whole."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) >= 3 and lines[0].startswith("URL: ") and lines[1].startswith("Title: ") and lines[2] == "---":
        return lines[0][len("URL: "):], lines[1][len("Title: "):], "\n".join(lines[3:]).strip()
    return str(path), path.stem, "\n".join(lines).strip()


def extract_questions(text: str) -> str:
    """Keep only the numbered questions - everything outside the output markers is dropped."""
    if QUESTIONS_START in text and QUESTIONS_END in text:
        return text.split(QUESTIONS_START, 1)[1].split(QUESTIONS_END, 1)[0].strip()
    # No markers: fall back to keeping only numbered-question lines.
    numbered = [line.strip() for line in text.splitlines() if re.match(r"\d+[.)]\s", line.strip())]
    if numbered:
        print(
            "Warning: response was missing the START/END OF QUESTIONS markers - "
            "kept only the numbered lines",
            file=sys.stderr,
        )
        return "\n".join(numbered)
    print(
        "Warning: response contains no recognizable questions - saving it as-is for review",
        file=sys.stderr,
    )
    return text.strip()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ask the configured AI for clarifying questions -> outputs/questions_answers.txt"
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="outputs/specification.txt",
        help="Text file to generate questions from (default: outputs/specification.txt)",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.is_file():
        print(
            f"Error: {input_path} not found - run `python3 fetch_webpage.py <url>` first, "
            "or pass a .txt file",
            file=sys.stderr,
        )
        return 1
    url, title, content = read_spec(input_path)
    if not content:
        print(f"Warning: {input_path} has no content", file=sys.stderr)

    template = TEMPLATE_FILE.read_text(encoding="utf-8")
    prompt = template.format(url=url, title=title, content=content[:MAX_CHARS])

    try:
        print(f"Asking {model_label()} for clarifying questions ({len(content[:MAX_CHARS])} chars of content)...")
        questions = extract_questions(generate(prompt))
    except AIError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not questions:
        print("Error: the AI returned an empty response - nothing saved", file=sys.stderr)
        return 1

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(questions + "\n", encoding="utf-8")
    print(f"Saved {len(questions.splitlines())} lines of questions to {OUTPUT_FILE}")
    print("Next: have the development team add their answers next to each question in that file, "
          "then run generate_titles.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
