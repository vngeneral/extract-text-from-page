# Feature summary & token-efficiency notes

## What this feature does today

The codebase is three small, self-contained scripts with fixed outputs
(one page/spec at a time; each run overwrites its output):

- **`fetch_webpage.py <url>` → `outputs/specification.txt`**
  Fetches the URL and extracts the main content with a readability pass
  (`trafilatura`, falling back to stripping boilerplate tags and walking
  the rest with BeautifulSoup, or scoped via `--selector`). The result
  is saved with a 3-line `URL:` / `Title:` / `---` header so later steps
  know the source without re-fetching. HTTPS trusts the OS certificate
  store via `truststore` when installed; `--insecure` skips verification
  as a last resort. The specification file doubles as the cache — every
  later step reads it instead of re-downloading the page.
- **`generate_questions.py [txt-file]` → `outputs/questions_answers.txt`**
  Wraps the specification (or any plain `.txt` file passed as argument —
  files without the header are used whole) in
  `prompts/test_scenario_questions_prompt.txt`: a Senior-QA-persona
  prompt that generates 5–15 clarifying questions about what can't be
  inferred from the page surface (APIs, database, migrations, user
  roles, platforms, defect history). The questions go to
  stakeholders/the dev team, and the answered questions are saved back
  over `outputs/questions_answers.txt`.
- **`generate_titles.py [txt-file]` → `outputs/full_test_cases.txt`**
  Wraps the specification plus the answered questions in
  `prompts/test_scenario_titles_prompt.txt`, which generates test
  scenario titles grouped under POSITIVE / NEGATIVE / EDGE CASES.
  Answers are treated as authoritative — they force coverage of revealed
  layers and cut ruled-out ones. The answered questions are embedded
  automatically from `outputs/questions_answers.txt`; if that file is
  missing or still contains the un-run questions prompt (detected via a
  marker only the generated prompts contain), a paste-here placeholder
  is used instead and the prompt falls back to inference from content
  alone.

The generated files are *prompts for an LLM*, not LLM output. Content
longer than `MAX_CHARS` (15000, a constant in each generator) is
hard-truncated in the prompt; the specification itself keeps the full
text.

`upload_to_testrail.py` uploads the titles the LLM returns (saved as a
`.txt` under `outputs/`) into TestRail as test cases, grouped into
sections per file and category. Prompt files are detected and skipped.

## Observations from testing

- `example.com` extracts to ~140 characters of content — trivial.
- `en.wikipedia.org/wiki/Software_testing` hit the 15000-char truncation
  limit and still carried noise like "Jump to content" and TOC entries
  that survived tag-stripping, because Wikipedia doesn't put its sidebar
  in a `<nav>` tag. On content-heavy pages, a meaningful fraction of the
  extracted (and therefore billed) tokens is navigation/boilerplate, not
  page content. The readability pass (`trafilatura`) removes most of it;
  `--selector` handles the rest when the main container is known.

## Idea log (token cost first)

Status as of 2026-07-26. The codebase was deliberately simplified to the
three scripts above; two previously implemented ideas were removed in
that pass and can be revived from git history if needed.

1. **✅→removed: Title → detail expansion (phase 3).**
   Expanding only hand-picked titles into full test cases (with the
   content sliced down to lines relevant to those titles) was
   implemented as `generate_details.py` +
   `prompts/test_scenario_details_prompt.txt`, then dropped when the
   pipeline was trimmed to fetch → questions → titles. The token-cost
   argument still holds — generating full detail for every scenario is
   the most expensive way to use an LLM — so this is the first candidate
   to bring back if full test-case generation is needed again.

2. **✅ Smarter content extraction instead of blind char truncation.**
   Implemented: `trafilatura` isolates the main content block on complex
   pages (news sites, Wikipedia, docs) before truncation matters, with
   the tag-stripping walk as fallback.

3. **✅ Optional CSS-selector scoping (`--selector "article"`).**
   Implemented in `fetch_webpage.py`: the unwanted text is never pulled
   into the specification in the first place — cheaper than post-hoc
   truncation.

4. **🔶 Restructure templates for prompt caching.**
   Providers with prefix-based prompt caching (e.g. Claude's prompt
   caching) only get a cache hit on the *unchanged leading prefix* of a
   request. Both bundled templates still interleave static instructions
   and variable content (persona → variable block → task instructions).
   Moving all static instructions to the top and the variable
   `{content}` / `{qa}` block to the very end would make the instruction
   prefix byte-identical across runs, enabling cache hits when
   batch-processing many pages with the same template. Trade-off: the
   current order (content before task) is a common prompt-quality
   pattern, so measure before and after.

5. **✅ Token-count preview before saving.**
   Implemented as a `chars/4` heuristic printed alongside the character
   count. (An optional `tiktoken`-based exact count existed briefly and
   was dropped with the shared-helpers module — the heuristic is close
   enough to judge cost.)

6. **✅→removed: Local HTML cache.**
   A TTL-based `.cache/` for raw HTML was implemented, then removed as
   redundant: in the staged design the page is fetched once into
   `outputs/specification.txt` and every later step (including template
   iteration) reads that file, so re-fetches only happen when you
   explicitly re-run `fetch_webpage.py`.

Remaining before the next enhancement pass: reorder the two templates
for prompt caching (item 4) and decide whether phase-3 expansion
(item 1) is worth reviving.
