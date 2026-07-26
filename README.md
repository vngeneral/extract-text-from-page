# extract-text-webpage

Three small scripts that turn a webpage (or any plain `.txt` spec) into
LLM prompts for generating manual QA test scenarios. A companion script
uploads the resulting scenario titles to TestRail as test cases.

| Script | Reads | Writes |
|---|---|---|
| `fetch_webpage.py <url>` | webpage | `outputs/specification.txt` |
| `generate_questions.py [txt-file]` | `outputs/specification.txt` (or any `.txt`) | `outputs/questions_answers.txt` (prompt) |
| `generate_titles.py [txt-file]` | `outputs/specification.txt` + answered questions | `outputs/full_test_cases.txt` (prompt) |

The generated files are *prompts for your LLM* — paste them into your
LLM of choice (or pipe them into an API call) and use its responses in
the next step.

## Requirements

- Python 3.9+
- `pip install -r requirements.txt` (installs `requests`, `beautifulsoup4`,
  `trafilatura`, and — on Python 3.10+ — `truststore`, which makes HTTPS
  fetches trust certificates from your OS trust store, e.g. corporate CAs
  in the macOS Keychain)

## Workflow

**1. Fetch the page once:**
```bash
python3 fetch_webpage.py https://example.com
```
Extracts the visible text (a readability-style pass via `trafilatura`
that isolates the main content and drops navigation/boilerplate, falling
back to stripping known boilerplate tags) and saves it to
`outputs/specification.txt` with a small header recording the source:

```
URL: https://example.com
Title: Example Domain
---
<extracted text>
```

Every later step reads this file instead of re-downloading the page.
You can also skip this step entirely and hand the next scripts any plain
`.txt` file (feature spec, requirements doc) — a file without the header
is used whole.

**2. Generate the clarifying-questions prompt:**
```bash
python3 generate_questions.py                 # uses outputs/specification.txt
python3 generate_questions.py my_spec.txt     # ...or any .txt file
```
Writes the prompt `outputs/questions_answers.txt`. Run it through your
LLM; it returns 5–15 clarifying questions about the system behind the
page (APIs, database, user roles, supported platforms, recent changes).
Get them answered by the product/dev team, then **save the answered
questions back over `outputs/questions_answers.txt`**.

**3. Generate the test-scenario-titles prompt:**
```bash
python3 generate_titles.py
```
Writes the prompt `outputs/full_test_cases.txt`, embedding the answered
questions from `outputs/questions_answers.txt` automatically. If that
file is missing — or still contains the un-run questions prompt
(detected and warned about) — a paste-here placeholder is left instead
and the prompt falls back to inferring from the content alone. Run the
prompt through your LLM to get POSITIVE / NEGATIVE / EDGE CASE scenario
titles.

## Options

| Flag | Description |
|---|---|
| `fetch_webpage.py --selector` | CSS selector for the main content container (e.g. `"article"` or `"#main"`). Only text inside matching elements is extracted. Errors if nothing matches. |
| `fetch_webpage.py --insecure` | Skip TLS certificate verification. Last resort for sites whose certificate can't be verified (`CERTIFICATE_VERIFY_FAILED`) — try `pip install truststore` first, which fixes the common case of certificates that your OS trusts but Python's bundled CA list doesn't. |

Content longer than 15 000 characters is truncated in the generated
prompts (the specification itself keeps the full text); change
`MAX_CHARS` in the generator scripts if you need more.

## Uploading scenario titles to TestRail

`upload_to_testrail.py` takes the LLM's titles output — titles grouped
under `## POSITIVE` / `## NEGATIVE` / `## EDGE CASES` headings, saved as
a `.txt` file in `outputs/` (e.g. `outputs/login_page_titles.txt`) — and
creates them as test cases in TestRail: one section per file, with a
child section per category. Note it uploads the LLM's *response* that
you save into `outputs/`, not the prompt files the generators write
there (those are detected and skipped).

```bash
export TESTRAIL_URL=https://yourcompany.testrail.io
export TESTRAIL_USER=you@company.com
export TESTRAIL_API_KEY=your-api-key   # TestRail: My Settings -> API Keys

# Preview what would be uploaded (no credentials needed)
python3 upload_to_testrail.py --project-id 1 --dry-run

# Upload every scenario-title file in outputs/
python3 upload_to_testrail.py --project-id 1

# Upload one specific file
python3 upload_to_testrail.py outputs/login_page_titles.txt --project-id 1
```

| Flag | Description |
|---|---|
| `files` (positional, optional) | Scenario-title file(s) to upload. Default: every `.txt` in `outputs/` that parses as a title file. |
| `--project-id` | TestRail project ID (required). |
| `--suite-id` | TestRail suite ID — required for multi-suite projects. |
| `--dry-run` | Print what would be uploaded without calling TestRail. |

Re-running is safe: existing sections are reused and titles that already
exist in the target section are skipped. Files with no recognizable
category headings (including prompt files generated by these scripts)
are skipped with a warning.

## Prompt templates

The prompt text lives in `prompts/` and is filled in with `str.format()`:

- `prompts/test_scenario_questions_prompt.txt` — placeholders `{url}`,
  `{title}`, `{content}`
- `prompts/test_scenario_titles_prompt.txt` — placeholders `{content}`,
  `{qa}` (the answered clarifying questions)

Edit them freely; keep the placeholders.

## Known limitations

- **JavaScript-rendered pages (SPAs):** `fetch_webpage.py` does a plain
  HTTP fetch, not a browser render, so pages that inject their content
  via JS will extract little or no text. A warning is printed to stderr
  in that case.
- **Content extraction is heuristic:** the readability pass usually
  isolates the main content, but on unusual page structures it may drop
  sidebars/forms you care about (use `--selector` to target them
  explicitly) or fall back to the generic tag-stripping walk, where some
  boilerplate can slip through.
- **One specification at a time:** each fetch overwrites
  `outputs/specification.txt`, and the generators overwrite their fixed
  outputs. Work on one page at a time, or move files aside between runs.

## Further reading

[ENHANCEMENTS.md](ENHANCEMENTS.md) summarizes the design rationale and
lists prioritized ideas for making future prompting more token-efficient.
