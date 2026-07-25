#!/usr/bin/env python3
"""Extract visible text from a webpage and save it as a QA test-scenario generation prompt.

Usage:
    python3 extract_webpage_to_prompt.py <url> [-o output.txt] [--max-chars N] [--prompt-file template.txt]
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

TAGS_TO_STRIP = ["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]

OUTPUT_DIR = Path("outputs")

# Fixed output filename per known prompt template (keyed by template file stem).
PROMPT_OUTPUT_NAMES = {
    "test_scenario_questions_prompt": "questions_answers.txt",
    "test_scenario_titles_prompt": "test_scenarios.txt",
}

PROMPT_TEMPLATE = """You are a QA engineer tasked with testing the webpage below.

Webpage URL: {url}
Webpage Title: {title}

--- START OF EXTRACTED WEBPAGE CONTENT ---
{content}
--- END OF EXTRACTED WEBPAGE CONTENT ---

Based on the content above, generate a comprehensive set of manual QA test scenarios for this webpage. For each scenario, include:
1. Scenario ID and title
2. Preconditions
3. Test steps
4. Expected result
5. Priority (High/Medium/Low)

Cover the following categories:
- Functional testing of visible features, links, and content
- Positive (happy path) scenarios
- Negative / edge case scenarios (invalid input, missing content, broken links)
- UI/content validation (typos, layout, missing elements)
- Cross-browser / responsive considerations, where relevant

Output the scenarios as a numbered list.
"""


def fetch_html(url: str, timeout: int = 15) -> requests.Response:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    # requests' header-based encoding guess is often wrong; sniff from content instead.
    response.encoding = response.apparent_encoding
    return response


def extract_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")

    title = soup.title.string.strip() if soup.title and soup.title.string else "(no title found)"

    for tag in soup(TAGS_TO_STRIP):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    cleaned = "\n".join(lines)
    return title, cleaned


def build_output_path(url: str, output: str | None, prompt_file: str | None) -> Path:
    if output:
        return Path(output)
    if prompt_file:
        fixed_name = PROMPT_OUTPUT_NAMES.get(Path(prompt_file).stem)
        if fixed_name:
            return OUTPUT_DIR / fixed_name
    domain = urlparse(url).netloc.replace(":", "_") or "page"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return OUTPUT_DIR / f"{domain}_{timestamp}.txt"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract webpage text and save as a test-scenario generation prompt.")
    parser.add_argument("url", help="URL of the webpage to extract (must start with http:// or https://)")
    parser.add_argument(
        "-o",
        "--output",
        help="Output .txt file path. Default: outputs/questions_answers.txt for the questions template, "
        "outputs/test_scenarios.txt for the titles template, otherwise outputs/<domain>_<timestamp>.txt",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=15000,
        help="Truncate extracted content to this many characters to stay within LLM context limits (default: 15000, 0 = no limit)",
    )
    parser.add_argument(
        "--prompt-file",
        help="Path to a custom prompt template (must contain {url}, {title}, {content} placeholders). "
        "Defaults to the built-in full-scenario template. See prompts/test_scenario_titles_prompt.txt "
        "for a titles-only alternative.",
    )
    args = parser.parse_args()

    parsed = urlparse(args.url)
    if parsed.scheme not in ("http", "https"):
        print(f"Error: URL must start with http:// or https:// (got: {args.url!r})", file=sys.stderr)
        return 1

    if args.prompt_file:
        try:
            template = Path(args.prompt_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"Error reading prompt file {args.prompt_file}: {exc}", file=sys.stderr)
            return 1
    else:
        template = PROMPT_TEMPLATE

    try:
        response = fetch_html(args.url)
    except requests.exceptions.RequestException as exc:
        print(f"Error fetching {args.url}: {exc}", file=sys.stderr)
        return 1

    title, content = extract_text(response.text)

    if not content:
        print(f"Warning: no visible text extracted from {args.url} (page may require JavaScript to render)", file=sys.stderr)

    truncated = False
    if args.max_chars and len(content) > args.max_chars:
        content = content[: args.max_chars]
        truncated = True

    try:
        prompt = template.format(url=args.url, title=title, content=content)
    except KeyError as exc:
        print(f"Error: prompt template is missing required placeholder {exc}", file=sys.stderr)
        return 1
    if truncated:
        prompt += f"\n[Note: content truncated to {args.max_chars} characters]\n"

    output_path = build_output_path(args.url, args.output, args.prompt_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(prompt, encoding="utf-8")

    print(f"Saved prompt ({len(content)} chars of content) to {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
