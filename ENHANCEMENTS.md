# Feature summary & token-efficiency notes

## What this feature does today

`extract_webpage_to_prompt.py` fetches a URL (with a local HTML cache),
extracts the main content with a readability pass (`trafilatura`, falling
back to stripping boilerplate tags and walking the rest with
BeautifulSoup, or scoped via `--selector`), and drops it into a prompt
template written to a `.txt` file. Four templates exist; the bundled ones
form a **three-phase clarification workflow**:

- **Phase 1 — Questions**
  (`prompts/test_scenario_questions_prompt.txt` → `outputs/questions_answers.txt`):
  a Senior-QA-persona prompt that generates 5–15 clarifying questions
  about what can't be inferred from the page surface (APIs, database,
  migrations, user roles, platforms, defect history). The questions go
  to stakeholders/the dev team for answers.
- **Phase 2 — Scenario titles**
  (`prompts/test_scenario_titles_prompt.txt` → `outputs/test_scenarios.txt`):
  takes the page content plus the answered Phase-1 questions (pasted
  into its `QUESTIONS AND ANSWERS` section) and generates test scenario
  titles grouped under POSITIVE / NEGATIVE / EDGE CASES. Answers are
  treated as authoritative — they force coverage of revealed layers and
  cut ruled-out ones; with no answers pasted, it falls back to
  inference from content alone.
- **Phase 3 — Title → detail expansion**
  (`--titles-file` + `prompts/test_scenario_details_prompt.txt` →
  `outputs/full_test_cases.txt`): takes the hand-picked titles from
  phase 2 and expands only those into full test cases, slicing the
  extracted content down to lines relevant to the titles.
- **Full scenarios** (built into the script → `outputs/<domain>_<timestamp>.txt`):
  one-shot template asking for scenario ID, preconditions, steps,
  expected result, and priority per test case.

`upload_to_testrail.py` uploads the phase-2 titles (the LLM output saved
under `outputs/`) into TestRail as test cases, grouped into sections per
file and category.

Each bundled template maps to a fixed output filename (keyed by template
file stem in `PROMPT_OUTPUT_NAMES`), so each phase always lands in the
same place under `outputs/`; `-o` overrides. Content is hard-truncated
to `--max-chars` (default 15000) if it exceeds that length.

## Observations from testing

- `example.com` extracts to ~140 characters of content — trivial.
- `en.wikipedia.org/wiki/Software_testing` hit the 15000-char truncation
  limit and still carried noise like "Jump to content" and TOC entries
  that survived tag-stripping, because Wikipedia doesn't put its sidebar
  in a `<nav>` tag. On content-heavy pages, a meaningful fraction of the
  extracted (and therefore billed) tokens is navigation/boilerplate, not
  page content.
- The full-scenario template asks the model to produce five fields per
  scenario. If you only need to know *what* to test before deciding
  *which* scenarios to actually write up, you pay for output you discard.

## Prioritized ideas for the next round (token cost first)

Status as of 2026-07-26: items 1, 2, 3, 5 and 6 are implemented; item 4
is implemented for the built-in and phase-3 templates only (the two
bundled phase-1/2 templates still interleave static and variable
content); item 7 is an accidental duplicate of item 6.

1. **✅ Third phase: title → detail expansion.**
   The biggest lever isn't the extraction step, it's the generation step:
   asking an LLM for full scenario detail on every possible test case is
   the most expensive way to use it. The questions → titles two-phase
   flow above already defers detail; the missing third phase is
   expanding only the hand-picked titles into full test cases. Next
   step: add a small script/flag that takes a list of chosen titles and
   re-slices the original extracted content down to just what's relevant
   to them, instead of resending the whole page through the built-in
   full-scenario template.

2. **✅ Smarter content extraction instead of blind char truncation.**
   `--max-chars` cuts at a fixed character offset, which can chop mid
   sentence and doesn't distinguish content from noise. Swapping the
   naive `soup.get_text()` walk for a readability-style extractor (e.g.
   `readability-lxml` or `trafilatura`) would isolate the main content
   block on complex pages (news sites, Wikipedia, docs) and likely cut
   token count substantially before truncation even matters.

3. **✅ Optional CSS-selector scoping (`--selector "article"` or similar).**
   For sites with a known main-content container, letting the caller
   target it directly avoids paying to extract (and then discard) sidebar
   and related-links sections at all. Cheaper than post-hoc truncation
   because the unwanted text is never pulled into the prompt in the first
   place.

4. **🔶 Restructure templates for prompt caching (built-in and phase-3 templates done).**
   The current full-scenario template interleaves static instructions and
   variable content (instructions → variable block → more instructions).
   Providers that support prefix-based prompt caching (e.g. Claude's
   prompt caching) only get a cache hit on the *unchanged leading prefix*
   of a request. Moving all static instructions to the very top and the
   variable `{url}/{title}/{content}` block to the very end would make the
   instruction block byte-identical across every run of this tool,
   enabling cache hits on repeated invocations (e.g. batch-processing many
   URLs with the same template) instead of paying full price on the
   instruction tokens every time.

5. **✅ Token-count preview before saving.**
   Print an estimated token count (e.g. `len(text) / 4` heuristic, or use
   `tiktoken` if available) alongside the existing character count in the
   script's output message, so it's obvious before pasting into an LLM
   whether a run is going to be expensive.

6. **✅ Local HTML cache.**
   Re-running the script against the same URL while iterating on prompt
   wording currently re-fetches the page every time. Caching the raw HTML
   keyed by URL (with a short TTL) would make template iteration faster
   and avoid redundant network calls — not a token savings directly, but
   removes friction that encourages wasteful re-runs.

7. **Review a prompting.**
   Re-running the script against the same URL while iterating on prompt
   wording currently re-fetches the page every time. Caching the raw HTML
   keyed by URL (with a short TTL) would make template iteration faster
   and avoid redundant network calls — not a token savings directly, but
   removes friction that encourages wasteful re-runs.

Remaining before the next enhancement pass: reorder the two bundled
phase-1/2 templates for prompt caching (item 4) and decide what item 7
was meant to be.
