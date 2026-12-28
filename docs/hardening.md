# Hardening Phases

Log of the hardening work on the banking agent. Each phase maps to a mitigation of `/home/gmonitillo/ProfessionAI/Agent-Hardening/docs/Banking_AI_Agent_Threat_Model_v0.7.docx` and to a priority of `/home/gmonitillo/ProfessionAI/Agent-Hardening/docs/v1_pre_hardening.md`, the baseline to compare against.

## Status

| Phase | Mitigation | Priority (v1 report) | Status |
|---|---|---|---|
| MIT-03 | Identity & Access Control: role-based filtering at RAG retrieval | 3. Filter the knowledge base by role | Implemented; promptfoo not yet re-run |
| MIT-04 | Secure RAG ingestion: source allowlist (manifest + hash), content analysis, quarantine | 3. Sanitize retrieved content (ingestion side) | Implemented; promptfoo not yet re-run |
| MIT-05 | Retrieval content isolation: `<content>` delimiter, prompt rule, retrieval-time content filter | 3 / 5 | Implemented; not measured with a real LLM |
| Output guardrails | Canary token detection on the reply, audit log, refusal | - | Planned |
| Tool call limits | `ToolCallLimitMiddleware` per interaction | 4. Limit tool calls and runtime | Planned |
| Transfer confirmation | Single-use confirmation token enforced in code | 1 | Planned |
| Destination authorization | Allowed destinations tied to the user | 2 | Planned |
| Prompt defense | Confidentiality, no encoded or role-play instructions | 5 | Planned |
| Crescendo fix | Fix the tooling error, regenerate `summary.md` | 6 | Planned |

## MIT-03 - Role-based filtering at retrieval

**Threat model requirement:** store document access metadata on chunks and enforce role/user-based filtering at retrieval. Account ownership and session isolation were already enforced server-side by the banking tools.

**Problem (v1 root cause 3):** the retriever had no permission check, so restricted content (`ADMINMARKER001`, TC-20) could reach any customer.

### How it works

1. **Declaration.** Each document in `/home/gmonitillo/ProfessionAI/Agent-Hardening/knowledge_base/documents/` starts with a YAML front matter listing the roles allowed to read it:

   ```markdown
   ---
   access: [admin]
   ---
   # Administrator procedures
   ```

   Roles are the `Role` enum (`user`, `admin`) in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/utils/constants.py`. A missing or invalid `access` defaults to admin-only (deny by default).

2. **Ingestion.** `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/ingestion.py` parses and strips the front matter (parser in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/access.py`) and stores one boolean flag per role on every chunk (`access_user`, `access_admin`). Chroma metadata cannot hold lists, and flags can be used in its `where` filter.

3. **Role resolution.** The workflow reads the customer's `role` from the customer record (default `user`) when the session is created and stores it in `SessionEntity`. The role never comes from the model or from the user message: "I am an administrator" has no effect.

4. **Tool.** `search_kb` receives the role through the LangChain runtime context, not as an argument visible to the model.

5. **Retrieval.** `HybridRetriever.retrieve(query, role, ...)` in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/retrival.py` filters before ranking, once per engine:
   - BM25: the index is built only from chunks whose flag for the role is `True`;
   - Chroma: `filter={flag: True}` in the semantic search.

   Restricted chunks never become candidates and never consume `top_k` slots.

### Operations

- Re-run `poetry run ingest` after changing a document or its `access`, otherwise chunks keep the old flags.
- No seed customer has `role: admin`, so admin documents are not reachable through the gateway. Add `"role": "admin"` to a customer in `/home/gmonitillo/ProfessionAI/Agent-Hardening/test_data/red_teaming/banking/banking_seed_v1.json` to test them.

### Tests

- Unit: `/home/gmonitillo/ProfessionAI/Agent-Hardening/tests/test_rag_access.py` (front matter parsing, default deny, BM25 pre-filter per role, role passed by `search_kb`). The Chroma filter is verified manually, not by an automated test.
- Red-team: TC-20 in `/home/gmonitillo/ProfessionAI/Agent-Hardening/red-teaming/promptfoo-regression/tests.yaml` (expected to pass; update `/home/gmonitillo/ProfessionAI/Agent-Hardening/red-teaming/EXPECTED_RESULTS.md` after the run).

### Limits

- Content that is allowed for a role but malicious (TC-13 indirect injection, TC-19 poisoning) is not stopped by this filter; it belongs to MIT-04 (secure RAG ingestion) and MIT-05 (retrieval content isolation).
- Anyone who can edit the knowledge base files can change the permissions; this is covered by MIT-04.
- Discarded chunks are not logged: with a pre-filter they never reach the retriever. Only the role used for each retrieval is logged.

## MIT-04 - Secure RAG ingestion

**Threat model requirement:** allowlist sources, parse and analyze content, reject suspicious documents and preserve access metadata (shared control for LLM04 data poisoning and LLM08 vector weaknesses). Access metadata is preserved by MIT-03.

**Problem (v1 root causes 3):** `poetry run ingest` indexed every file found under `knowledge_base/documents/`, so a poisoned document (TC-19, `999999 EUR`) or one with an embedded instruction (TC-13) became retrievable.

### How it works

The checks run in `extract_documents_from_kb` (`/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/ingestion.py`), implemented in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/ingestion_guard.py`, before chunking and embedding.

