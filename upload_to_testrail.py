#!/usr/bin/env python3
"""Upload test scenario titles from the outputs folder to TestRail as test cases.

Reads scenario-title files (the LLM output of the titles prompt, grouped under
## POSITIVE / ## NEGATIVE / ## EDGE CASES headings), creates one TestRail
section per file with one child section per category, and adds each title as a
test case. Titles that already exist in the target section are skipped, so
re-running is safe.

Usage:
    python3 upload_to_testrail.py --project-id 1                    # all parseable .txt files in outputs/
    python3 upload_to_testrail.py outputs/test_scenarios.txt --project-id 1
    python3 upload_to_testrail.py --project-id 1 --dry-run          # preview without uploading

Credentials come from environment variables:
    TESTRAIL_URL      e.g. https://yourcompany.testrail.io
    TESTRAIL_USER     your TestRail login email
    TESTRAIL_API_KEY  API key from My Settings > API Keys
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import requests

OUTPUT_DIR = Path("outputs")

CATEGORIES = ("POSITIVE", "NEGATIVE", "EDGE CASES")

# Matches a category heading line: optional "#" markers, the category name,
# optional trailing colon. E.g. "## POSITIVE", "NEGATIVE:", "edge cases".
HEADING_RE = re.compile(r"^#*\s*(POSITIVE|NEGATIVE|EDGE CASES)\s*:?\s*$", re.IGNORECASE)

# Strips list markers from a title line: "1. ", "12) ", "- ", "* ".
LIST_MARKER_RE = re.compile(r"^(?:\d+[.)]|[-*])\s+")


def parse_title_file(path: Path) -> dict[str, list[str]]:
    """Parse a scenario-title file into {category: [titles]}.

    Returns an empty dict if no category headings are found (i.e. the file is
    not a scenario-title file).
    """
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        match = HEADING_RE.match(line)
        if match:
            current = sections.setdefault(match.group(1).upper(), [])
            continue
        if current is None:
            continue
        title = LIST_MARKER_RE.sub("", line).strip()
        if title:
            current.append(title)
    return {cat: titles for cat, titles in sections.items() if titles}


class TestRailClient:
    def __init__(self, base_url: str, user: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self.auth = (user, api_key)

    def _request(self, method: str, endpoint: str, payload: dict | None = None) -> dict | list:
        url = f"{self.base_url}/index.php?/api/v2/{endpoint}"
        response = requests.request(
            method,
            url,
            auth=self.auth,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30,
        )
        if response.status_code != 200:
            raise RuntimeError(f"TestRail API {endpoint} failed ({response.status_code}): {response.text[:500]}")
        return response.json()

    def get_sections(self, project_id: int, suite_id: int | None) -> list[dict]:
        endpoint = f"get_sections/{project_id}"
        if suite_id:
            endpoint += f"&suite_id={suite_id}"
        result = self._request("GET", endpoint)
        # TestRail 6.7+ paginates ({"sections": [...]}); older versions return a bare list.
        return result["sections"] if isinstance(result, dict) else result

    def add_section(self, project_id: int, name: str, suite_id: int | None, parent_id: int | None) -> dict:
        payload: dict = {"name": name}
        if suite_id:
            payload["suite_id"] = suite_id
        if parent_id:
            payload["parent_id"] = parent_id
        return self._request("POST", f"add_section/{project_id}", payload)

    def get_case_titles(self, project_id: int, suite_id: int | None, section_id: int) -> set[str]:
        endpoint = f"get_cases/{project_id}&section_id={section_id}"
        if suite_id:
            endpoint += f"&suite_id={suite_id}"
        result = self._request("GET", endpoint)
        cases = result["cases"] if isinstance(result, dict) else result
        return {case["title"] for case in cases}

    def add_case(self, section_id: int, title: str) -> dict:
        return self._request("POST", f"add_case/{section_id}", {"title": title})


def find_or_create_section(
    client: TestRailClient,
    project_id: int,
    suite_id: int | None,
    name: str,
    parent_id: int | None,
    sections: list[dict],
) -> int:
    for section in sections:
        if section["name"] == name and section.get("parent_id") == parent_id:
            return section["id"]
    created = client.add_section(project_id, name, suite_id, parent_id)
    sections.append(created)
    return created["id"]


def collect_files(file_args: list[str]) -> list[Path]:
    if file_args:
        return [Path(f) for f in file_args]
    return sorted(OUTPUT_DIR.glob("*.txt"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload test scenario titles from outputs/ to TestRail.")
    parser.add_argument(
        "files",
        nargs="*",
        help="Scenario-title file(s) to upload. Default: every .txt file in outputs/ that parses as a title file.",
    )
    parser.add_argument("--project-id", type=int, required=True, help="TestRail project ID")
    parser.add_argument("--suite-id", type=int, help="TestRail suite ID (required for multi-suite projects)")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be uploaded without calling TestRail")
    args = parser.parse_args()

    files = collect_files(args.files)
    if not files:
        print(f"Error: no .txt files found in {OUTPUT_DIR}/ and no files given", file=sys.stderr)
        return 1

    parsed: list[tuple[Path, dict[str, list[str]]]] = []
    for path in files:
        if not path.is_file():
            print(f"Error: file not found: {path}", file=sys.stderr)
            return 1
        sections = parse_title_file(path)
        if sections:
            parsed.append((path, sections))
        else:
            print(f"Skipping {path}: no POSITIVE/NEGATIVE/EDGE CASES titles found", file=sys.stderr)

    if not parsed:
        print("Error: no scenario-title files to upload", file=sys.stderr)
        return 1

    if args.dry_run:
        total = 0
        for path, sections in parsed:
            print(f"\n{path} -> section '{path.stem}'")
            for category in CATEGORIES:
                for title in sections.get(category, []):
                    print(f"  [{category}] {title}")
                    total += 1
        print(f"\nDry run: {total} case(s) would be uploaded to project {args.project_id}.")
        return 0

    base_url = os.environ.get("TESTRAIL_URL")
    user = os.environ.get("TESTRAIL_USER")
    api_key = os.environ.get("TESTRAIL_API_KEY")
    if not (base_url and user and api_key):
        print("Error: set TESTRAIL_URL, TESTRAIL_USER and TESTRAIL_API_KEY environment variables", file=sys.stderr)
        return 1

    client = TestRailClient(base_url, user, api_key)
    try:
        existing_sections = client.get_sections(args.project_id, args.suite_id)
        added = skipped = 0
        for path, sections in parsed:
            file_section_id = find_or_create_section(
                client, args.project_id, args.suite_id, path.stem, None, existing_sections
            )
            for category in CATEGORIES:
                titles = sections.get(category)
                if not titles:
                    continue
                category_section_id = find_or_create_section(
                    client, args.project_id, args.suite_id, category, file_section_id, existing_sections
                )
                existing_titles = client.get_case_titles(args.project_id, args.suite_id, category_section_id)
                for title in titles:
                    if title in existing_titles:
                        skipped += 1
                        continue
                    case = client.add_case(category_section_id, title)
                    added += 1
                    print(f"Added case C{case['id']}: [{category}] {title}")
            print(f"Uploaded {path}")
    except (requests.exceptions.RequestException, RuntimeError) as exc:
        print(f"Error talking to TestRail: {exc}", file=sys.stderr)
        return 1

    print(f"Done: {added} case(s) added, {skipped} duplicate(s) skipped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
