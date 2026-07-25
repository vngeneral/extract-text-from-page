# extract-text-webpage

Fetches a webpage, extracts its visible text, and saves it wrapped in an
LLM prompt for generating manual QA test scenarios.

## Requirements

- Python 3.9+
- `pip install -r requirements.txt` (installs `requests` and `beautifulsoup4`)

## Quick start

```bash
python3 extract_webpage_to_prompt.py https://example.com
```

This fetches the page, extracts the visible text, wraps it in the
built-in full-scenario prompt template, and saves it to
`outputs/<domain>_<timestamp>.txt`. The two bundled templates map to
fixed output files instead (see the workflow below), so each stage of
the process always lands in the same place:

| Prompt template | Default output file |
|---|---|
| `prompts/test_scenario_questions_prompt.txt` | `outputs/questions_answers.txt` |
| `prompts/test_scenario_titles_prompt.txt` | `outputs/test_scenarios.txt` |
| built-in / any other template | `outputs/<domain>_<timestamp>.txt` |

## CLI options

| Flag | Description |
|---|---|
| `url` (positional) | Webpage to fetch. Must start with `http://` or `https://`. |
| `-o`, `--output` | Output `.txt` path. Overrides the per-template defaults shown above. |
| `--max-chars` | Truncate extracted content to this many characters before it goes into the prompt (default `15000`, `0` = no limit). Keeps large pages from blowing past LLM context limits. |
| `--prompt-file` | Path to a custom prompt template to use instead of the built-in one. Must contain `{url}`, `{title}`, and `{content}` placeholders. |

## Examples

**Generate full test scenarios (default template):**
```bash
python3 extract_webpage_to_prompt.py https://example.com -o example_scenarios.txt
```

**Generate test scenario titles via the two-stage clarification workflow**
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

**Limit content size for a large page:**
```bash
python3 extract_webpage_to_prompt.py https://en.wikipedia.org/wiki/Software_testing \
    --max-chars 5000
```

Once you have the `.txt` file, paste its contents into your LLM of choice
(or pipe it into an API call) to generate the test scenarios.

## Writing your own prompt template

Any file passed to `--prompt-file` just needs three placeholders, which
get filled in with `str.format()`:

- `{url}` — the page URL
- `{title}` — the page `<title>`
- `{content}` — the extracted visible text (already truncated per `--max-chars`)

See `prompts/test_scenario_titles_prompt.txt` for a working example.

## Known limitations

- **JavaScript-rendered pages (SPAs):** this does a plain HTTP fetch, not a
  browser render, so pages that inject their content via JS will extract
  little or no text. A warning is printed to stderr in that case.
- **Content extraction is generic:** it strips `script`/`style`/`nav`/
  `header`/`footer`/`aside`/etc. and takes what's left, so some boilerplate
  (e.g. "Jump to content" links) can slip through on complex pages.

## Further reading

[ENHANCEMENTS.md](ENHANCEMENTS.md) summarizes the current design and lists
prioritized ideas for making future prompting more token-efficient.
