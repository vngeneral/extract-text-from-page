# extract-text-webpage

Fetches a webpage, extracts its visible text, and saves it wrapped in an
LLM prompt for generating manual QA test scenarios. A companion script
uploads the resulting scenario titles to TestRail as test cases.

## Requirements

- Python 3.9+
- `pip install -r requirements.txt` (installs `requests`, `beautifulsoup4`
  and `trafilatura`)

## Quick start

```bash
python3 extract_webpage_to_prompt.py https://example.com
```

This fetches the page, extracts the visible text, wraps it in the
built-in full-scenario prompt template, and saves it to
`outputs/<domain>_<timestamp>.txt`. The bundled templates map to
fixed output files instead (see the workflow below), so each stage of
the process always lands in the same place:

| Prompt template | Default output file |
|---|---|
| `prompts/test_scenario_questions_prompt.txt` | `outputs/questions_answers.txt` |
| `prompts/test_scenario_titles_prompt.txt` | `outputs/test_scenarios.txt` |
| `prompts/test_scenario_details_prompt.txt` | `outputs/full_test_cases.txt` |
| built-in / any other template | `outputs/<domain>_<timestamp>.txt` |

Extraction prefers a readability-style pass (`trafilatura`) that isolates
the main content block and drops navigation/boilerplate; if it finds
nothing (or `--selector` is given), it falls back to stripping known
boilerplate tags and taking the remaining text. Fetched HTML is cached
in `.cache/` for 15 minutes so re-runs while iterating on prompts don't
re-download the page, and the saved-prompt message includes an estimated
token count so you can see the cost before pasting into an LLM.

## CLI options

| Flag | Description |
|---|---|
| `url` (positional) | Webpage to fetch. Must start with `http://` or `https://`. |
| `-o`, `--output` | Output `.txt` path. Overrides the per-template defaults shown above. |
| `--max-chars` | Truncate extracted content to this many characters before it goes into the prompt (default `15000`, `0` = no limit). Keeps large pages from blowing past LLM context limits. |
| `--prompt-file` | Path to a custom prompt template to use instead of the built-in one. Must contain `{url}`, `{title}`, and `{content}` placeholders. |
| `--selector` | CSS selector for the main content container (e.g. `"article"` or `"#main"`). Only text inside matching elements is extracted — cheaper than extracting everything and truncating. Errors if nothing matches. |
| `--titles-file` | Stage 3: file with the chosen scenario titles (one per line; list markers and `#` headings are tolerated). Switches the default template to `prompts/test_scenario_details_prompt.txt` and slices the extracted content down to lines relevant to those titles. |
| `--cache-ttl` | Reuse locally cached page HTML (in `.cache/`) if fetched within this many seconds (default `900`, `0` = always re-fetch). |

## Examples

**Generate full test scenarios (default template):**
```bash
python3 extract_webpage_to_prompt.py https://example.com -o example_scenarios.txt
```

**Generate test cases via the three-stage clarification workflow**
(cheaper and more accurate than one-shot generation — see
[ENHANCEMENTS.md](ENHANCEMENTS.md)):

*Stage 1 — generate clarifying questions from the page content:*
```bash
python3 extract_webpage_to_prompt.py https://example.com \
    --prompt-file prompts/test_scenario_questions_prompt.txt
```
This writes `outputs/questions_answers.txt`. Run it through your LLM; it
returns 5–15 clarifying questions about the system behind the page
(APIs, database, user roles, supported platforms, recent changes). Get
them answered by the product/dev team.

*Stage 2 — generate scenario titles informed by the answers:*
```bash
python3 extract_webpage_to_prompt.py https://example.com \
    --prompt-file prompts/test_scenario_titles_prompt.txt
```
This writes `outputs/test_scenarios.txt`. Paste the answered questions
into its `--- START OF QUESTIONS AND ANSWERS ---` section, then run it
through your LLM to get POSITIVE / NEGATIVE / EDGE CASE scenario titles.
(If you skip the paste, the prompt falls back to inferring from content
alone.)

*Stage 3 — expand only the titles you actually want into full test cases:*
```bash
python3 extract_webpage_to_prompt.py https://example.com \
    --titles-file chosen_titles.txt
```
Put the titles you picked from the stage-2 output into
`chosen_titles.txt` (one per line). This writes
`outputs/full_test_cases.txt`, a prompt that expands exactly those
titles into full test cases (ID, preconditions, steps, expected result,
priority), with the page content sliced down to the lines relevant to
them so you don't pay to resend the whole page.

**Limit content size for a large page:**
```bash
python3 extract_webpage_to_prompt.py https://en.wikipedia.org/wiki/Software_testing \
    --max-chars 5000
```

Once you have the `.txt` file, paste its contents into your LLM of choice
(or pipe it into an API call) to generate the test scenarios.

## Uploading scenario titles to TestRail

`upload_to_testrail.py` takes the LLM's stage-2 output — titles grouped
under `## POSITIVE` / `## NEGATIVE` / `## EDGE CASES` headings, saved as
a `.txt` file in `outputs/` (e.g. `outputs/login_page_titles.txt`) — and
creates them as test cases in TestRail: one section per file, with a
child section per category. Note it uploads the LLM's *response* that
you save into `outputs/`, not the prompt files the extractor writes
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
category headings (including prompt files generated by the extractor)
are skipped with a warning.

## Writing your own prompt template

Any file passed to `--prompt-file` just needs three placeholders, which
get filled in with `str.format()`:

- `{url}` — the page URL
- `{title}` — the page `<title>`
- `{content}` — the extracted visible text (already truncated per `--max-chars`)

A template may also include `{titles}`, which is filled with the chosen
scenario titles when `--titles-file` is used (see
`prompts/test_scenario_details_prompt.txt`).

See `prompts/test_scenario_titles_prompt.txt` for a working example.

## Known limitations

- **JavaScript-rendered pages (SPAs):** this does a plain HTTP fetch, not a
  browser render, so pages that inject their content via JS will extract
  little or no text. A warning is printed to stderr in that case.
- **Content extraction is heuristic:** the readability pass usually
  isolates the main content, but on unusual page structures it may drop
  sidebars/forms you care about (use `--selector` to target them
  explicitly) or fall back to the generic tag-stripping walk, where some
  boilerplate can slip through.

## Further reading

[ENHANCEMENTS.md](ENHANCEMENTS.md) summarizes the current design and lists
prioritized ideas for making future prompting more token-efficient.
