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
  `skills/question_gen_skill.md` and sends it to the
  configured AI provider. The saved file contains only the generated
  5–15 clarifying questions (never answers — the template forbids
  guessing them, and the response is sliced to the questions block)
  about what can't be inferred from the page surface (APIs, database,
  migrations, user roles, platforms, defect history). The questions go
  to stakeholders/the dev team, who add their answers into the file.
- **`generate_titles.py [txt-file]` → `outputs/full_test_cases.txt`**
  Wraps the specification plus the answered questions from
  `outputs/questions_answers.txt` in
  `skills/scenario_gen_skill.md`, sends it to the AI, and
  saves only the generated titles grouped under POSITIVE / NEGATIVE /
  EDGE CASES (any preamble is stripped) — so the file is safe to upload
  with `upload_to_testrail.py` as-is. Answers are treated as
  authoritative — they force coverage of revealed layers and cut
  ruled-out ones. If the questions file is missing or is a stale prompt
  file from the pre-API version of the pipeline (detected via a marker),
  titles are inferred from the content alone.

AI access goes through `ai_client.py`, a small provider-agnostic client
configured via `AI_PROVIDER` (anthropic default / openai / gemini),
`AI_API_KEY`, and `AI_MODEL`. Anthropic uses the official SDK
(streaming); OpenAI and Gemini use their plain REST APIs via `requests`,
so no extra SDKs are needed. Content longer than `MAX_CHARS` (15000, a
constant in each generator) is hard-truncated before being sent; the
specification itself keeps the full text.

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
   its prompt template, then dropped when the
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

4. **✅ Restructure templates for prompt caching.**
   Done as part of the skill-file redesign: both prompts now follow a
   fixed section order (ROLE → CONTEXT → TASK → REQUIREMENTS → RULES →
   OUTPUT FORMAT → INPUT) with the variable `{content}` / `{qa}` data
   in the final INPUT section. The instruction prefix is byte-identical
   across runs, so providers with prefix-based prompt caching (e.g.
   Claude's prompt caching) can cache it when batch-processing many
   pages with the same skill.

5. **✅→superseded: Token-count preview before saving.**
   A `chars/4` estimate was printed while the scripts produced prompts
   for manual pasting. Now that the generators call the API directly,
   the pre-flight preview lost its purpose; the scripts print the
   character count of the content actually sent.

6. **✅→removed: Local HTML cache.**
   A TTL-based `.cache/` for raw HTML was implemented, then removed as
   redundant: in the staged design the page is fetched once into
   `outputs/specification.txt` and every later step (including template
   iteration) reads that file, so re-fetches only happen when you
   explicitly re-run `fetch_webpage.py`.

Remaining before the next enhancement pass: decide whether phase-3
expansion (item 1) is worth reviving.
