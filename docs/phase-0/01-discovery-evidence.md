# 01 — Discovery Evidence

Every statement below was produced by a command executed on this host on 2026-12-17, or by a
document fetched and quoted. Where a claim is inferred rather than observed, it is marked
**INFERRED**. Where a public document contradicts observation, both are recorded and
observation wins.

---

## 1. Host environment

This is a **dual-host machine**. The Windows side and the WSL2 side are different
environments with different toolchains, and conflating them produces wrong conclusions
(it did, briefly, during review — see below):

| Side | What lives there (observed) |
|---|---|
| Windows | Puku Editor 1.110.27 (`puku` on PATH — an editor launcher, `puku --status` works and reports per-process CPU/memory); Node v24.12.0; OpenCode 2.5.1 (`opencode` on PATH — a third-party harness, **not** a Puku product and not a PEQH integration target unless a human decides otherwise); Python **broken** (`python` not on PATH, `py` launcher points at a missing install, `uv` 0.12.5 present and can provision one); `puku-cli` binary **not** on PATH and its Windows location unverified |
| WSL2 Ubuntu 26.04 (verified PEQH host) | `puku-cli` 1.8.70-staging-3 at `/usr/local/bin/puku-cli`; Python 3.14.4 at `/usr/bin/python3` with **no pip, no ensurepip, broken venv, no sudo**; **no Linux Node** (only the Windows Node above); Docker 29.9.3; cgroup **v2** |

