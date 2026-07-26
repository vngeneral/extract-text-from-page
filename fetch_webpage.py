#!/usr/bin/env python3
"""Fetch a webpage and save its visible text to outputs/specification.txt.

Usage:
    python3 fetch_webpage.py <url> [--selector CSS] [--insecure]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

try:
    import trafilatura
except ImportError:  # older envs without the new dependency fall back to the bs4 walk
    trafilatura = None

try:
    # Trust the OS certificate store (macOS Keychain, Windows cert store) in
    # addition to certifi's bundle, so sites signed by a corporate/system CA
    # don't fail with CERTIFICATE_VERIFY_FAILED.
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

TAGS_TO_STRIP = ["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]

OUTPUT_FILE = Path("outputs/specification.txt")


def fetch_html(url: str, verify: bool, timeout: int = 15) -> str:
    if not verify:
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, verify=verify)
    response.raise_for_status()
    # requests' header-based encoding guess is often wrong; sniff from content instead.
    response.encoding = response.apparent_encoding
    return response.text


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch a webpage and save its visible text to outputs/specification.txt.")
    parser.add_argument("url", help="Webpage URL to extract (must start with http:// or https://)")
    parser.add_argument(
        "--selector",
        help="CSS selector for the main content container (e.g. \"article\" or \"#main\"). "
        "Only text inside matching elements is extracted.",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Skip TLS certificate verification when fetching the page "
        "(last resort for sites whose certificate can't be verified)",
    )
    args = parser.parse_args()

    if urlparse(args.url).scheme not in ("http", "https"):
        print(f"Error: URL must start with http:// or https:// (got: {args.url!r})", file=sys.stderr)
        return 1

    try:
        html = fetch_html(args.url, verify=not args.insecure)
    except requests.exceptions.SSLError as exc:
        print(f"Error fetching {args.url}: {exc}", file=sys.stderr)
        print(
            "Hint: the site's certificate could not be verified. If it is trusted by your OS, "
            "run `pip install truststore` so the system trust store is used; "
            "otherwise re-run with --insecure to skip verification.",
            file=sys.stderr,
        )
        return 1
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

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(f"URL: {args.url}\nTitle: {title}\n---\n{content}\n", encoding="utf-8")
    print(f"Saved specification ({len(content)} chars, title: {title!r}) to {OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
