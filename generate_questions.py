#!/usr/bin/env python3
"""Build the prompt that asks an LLM for clarifying questions, saved to outputs/questions_answers.txt.

Usage:
    python3 generate_questions.py [txt-file]

The input defaults to outputs/specification.txt (written by fetch_webpage.py),
but any plain .txt file (feature spec, requirements doc) works too.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

TEMPLATE_FILE = Path("prompts/test_scenario_questions_prompt.txt")
OUTPUT_FILE = Path("outputs/questions_answers.txt")
MAX_CHARS = 15000  # truncate content beyond this to stay within LLM context limits


def read_spec(path: Path) -> tuple[str, str, str]:
    """Return (url, title, content). Files without the URL/Title header are used whole."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) >= 3 and lines[0].startswith("URL: ") and lines[1].startswith("Title: ") and lines[2] == "---":
        return lines[0][len("URL: "):], lines[1][len("Title: "):], "\n".join(lines[3:]).strip()
    return str(path), path.stem, "\n".join(lines).strip()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the prompt that asks an LLM for clarifying questions -> outputs/questions_answers.txt"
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

    truncated = len(content) > MAX_CHARS
    content = content[:MAX_CHARS]

    template = TEMPLATE_FILE.read_text(encoding="utf-8")
    prompt = template.format(url=url, title=title, content=content)
    if truncated:
        prompt += f"\n[Note: content truncated to {MAX_CHARS} characters]\n"

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(prompt, encoding="utf-8")
    print(f"Saved prompt ({len(content)} chars of content, ~{len(prompt) // 4} tokens total) to {OUTPUT_FILE}")
    print("Next: run it through your LLM, get the questions answered, and save the answered "
          f"questions back over {OUTPUT_FILE}, then run generate_titles.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
