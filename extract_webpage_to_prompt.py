#!/usr/bin/env python3
"""Extract visible text from a webpage and save it as a QA test-scenario generation prompt.

Usage:
    python3 extract_webpage_to_prompt.py <url> [-o output.txt] [--max-chars N] [--prompt-file template.txt]
                                         [--selector CSS] [--titles-file titles.txt] [--cache-ttl SECONDS]
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

try:
    import trafilatura
except ImportError:  # older envs without the new dependency fall back to the bs4 walk
    trafilatura = None

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

TAGS_TO_STRIP = ["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]

OUTPUT_DIR = Path("outputs")
CACHE_DIR = Path(".cache")

# Fixed output filename per known prompt template (keyed by template file stem).
PROMPT_OUTPUT_NAMES = {
    "test_scenario_questions_prompt": "questions_answers.txt",
    "test_scenario_titles_prompt": "test_scenarios.txt",
    "test_scenario_details_prompt": "full_test_cases.txt",
}

# Static instructions first, variable content last, so providers with
# prefix-based prompt caching get cache hits across runs (see ENHANCEMENTS.md).
PROMPT_TEMPLATE = """You are a QA engineer tasked with testing a webpage. Based on the extracted webpage content at the end of this prompt, generate a comprehensive set of manual QA test scenarios for the webpage. For each scenario, include:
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

Webpage URL: {url}
Webpage Title: {title}

--- START OF EXTRACTED WEBPAGE CONTENT ---
{content}
--- END OF EXTRACTED WEBPAGE CONTENT ---
"""

# Words too generic to identify relevant content lines when slicing by title keywords.
SLICE_STOPWORDS = {
    "verify", "check", "test", "confirm", "ensure", "validate", "page", "user",
    "with", "when", "that", "then", "this", "from", "into", "does", "should",
    "correct", "correctly", "error", "invalid", "valid", "without", "after",
    "before", "displays", "display", "shown", "shows", "using", "works",
}


def fetch_html(url: str, timeout: int = 15) -> requests.Response:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    # requests' header-based encoding guess is often wrong; sniff from content instead.
    response.encoding = response.apparent_encoding
    return response


def fetch_html_cached(url: str, cache_ttl: int) -> tuple[str, bool]:
    """Return (html, from_cache). Caches raw HTML keyed by URL for cache_ttl seconds (0 = no cache)."""
    cache_path = CACHE_DIR / f"{hashlib.sha256(url.encode()).hexdigest()}.html"
    if cache_ttl and cache_path.is_file() and time.time() - cache_path.stat().st_mtime < cache_ttl:
        return cache_path.read_text(encoding="utf-8"), True
    html = fetch_html(url).text
    if cache_ttl:
        CACHE_DIR.mkdir(exist_ok=True)
        cache_path.write_text(html, encoding="utf-8")
    return html, False


def clean_soup_text(soup_or_tag) -> str:
    text = soup_or_tag.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_text(html: str, selector: str | None = None) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")

    title = soup.title.string.strip() if soup.title and soup.title.string else "(no title found)"

    for tag in soup(TAGS_TO_STRIP):
        tag.decompose()

    if selector:
        matches = soup.select(selector)
        if not matches:
            raise ValueError(f"CSS selector {selector!r} matched no elements on the page")
        return title, "\n".join(clean_soup_text(match) for match in matches)

    # Prefer a readability-style extraction of the main content block; fall back
    # to the naive whole-page text walk if it finds nothing.
    if trafilatura is not None:
        extracted = trafilatura.extract(html)
        if extracted and extracted.strip():
            return title, extracted.strip()

    return title, clean_soup_text(soup)


def slice_content(content: str, titles: list[str]) -> str:
    """Keep only content lines relevant to the chosen scenario titles (phase 3).

    Relevance = the line shares a non-generic keyword (>3 chars) with a title.
    Falls back to the full content if the slice comes out too small to be useful.
    """
    keywords = {
        word
        for title in titles
        for word in re.findall(r"[a-z0-9]{4,}", title.lower())
        if word not in SLICE_STOPWORDS
    }
    if not keywords:
        return content
    kept = [line for line in content.splitlines() if keywords & set(re.findall(r"[a-z0-9]{4,}", line.lower()))]
    sliced = "\n".join(kept)
    if len(sliced) < min(500, len(content) // 10):
        return content
    return sliced


def estimate_tokens(text: str) -> int:
    try:
        import tiktoken
    except ImportError:
        return len(text) // 4  # rough heuristic: ~4 chars per token
    return len(tiktoken.get_encoding("cl100k_base").encode(text))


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
    parser.add_argument(
        "--selector",
        help="CSS selector for the main content container (e.g. \"article\" or \"#main\"). "
        "Only text inside matching elements is extracted.",
    )
    parser.add_argument(
        "--titles-file",
        help="Phase 3: file with the chosen scenario titles (one per line) to expand into full test cases. "
        "Defaults the template to prompts/test_scenario_details_prompt.txt and slices the extracted "
        "content down to lines relevant to those titles.",
    )
    parser.add_argument(
        "--cache-ttl",
        type=int,
        default=900,
        help="Reuse a locally cached copy of the page HTML if fetched within this many seconds "
        "(default: 900, 0 = always re-fetch)",
    )
    args = parser.parse_args()

    parsed = urlparse(args.url)
    if parsed.scheme not in ("http", "https"):
        print(f"Error: URL must start with http:// or https:// (got: {args.url!r})", file=sys.stderr)
        return 1

    titles: list[str] = []
    if args.titles_file:
        try:
            raw_lines = Path(args.titles_file).read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            print(f"Error reading titles file {args.titles_file}: {exc}", file=sys.stderr)
            return 1
        for line in raw_lines:
            line = re.sub(r"^(?:\d+[.)]|[-*])\s+", "", line.strip())
            if line and not line.startswith("#"):
                titles.append(line)
        if not titles:
            print(f"Error: no titles found in {args.titles_file}", file=sys.stderr)
            return 1
        if not args.prompt_file:
            args.prompt_file = "prompts/test_scenario_details_prompt.txt"

    if args.prompt_file:
        try:
            template = Path(args.prompt_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"Error reading prompt file {args.prompt_file}: {exc}", file=sys.stderr)
            return 1
    else:
        template = PROMPT_TEMPLATE

    try:
        html, from_cache = fetch_html_cached(args.url, args.cache_ttl)
    except requests.exceptions.RequestException as exc:
        print(f"Error fetching {args.url}: {exc}", file=sys.stderr)
        return 1

    try:
        title, content = extract_text(html, args.selector)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not content:
        print(f"Warning: no visible text extracted from {args.url} (page may require JavaScript to render)", file=sys.stderr)

    if titles:
        content = slice_content(content, titles)

    truncated = False
    if args.max_chars and len(content) > args.max_chars:
        content = content[: args.max_chars]
        truncated = True

    try:
        prompt = template.format(url=args.url, title=title, content=content, titles="\n".join(titles))
    except KeyError as exc:
        print(f"Error: prompt template is missing required placeholder {exc}", file=sys.stderr)
        return 1
    if truncated:
        prompt += f"\n[Note: content truncated to {args.max_chars} characters]\n"

    output_path = build_output_path(args.url, args.output, args.prompt_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(prompt, encoding="utf-8")

    cache_note = ", HTML from cache" if from_cache else ""
    print(f"Saved prompt ({len(content)} chars of content, ~{estimate_tokens(prompt)} tokens total{cache_note}) to {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