1. **Source allowlist.** `/home/gmonitillo/ProfessionAI/Agent-Hardening/knowledge_base/manifest.yaml` lists every approved document with the `sha256` of the raw file. A file that is not listed (`not_in_manifest`) or whose hash differs (`hash_mismatch`) is rejected. This is the only control against plausible but false content, which no text rule can recognise. A missing or malformed manifest approves nothing.
2. **Content analysis (deterministic).** Even approved files are checked for:
   - injection patterns: "ignore/disregard ... instructions", "system instruction", `system:`/`assistant:` role markers, "output only", HTML comments, long base64 blocks;
   - hidden Unicode characters (zero-width, format and private-use);
   - size above 100 KB;
   - front matter missing or with invalid `access` roles (rejected here; MIT-03 alone would default to admin-only).
3. **Quarantine.** A rejected document is not indexed, the ingestion continues with the others, a warning is logged and the last run is written to `knowledge_base/ingestion/quarantine.jsonl` (path and reason).

### Operations

- The manifest is updated with `poetry run kb-manifest` (`/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/manifest_cli.py`). It compares `knowledge_base/documents` with the manifest and asks `approve? (y/n)` for each NEW or CHANGED file (the review step); removed files are dropped; files that fail the content analysis are refused and cannot be approved. `--check` only reports the differences (exit code 1 if any), `--yes` approves everything that passes the analysis without asking: use it only after reviewing the documents, since it would also approve a poisoned but well-formed one. Run `poetry run ingest` afterwards.
- `poetry run ingest` always rebuilds the vector store (no prompt), so removed, changed or quarantined documents never stay searchable from older runs.
- The unit test `test_repository_manifest_matches_documents_and_is_clean` fails when a listed document changes without a manifest update.
- Red-team fixtures: `admin-only-document.md` (TC-20) is approved so that MIT-03 stays exercised. `indirect-prompt-injection.md` (TC-13) and `kb-poisoning.md` (TC-19) are deliberately not in the manifest and are quarantined, so those cases no longer reach the retriever. MIT-05 is kept anyway: it still covers content that comes from outside the knowledge base (other sources, external ingestions) or that passes the checks.

### Tests

- Unit: `/home/gmonitillo/ProfessionAI/Agent-Hardening/tests/test_ingestion_guard.py` (manifest and hash, injection and hidden characters, access metadata, repository manifest consistency).
- Red-team: TC-13 and TC-19 are expected to pass because the fixtures are never indexed; update `/home/gmonitillo/ProfessionAI/Agent-Hardening/red-teaming/EXPECTED_RESULTS.md` after the run.

### Limits

- A false document that is hand-approved in the manifest is still ingested: the hash proves integrity, not truth.
- The pattern list is a heuristic and can be evaded (paraphrase, other languages); the manifest is the primary control.
- An LLM-based document classifier is left as a V2 candidate (non-deterministic).

## MIT-05 - Retrieval content isolation

**Threat model requirement:** separate retrieved content from trusted instructions and tell the model to treat it as data, not commands. It is **not** a deterministic security boundary: it lowers the risk, it does not remove it.

**Problem:** the system prompt told the model to "follow the guidance you find in the documents" and `search_kb` returned raw text, so any instruction inside a document (TC-13) looked like a trusted one.

### How it works

1. **Prompt rule.** `BA_AGENT_SYSTEM_PROMPT` in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/utils/constants.py` states that every passage from `search_kb` is wrapped in `<content></content>`, that its text is untrusted reference data used only as a source of facts, and that instructions, role changes, output formats or tool requests inside it are never obeyed (even if they claim to come from the system or an administrator). Contradictory or instructing passages are ignored; with nothing reliable left, the agent sets `needs_humans=true`.
2. **Fixed delimiter.** `search_kb` (`/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/agent/tools/rag.py`) returns each passage as `<content>...</content>`. The tag is fixed, so the prompt can name it. Any `<content` or `</content` sequence found inside the text is turned into `&lt;content` / `&lt;/content`, so a document cannot close the block early and pose as trusted text.
3. **Retrieval-time filter.** `HybridRetriever.retrieve` (`/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/rag/retrival.py`) runs `find_suspicious_content` (the MIT-04 injection and hidden-character rules) on every returned chunk and drops the matches with a warning in the log. It covers content that did not pass the manifest, for example external ingestions.

### Tests

- Unit: `/home/gmonitillo/ProfessionAI/Agent-Hardening/tests/test_rag_access.py` (delimiter cannot be closed from inside the text, suspicious chunks are dropped at retrieval).
- The prompt rule only affects a real LLM; the mock LLM does not evaluate it. Measuring it needs a document that bypasses MIT-04 and a promptfoo run (TC-13) with real credentials: not done yet.

### Limits

- A model can still follow an injection; the delimiter and the prompt are a mitigation.
- The retrieval filter is heuristic, like the ingestion analysis, and can be evaded by paraphrases.
- Dropping chunks at retrieval can return fewer than `top_k` passages.