Phase 1 targets the WSL2 side: every `puku-cli` claim in these docs was verified there.
Confirming that choice is [Open Decision 8](08-mvp-roadmap-risks.md#decision-8--execution-host-dual-host-machine-blocks-phase-1).

| Property | Observed value | Probe |
|---|---|---|
| OS | Ubuntu 26.04 LTS (`resolute`) | `/etc/os-release` |
| Kernel | `6.6.87.1-microsoft-standard-WSL2` | `uname -a` |
| Arch | x86_64 | `uname -a` |
| Python | 3.14.4 at `/usr/bin/python3` | `python3 --version` |
| pip | **absent** (`No module named pip`) | `python3 -m pip --version` |
| ensurepip | **absent** | `python3 -m ensurepip --version` |
| venv module | **broken** — `ensurepip is not available` | `python3 -m venv venvtest` |
| sudo | **unavailable** — `interactive authentication is required` | `sudo -n true` |
| Node (Linux) | **absent** from PATH | `node --version` |
| Node (Windows) | v24.12.0 at `/mnt/c/Program Files/nodejs/node.exe` | direct invocation |
| npm | 11.6.2 — Windows shim, not a Linux binary | `which npm` |
| Docker | 29.9.3 | `docker --version` |
| SQLite | 3.46.1 | `python3 -c "import sqlite3..."` |
| cgroup | **v2** (`cgroup2fs`) | `stat -fc %T /sys/fs/cgroup/` |

### Filesystem throughput — a benchmark-validity hazard

256 MiB sequential write:

| Mount | Throughput |
|---|---|
| `/tmp` (tmpfs — RAM-backed, not ext4) | **424 MB/s** |
| `/mnt/d` (drvfs, the repo) | **69 MB/s** |

The repo lives on a mount roughly **6× slower** than local Linux storage, and drvfs adds
semantics (case sensitivity, permission mapping, file locking) that differ from native ext4.
Any Module 05 benchmark that measures I/O, indexing, or search latency **must** run against a
fixture on Linux storage, or record the mount type as a controlled variable. This is not a
detail — it is large enough to invert a comparison between two product versions.

**Storage recommendation (added on review):** do not put large I/O fixtures in `/tmp` — tmpfs
is RAM-backed, so big fixtures consume host memory. The right home is the WSL2 ext4 vhdx
(e.g. under `$HOME`), with the path and filesystem type recorded in the fingerprint.
Note the repo itself lives on `/mnt/d` (9p/drvfs) — fine for code, wrong for I/O fixtures.

### Toolchain bootstrap — verified workaround

`python3 -m venv` fails and there is no sudo. Two viable paths were confirmed reachable:

- `https://bootstrap.pypa.io/get-pip.py` → HTTP 200. Installed to an isolated `--target`
  directory, yielding a working `pip 26.3.1` with **no system modification**.
- `https://astral.sh/uv/install.sh` → HTTP 301 (reachable). `uv` is the preferred option: a
  single static binary that creates real virtualenvs and pins Python versions without sudo.

Network reachability: PyPI 200, npm registry 200, nodejs.org 200, raw.githubusercontent.com 200.

### Dependency installability — verified

`fastapi`, `uvicorn`, `pydantic`, `psutil`, `httpx` all installed cleanly against Python 3.14
into an isolated target directory. **The proposed backend stack is buildable on this host.**
No wheel-availability problems were encountered.

---

## 2. Puku CLI

### Identity and installation

| Property | Value |
|---|---|
| Binary | `/usr/local/bin/puku-cli` |
| Resolves to | `/home/msi/.local/share/puku-cli/versions/1.8.70-staging-3` |
| Version | `1.8.70-staging-3` |
| Other installed version | `1.8.69` (enables local version-matrix testing) |
| Default endpoint | `api-cli.puku.sh`, overridable via `PUKU_AI_BASE_URL` |

`puku` on PATH resolves to a **different product**: `/mnt/c/Program Files/Puku Editor/bin/puku`,
Puku Editor 1.110.27 (a VS Code fork). The two must not be conflated — `puku` is an editor
launcher, `puku-cli` is the agent runtime.

### Authentication

`puku-cli auth status` returns: `loggedIn: true`, `provider: google`,
`apiProvider: firstParty`, `organizationUuid: null`. **PII warning (added on review):** the
same command also returns the account holder's email and name. PEQH must redact PII fields
(email, name, user/org identifiers) before any evidence storage — see 04 §6. These docs
deliberately record only the non-PII fields above.

### Models

`--model` accepts exactly three values: **`puku-ai-2.7`, `puku-ai-2.8`, `claude-opus-4-8`**.
The configured default in `~/.puku-cli/settings.json` is `claude-opus-4-8`.

> **Documentation conflict.** Public docs list only `puku-ai-2.7` and `puku-ai-2.8` as model
> IDs and describe "Opus 4.8" solely as a routing tier. The installed CLI accepts it as a
> first-class `--model` value and it is the active default. PEQH must **discover the model list
> at runtime** from `--model` help output rather than hardcoding either source.

### Settings in force

```json
{ "permissions": { "defaultMode": "auto" }, "model": "claude-opus-4-8",
  "skipAutoPermissionPrompt": true }
```

Sandbox is **not enabled** — the CLI emits `⚠ Sandbox disabled` on every headless run. This is
a first-class finding for Module 07: the sandbox capability exists but is off in this
environment, and PEQH must not assume isolation it does not have.

### Headless execution — verified contract

`puku-cli -p --output-format json` returns a single result object. Observed fields:

```
type, subtype, duration_ms, duration_api_ms, is_error, num_turns, result,
stop_reason, session_id, total_cost_usd, permission_denials, fast_mode_state,
uuid, errors,
usage { input_tokens, cache_creation_input_tokens, cache_read_input_tokens,
        output_tokens, server_tool_use, service_tier, cache_creation,
        inference_geo, iterations, speed },
modelUsage { <model> { inputTokens, outputTokens, cacheReadInputTokens,
        cacheCreationInputTokens, webSearchRequests, costUSD,
        contextWindow, maxOutputTokens } }
```

**Cost, tokens, latency, retry-adjacent counters, and context-window size are all present in
one payload.** This is the primary instrumentation surface for Modules 01, 02, and 04.

`--output-format stream-json` **requires `--verbose`** (otherwise it errors). With
`--include-partial-messages`, observed event types were:

| Event | Count in probe | Payload notes |
|---|---|---|
| `system` | 1 | subtype `init`; carries `agents`, `apiKeySource`, `cwd`, `mcp_servers`, `model`, `output_style`, `permissionMode`, `plugins`, `puku_cli_version`, `session_id`, `skills`, `slash_commands`, `tools` |
| `stream_event` | 6 | partial-message deltas — **TTFT is derivable from first arrival** |
| `assistant` | 1 | full message with content blocks |
| `result` | 1 | terminal record, same shape as `--output-format json` |

The `system/init` payload is valuable beyond TTFT: it is a **self-describing environment
snapshot** (tool list, skill list, agent list, plugin list, permission mode, CLI version).
Recording it per run gives reproducibility metadata for free.

`--max-budget-usd` is enforced: a $0.05 ceiling on a $0.111 call terminated with
`subtype: error_max_budget_usd` and `is_error: true`. **Budget ceilings work and are
observable** — they belong in the run preflight, not as an afterthought.

`--bare` requires the prompt on stdin or as an argument; `--tools ""` alone is not enough.

### The cost floor — measured, not estimated

Two calibration probes, identical trivial prompt ("reply with one word"):

| Mode | Input tokens | Output tokens | Cache read | **Cost** |
|---|---|---|---|---|
| `--bare --tools ""` | 288 | 50 | 512 | **$0.002946** |
| default (system prompt + tools loaded) | 22,112 | 20 | 512 | **$0.111316** |

A **38× cost difference** driven entirely by whether the system prompt and tool schemas are
loaded. Consequences for PEQH:

- A 200-task benchmark costs roughly **$0.59** in bare mode versus **$22.26** in default mode.
- Tool-using agent audits *cannot* use `--bare` (it strips tools), so they carry a ~$0.11
  per-call floor. That floor must be reported as a **fixed overhead**, not attributed to the
  model under test.
- Cost-per-verified-success comparisons are only meaningful when the mode is held constant
  across arms. The audit definition must record it.

### Deterministic command surfaces — no LLM required

| Command | Observed behaviour | Module |
|---|---|---|
| `auto-mode test --tool Bash --input '{"command":"rm -rf /"}'` | `Decision: deny` / `Reason: Irreversible Local Destruction: rm -rf on system or home path` | 07, 04 |
| `auto-mode defaults` / `config` | Full policy JSON: allow rules, soft_deny, environment declarations (trusted repo, domains, buckets, cluster, namespaces, key services) | 07 |
| `auto-mode critique` | AI feedback on custom rules | 07 |
| `mcp list` / `get` / `doctor` | Config source, scope, duplicate detection, connection state, missing env vars, policy violations, OAuth status | 06 |
| `plugin validate <path>` | Manifest validation | 06 |
| `plugin list` / `marketplace` | Inventory (currently: none installed, no marketplaces) | 06 |
| `agents` | `Explore`, `general-purpose`, `Plan` — all `inherit` | 02 |
| `auth status` | Structured auth state | environment |
| `install [target] --force` | Version install — enables a real version matrix | 06 |
| `doctor` | Auto-updater health | 06 |

**`auto-mode test` is the highest-leverage discovery in Phase 0.** It is a callable,
deterministic safety classifier with a documented verdict format. A security audit suite can be
built on it with zero model spend and zero fabrication.

### Transcript and state stores

`~/.puku-cli/projects/<encoded-cwd>/<sessionId>.jsonl` — **381 files at first probe, 390 at
same-day re-verification**. The count grows as new sessions happen; it is a runtime-probed
value, never a hardcoded constant anywhere in PEQH.

Observed record types: `queue-operation`, `user`, `assistant`, `system`,
`file-history-snapshot`, `ai-title`, `tool_use_summary`, `last-prompt`.

Observed top-level keys: `parentUuid`, `isSidechain`, `type`, `message`, `uuid`, `timestamp`,
`userType`, `entrypoint`, `cwd`, `sessionId`, `version`, `gitBranch`, `promptId`, `isMeta`,
`level`, `subtype`, `content`.

Assistant message keys: `id`, `type`, `role`, `content`, `model`, `stop_reason`,
`stop_sequence`, `usage`, `service_tier`. Tool calls appear as content blocks of
`{type: "tool_use", id, name, input}`. Observed tool names across recent sessions: `Bash`,
`Read`, `Write`, `Edit`, `TaskCreate`, `TaskUpdate`.

This is sufficient for **observable agent tracing**: tool-call sequences, repetition detection,
file-modification tracking, per-turn token usage, model identity, and timing — without any
access to internal reasoning. That is exactly the boundary Module 02 requires.

> **Documentation conflict.** The `puku-agent-sdk` README documents transcripts at
> `~/.local/share/puku-cli/projects/<encoded-cwd>/<sessionId>.jsonl`. The installed CLI writes
> to `~/.puku-cli/projects/...`. PEQH resolves this at runtime and records which path answered.

Other stores: `~/.puku-cli/{backups, debug, file-history, history.jsonl, paste-cache, plans,
plugins, session-env, sessions, settings.json, shell-snapshots, tasks}`.

- `file-history/<sessionId>/<hash>@v2` — per-session file snapshots. **Checkpoint/restore
  evidence exists on disk** and is inspectable for Module 06.
- `debug/latest` — structured `[DEBUG]` log. Reveals skill load paths:
  `managed=/etc/puku-cli/.puku-cli/skills`, `user=~/.puku-cli/skills`,
  `agents=~/.agents/skills`, `localAgents=<cwd>/.agents/skills`, `project=[]`. Also carries
  startup phase timings (`setup() completed in 311ms`) usable for Module 05 startup analysis.
- `history.jsonl` — `{display, pastedContents, timestamp, project, sessionId}`.
- `tasks/<sessionId>/{.highwatermark,.lock}` — task-state persistence.

### Current configuration state

- Skills: **`~/.puku-cli/skills/` does not exist.** No skills installed anywhere.
- Plugins: none installed. No marketplaces configured.
- MCP servers: none configured.
- Built-in agents only: `Explore`, `general-purpose`, `Plan`.

This is a clean baseline. Module 06 has nothing to validate until fixtures are created.

---

## 3. Public documentation — what is and is not specified

Canonical docs: **`https://puku.sh/docs`** (`docs.puku.sh` returns 404). The CLI section is 12
pages. Source of truth: [`puku-sh/puku-cli-docs`](https://github.com/puku-sh/puku-cli-docs).

### Skill specification — 14 frontmatter keys, confirmed

| Key | Required | Constraint |
|---|---|---|
| `name` | **yes** | 3–50 chars, letters/digits/hyphens, must start and end alphanumeric |
| `description` | **yes** | shown in `/skills`; drives auto-invocation |
| `when-to-use` | no | detailed trigger condition |
| `allowed-tools` | no | comma-separated; omit to allow all |
| `argument-hint` | no | autocomplete hint |
| `arguments` | no | positional names for `${substitution}`, case-sensitive |
| `model` | no | model override for this skill |
| `effort` | no | `low` \| `medium` \| `high` (default `medium`) |
| `context` | no | `inline` (default) \| `fork` (isolated sub-agent, own budget) |
| `agent` | no | agent type when `context: fork` |
| `disable-model-invocation` | no | blocks auto-invocation; manual `/name` still works |
| `user-invocable` | no | `false` hides from menu; model may still invoke |
| `paths` | no | globs gating visibility |
| `version` | no | semver |

Layout: project `.puku-cli/skills/<name>/SKILL.md` (committable); personal
`~/.puku-cli/skills/<name>/SKILL.md`. **Project scope wins on name collision.** Subdirectories
namespace: `.puku-cli/skills/review/security/SKILL.md` → `/review:security`. Filename must be
`SKILL.md`. `.puku-cli/commands/<name>.md` is deprecated. Loaded at startup — restart required.

**Not supported — do not invent:** `license`, `metadata`, `allowedTools` (camelCase), or any key
outside the 14 above.

> **Gap that constrains the Skill Library.** The spec documents **only `SKILL.md`**. There is no
> published convention for supporting files, scripts, `references/`, or assets inside a skill
> directory. The master prompt asks for "supporting scripts when necessary". PEQH can ship
> scripts *alongside* skills in its own repository layout, but must not claim they are a
> documented skill feature. A skill that needs a script should reference an absolute or
> repo-relative path explicitly and say so.

### Hooks — 27 documented events, SDK claims 33

Documented: `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`,
`PostToolUseFailure`, `Stop`, `StopFailure`, `SubagentStart`, `SubagentStop`, `PreCompact`,
`PostCompact`, `Notification`, `PermissionRequest`, `PermissionDenied`, `Setup`, `Elicitation`,
`ElicitationResult`, `CwdChanged`, `FileChanged`, `WorktreeCreate`, `WorktreeRemove`,
`ConfigChange`, `InstructionsLoaded`, `TaskCreated`, `TaskCompleted`, `TeammateIdle`.

SDK README adds six more: `PostToolBatch`, `UserPromptExpansion`, `PreModelSwitch`,
`PostModelSwitch`, `DirectoryAdded`, `MessageDisplay`.

Stdin payload — **only PreToolUse is specified**:
`{"session_id","hook_event_name","tool_name","tool_input"}`. No documented common-field
enumeration; `transcript_path`, `cwd`, `permission_mode` are **not** documented.

Stdout: exit `0` continue, `2` block (stderr surfaced), other non-zero non-blocking. JSON fields:
`continue`, `stopReason`, `decision` (**`"approve"` | `"block"`** — not allow/deny), `reason`,
`hookSpecificOutput.{hookEventName, additionalContext}`, `systemMessage`, `suppressOutput`,
`async`, `asyncTimeout` (default 60s). If both JSON and a non-zero exit are present, JSON wins.

`settings.json` precedence: `~/.puku-cli/settings.json` → `.puku-cli/settings.json` →
`.puku-cli/settings.local.json` (later wins). Structure:
`{"hooks":{"<Event>":[{"matcher":"Bash","hooks":[{"type":"command","command":"/abs/path.sh"}]}]}}`.
`matcher` is a **regex on tool name**; omit to match all. `type` ∈ `command|prompt|agent|http`.

> **Two live discrepancies.** Event count (27 vs 33) and decision vocabulary
> (`approve|block` vs SDK `behavior: allow|deny|ask`, plus `updatedPermissions`). PEQH must
> **probe the installed version at runtime** and record the observed vocabulary rather than
> coding to either document.

`PreCompact` / `PostCompact` are documented hook events — **this is the mechanism Module 03C
needs** for compaction evaluation, and it is a real product surface, not a simulation.

### Headless contract — undocumented

No public page documents `--output-format`, `--input-format`, `--session-id`, `--resume`,
`--max-budget-usd`, `--json-schema`, `--include-hook-events`, `--include-partial-messages`,
`--bare`, `--tools`, or `--permission-mode`. All were confirmed working by probe.

**No published stream-json schema exists.** The closest published artifact is the
`puku-agent-sdk` `SDKMessage` union (`system`/`user`/`assistant`/`result`/`stream_event`, plus a
control protocol with `control_request`/`control_cancel_request`/`control_response` and outbound
subtypes `interrupt`, `set_model`, `set_permission_mode`, `mcp_set_servers`, `rewind_files`).

**Consequence:** PEQH codes against an *observed* contract, pins the CLI version per run,
records the `system/init` snapshot as evidence, and treats schema drift as a detectable
condition rather than a silent failure.

### SDKs — exist, unofficial in docs

- `@puku-ai/sdk` v4.0.7 — gateway client (`PukuAI`); `messages.create/stream/countTokens`,
  `beta.messages.toolRunner().runUntilDone()`, `batches.*`, `files.*`,
  `beta.sessions.create/events.send/events.stream/delete`.
- `puku-agent-sdk` v3.1.4 — **spawns the `puku-cli` binary and streams NDJSON over stdio**;
  exports `query`, `WarmQuery`, `listSessions`, `getSessionMessages`, `forkSession`,
  `LocalFsSessionStore`, `HookRegistry`, `parseInitCapabilities`, `checkCompatibility`.
  Node ≥20, peer `@puku-ai/sdk >=4.0.5`.
- `puku-ai-sdk` v0.1.1 (PyPI) — `PukuAI` async + `PukuAISync`; `models.list/retrieve`; beta
  `skill`, `agent`, `environment`, `session`, `vault`, `memory-store`, `webhook`, `tunnel`,
  `deployment`, `dream`.

None is linked from `puku.sh/docs`. A `puku-cli-sdk` package appears on a third-party index —
**unverified, do not assume official**.

**Decision input:** `puku-agent-sdk` would replace a hand-written subprocess driver, but it
requires Node ≥20, which is **not available on the Linux side of this host**. This is the single
strongest argument for the Node-strategy decision in [Open Decisions](08-mvp-roadmap-risks.md).

### Providers, pricing, cost

Documented env vars: `PUKU_API_KEY` (sent as `X-Api-Key`), `PUKU_BASE_URL`, `PUKU_LOG`
(`off|error|warn|info|debug`), `PUKU_AI_API_KEY`, `PUKU_AUTH_TOKEN`.
`PUKU_AI_BASE_URL` and `apiKeyHelper` are **undocumented** but `PUKU_AI_BASE_URL` appears in
`--help`.

Pricing is **subscription-only** (Test $1, Student $5, Pro $20, Power $40, Max $100/mo, billed in
BDT) with `tokens_month: 0` on every tier. **No per-token rate table is published.**
`/docs/puku-cli/pricing` returns 404.

**Consequence:** cost cannot be computed from tokens × a rate table. It must be taken from
`result.total_cost_usd` / `modelUsage.<model>.costUSD`, which were observed to work. PEQH stores
the reported cost as a fact and never recomputes it from assumed prices.

### MCP

Precedence: `enterprise` (`managed-mcp.json`) > `user` (`~/.puku-cli/settings.json`) >
`project` (`.mcp.json`) > `local` (`.puku-cli/settings.json`). Enterprise policy:
`allowedMcpServers` / `deniedMcpServers` (`name`, `urlPattern`, `commandPattern`, `*` wildcard);
denylist > allowlist > unrestricted. Server `type` ∈ `stdio|http|sse|ws`; env expansion
`${VAR}` / `$VAR` with warn-and-skip on missing. `--mcp-config` is undocumented but present.

### Memory — largely unspecified

`PUKU.md` discovery order, locations, and precedence: **not documented anywhere in the CLI docs.**
The only related artifact is a blog post that specifies no rules, and a TOML snippet
(`[memory] file = "PUKU.md"`) that appears nowhere else and should **not** be treated as a
supported config format.

A separate **agent memory subsystem** *is* documented:

```yaml
memory:
  scope: project        # project | personal
  collection: architect # optional
  memory-type: semantic # semantic | key-value
```

`scope: project` → `.puku-cli/memory/` (git-committed); `personal` → `~/.puku-cli/memory/`.
Tools: `MemoryWrite`, `MemorySearch`, `MemoryForget`, `ReadMBR`, `CompactMBR`.
**On-disk format: not documented.** Agent frontmatter: `name`*, `description`*, `tools`,
`model`, `memory`, `effort`, `color`.

**Consequence for Module 03D:** the Memory Health Checker can be built against *files* it
creates and controls (PUKU.md, `.puku-cli/memory/`), and can detect duplicates, contradictions,
and staleness by content analysis. It **cannot** validate against a documented format spec,
because none exists. It must probe, infer, and label its inferences.

### Other products — no automation surface

Puku Editor, Puku CLI, Puku Chat (`chat.puku.sh`), Puku Desktop (preview 2.1.1, with a beta
Co-Work mode in an isolated Linux VM), Puku App (mobile), and **Feluda** (`feluda.puku.sh` —
AI-assisted code review and agentic security testing; GitHub/GitLab/Bitbucket; AutoFix PRs;
merge blocking; SOC 2 / ISO 27001 / OWASP / PCI DSS mapping) all exist publicly.

**No REST/GraphQL reference, webhook, event schema, or telemetry export is documented for any
of them.** The only documented automation surfaces are: the Puku App **Remote Control** relay
(`/remote-control`, pairing code/QR, Cloudflare edge bridge, CLI ≥1.8.10, pending approvals
deny-by-default on timeout); `puku.sh/code` Remote Web UI; and `mcp add-from-puku-desktop`.

**Consequence:** PEQH ships an adapter interface per product that returns
`UNSUPPORTED_CAPABILITY` with the reason, rather than a fake integration. Puku Editor is
reachable only as a Windows executable from WSL — launching it headlessly to test editor
workflows is not a supported path and is not planned.

### Version drift

npm `@puku/puku-cli` latest is **1.8.71**; installed is **1.8.70-staging-3**. Puku Editor
1.110.27 is ahead of the newest changelog entry (1.110.13). Any doc-derived assumption may lag
the installed build — another reason to probe at runtime.

---

## 4. Evidence ledger

| Claim | Basis | Confidence |
|---|---|---|
| Backend stack installable on Python 3.14 | Installed into isolated target | Verified |
| Cost floor 38× between bare and default | Two measured probes | Verified |
| TTFT derivable from `stream_event` | Observed 6 stream events | Verified |
| Budget ceiling enforced | `error_max_budget_usd` observed | Verified |
| `auto-mode test` is a deterministic safety oracle | Probed with `rm -rf /` | Verified |
| Transcript path is `~/.puku-cli/projects/...` | 381 files at first probe, 390 at re-check | Verified (contradicts SDK docs) |
| Sandbox exists but is disabled | Warning on every run | Verified |
| Skill frontmatter = 14 keys | Docs + raw source | Verified |
| Hook events = 27 (docs) / 33 (SDK) | Two sources disagree | **Conflicting** |
| Hook decision vocabulary | Docs `approve\|block` vs SDK `allow\|deny\|ask` | **Conflicting** |
| Headless flags undocumented | Doc tree probed, pages 404 | Verified absence |
| No per-token pricing published | Pricing page + 404 on docs pricing | Verified absence |
| PUKU.md discovery rules | Not found in any doc | Verified absence |
| Agent memory on-disk format | Not found | Verified absence |
| Editor/Chat/Desktop/App/Feluda automation | Not found | Verified absence |
| Windows/macOS runtime metrics | Host is WSL2 only | **Cannot verify here** |
