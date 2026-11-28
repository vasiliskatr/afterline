# User Essence — Claude Code prototype

This replaces the earlier spinner-message demo with a working preference-memory
and next-reply interface. The extracted folder keeps the name `claude-wait-demo`
for continuity; the plugin is now called `user-essence` (version 0.3.0).

After Claude finishes a turn, the add-on learns from eligible independent writing,
retrieves relevant working preferences, and offers short next replies (three by default).
Press a reply's digit (**1**, **2**, **3**…) at an empty prompt, or click it, to insert it. **Review the full
text, optionally edit it, then press Enter yourself.** Nothing is auto-submitted.
You can simply type your own response instead; this dismisses the suggestions.

## Start with your existing Claude conversation

Requires **Claude Code 2.1.330 or newer** with mods enabled, and **Python 3.9+**
on macOS or Linux. No Python packages, npm install, separate API key, database
server or proxy are required to use it. Node is only needed for development tests.

1. Exit your current Claude Code session. Claude keeps its saved conversation.
2. Extract the new ZIP to a fresh folder, for example `~/Downloads/claude-wait-demo`.
   Do not load both the old spinner demo and this replacement.
3. In Terminal, check prerequisites:

   ```sh
   claude --version
   python3 --version
   claude update
   claude plugin validate "$HOME/Downloads/claude-wait-demo"
   ```

4. Change into the **project directory used by your existing session**, then run:

   ```sh
   claude --plugin-dir "$HOME/Downloads/claude-wait-demo" --resume
   ```

   Select the saved conversation in the resume picker. Replace the plugin path
   above if you extracted elsewhere. `--continue` instead of `--resume` opens the
   most recent conversation for that project. The plugin path is independent of
   the project path; keep the add-on outside your repository.

5. At Claude's prompt:

   ```text
   /essence history
   ```

   This lists numbered **candidates**, not verified independent writing. Read a
   full message with `/essence history 3`. Confirm only messages you personally
   wrote independently, excluding selected suggestions, edited suggestions,
   copied model output, tool output and generated summaries. For example:

   ```text
   /essence import independently-typed 1,3,5
   ```

   The numbers above are examples: use your own reviewed numbers. The explicit
   `independently-typed` phrase is your attestation, because a historical transcript
   does not reliably preserve composition provenance. No historical message is
   imported automatically. Known assisted messages cannot be re-imported as typed.

6. Import queues extraction in the background. Check progress, then try suggestions:

   ```text
   /essence status
   /essence suggest
   ```

   Continue the conversation normally. New independent replies are captured at
   submission; extraction and suggestions run after the agent finishes a main turn.

If your organization's settings block mods or a capability, the add-on reports the
failure; the standard Claude conversation continues. The plugin validator may show
catalog/marketplace warnings about the absent icon, author and license. This is a
private local prototype, not a marketplace submission; these do not fail validation.

## Exactly what can teach the profile

| Response source | Updates user_essence? |
| --- | --- |
| Observed keyboard typing from an empty draft, submitted by you | Yes |
| Your typing while options were offered, without choosing one | Yes; exposure is recorded |
| A selected suggestion, unchanged | No |
| A selected suggestion, partially edited or completely rewritten in the same draft | No |
| Another plugin's filled prompt, SDK input, scheduled event, remote bridge or notification | No |
| Paste, recalled draft, or keyboard burst without individual-key provenance | No automatic learning |
| A reviewed historical message that you explicitly attest was independently typed | Yes |
| Assistant messages, tool results, model-generated summaries | Never preference evidence |

Claude's edit API cannot distinguish a pasted block from some folded bursts of
keyboard input. The prototype excludes both automatically. If one of your own
independent replies was skipped for this ambiguity, use the history review/import
flow to attest it. An explicitly known assisted response remains blocked even if
you try importing it. Provenance is a conservative software rule, not a detector
of authorship outside the terminal: it cannot detect someone manually retyping an
LLM's words.

Built-in/other plugins' ghost prompt suggestions are suppressed while this mod is
loaded, since their acceptance has no separate source stamp. The reply buttons
replace that function. This suppression also remains during `/essence pause`;
restart without `--plugin-dir` to restore the original interface entirely.

To discard an assisted draft, clear it and run `/essence fresh`, then type a new
independent response. Editing or deleting the suggested text by itself does not
erase its assisted provenance.

## Where your data goes

Your profile and evidence **never leave this machine as files**. Their contents do
reach Claude as model input, the same way your conversation does. The complete list:

| Data | Where it goes |
| --- | --- |
| `evidence.jsonl`, `user_essence.json` | Only `~/.claude/user-essence/` (or `USER_ESSENCE_DIR`), owner-only permissions. Never uploaded, synced or copied by the add-on. |
| One reply plus the preceding answer's excerpt | Sent to Claude (`haiku` by default) to extract preferences, through your existing Claude Code connection. |
| Recent conversation plus up to `retrieval_limit` preferences | Sent to Claude to propose replies. |
| Up to `guide_limit` preferences | Attached to your next prompt as context, unless `/essence guide off`. |
| Your preferences (statements only, no reply text) | Sent to Claude when grouping them (`/essence consolidate`). |

Nothing else: the add-on has no network code of its own, and talks to no other service.

**Check it yourself** from the plugin folder:

```sh
# No network modules or calls in the add-on; the only process it runs is the local store.
grep -nE 'fetch\(|XMLHttpRequest|WebSocket|https?://|import (socket|http|urllib|requests|ssl)' \
  hooks/register.js hooks/core.js scripts/store.py
grep -n 'process.run' hooks/register.js
# The files, their owner-only permissions and sizes:
ls -l ~/.claude/user-essence/
```

The first command prints nothing; the second prints one line, which runs `scripts/store.py`.
`plugin.json` declares the same in its metadata, `"network": { "hosts": [] }`. Claude Code
shows that declaration but doesn't enforce it, which is why the checks above matter.
`/essence status` lists the same files with their permissions. The tests enforce it as well:
`tests/core.test.js` fails if the mod gains a network call or runs another process, and
`tests/test_store.py` fails if the store imports a network module.

The store refuses to live inside a cloud-synced folder (iCloud Drive, `~/Library/CloudStorage`,
Dropbox, OneDrive, Google Drive, Box), because a sync client would upload it. To opt in
anyway, set `USER_ESSENCE_ALLOW_SYNCED=1`. A machine-wide backup (such as Time Machine) is
outside the add-on's control, as it is for Claude Code's own transcripts in `~/.claude/projects`.

## Local storage and profile semantics

Only two persistent data files are used, in `~/.claude/user-essence/`:

- **`user_essence.json`**: readable, versioned-schema profile with conditional
  preferences, scope, evidence references, supporting/contradicting counts and status.
- **`evidence.jsonl`**: append-only records of submitted replies and their provenance,
  reviewed imports, interpretations, suggestions, selections and settings changes.

The JSONL log is authoritative; the JSON profile is rebuilt from it atomically.
Multiple sessions coordinate through a lock on the evidence file. A crash after a
log write but before the JSON replacement is repaired on the next load. An invalid
or partially written log raises a visible error rather than silently discarding data.
Files are created with owner-only permissions (0600), the folder with 0700.

An illustrative preference record, not data preloaded about you:

```json
{
  "id": "p_example",
  "trigger": "after implementing a feature, before sign-off",
  "preference": "Run locally and report the previously agreed performance metrics",
  "scope": "project",
  "project": "/path/to/project",
  "tags": ["validation", "performance"],
  "status": "active",
  "support_count": 2,
  "support": ["independent-response-1", "independent-response-2"],
  "contradictions": [],
  "explicit_evidence": []
}
```

- A one-off inferred preference starts as **candidate**.
- Two separate supporting replies, or one explicitly stated enduring preference,
  make it **active**. This threshold is a prototype heuristic, not a calibrated probability.
- Contradicting evidence makes it **mixed**; it is withheld from guidance/suggestions.
  The newest evidence settles it: two supporting replies in a row make it active again;
  two contradicting replies in a row **retire** it.
- Active preferences stay available through quiet periods. Contradicting evidence can
  take them out of use, and you can remove a preference with `/essence forget ID`.
- A preference grouped under a more general one is **merged**: see below.
- Preferences default to the current project root. A global preference requires
  an explicit statement of applicability across projects.
- Retrieval considers active preferences for this project plus global preferences,
  ranks by contextual word/tag overlap, and sends at most eight to the prediction
  model. The model decides which apply to the exact answer.
- By default, up to five relevant active preferences also accompany your next prompt
  as context for Claude. Your current instructions take priority and inferred
  preferences grant no authorization for extra actions. Use `/essence guide off`
  to disable this while continuing to get personalized reply suggestions.

## Keeping it general: consolidation

Extraction works one reply at a time, so it tends to produce narrow, near-duplicate
preferences ("before retiring a legacy path…", "before removing a code path…"). Every
`consolidate_every` (5) new preferences, or on `/essence consolidate`, a separate pass shows
Claude the live preferences of one scope (this project, or global) and asks which express
one underlying preference. Each group becomes a new preference stated more generally:

- Its children are kept, marked **merged**, and listed under it in `/essence status`.
  Their evidence counts for the group, and new evidence for a child counts for the group.
- A group is active only with 3 or more supporting replies, or replies from 2 or more
  sessions, so two one-off remarks from one sitting can't become an active rule.
- Mixed and retired preferences are never grouped; groups never cross projects.
- `/essence forget g_...` undoes a group: its children return as they were.
- Grouping is a log record, so the profile still rebuilds from the log alone.

The trade-off: a group is more useful but can over-generalise. The prompt rejects truisms
and behaviour not present in the children; check new groups in `/essence status`.

## Keeping the evidence log small

The log is the source of truth, so it can't simply be truncated. Once a day at session
start, or on `/essence compact`, it is rewritten to what the profile still needs:

- Replies not yet learned from are kept whole.
- Every other reply keeps only its metadata and a hash of its text. The hash still stops
  a known assisted message from being imported later as independent.
- After `retention_days` (90), replies no preference cites are dropped, as are suggestion
  and selection records.
- Settings collapse into one record; forgets and groups are kept.

The preferences are identical before and after; the tests check it. The rewrite happens
in place under the same lock, from a staged complete copy, so a crash part-way is
finished on the next load rather than losing data.

## Settings

| Setting | Default | Range | Effect |
| --- | --- | --- | --- |
| `suggestion_count` | 3 | 1–9 | Replies proposed after each answer; each gets the digit hotkey of its position |
| `guide_limit` | 5 | 0–10 | Preferences attached to your prompt for Claude; 0 turns guidance off |
| `retrieval_limit` | 8 | 1–20 | Preferences given to the model that proposes replies |
| `consolidate_every` | 5 | 0–100 | New preferences that trigger a grouping pass; 0 = only `/essence consolidate` |
| `retention_days` | 90 | 7–3650 | Days before uncited replies and suggestion records are dropped |

Change one with `/essence set suggestion_count 4`. Settings apply to every project.

Read both files directly in your editor. Use `/essence forget ID` to remove a learned
preference from use; the audit evidence remains. Direct edits to the JSON profile
will be overwritten on the next load because it is a derived view. To start with
empty memory, stop all sessions using this add-on and move the entire
`~/.claude/user-essence` folder aside. The next start creates a fresh one.

For a separate test profile, set an absolute `USER_ESSENCE_DIR` before launching:

```sh
USER_ESSENCE_DIR="$HOME/.claude/user-essence-test" \
  claude --plugin-dir "$HOME/Downloads/claude-wait-demo" --resume
```

## Commands

| Command | Effect |
| --- | --- |
| `/essence status` | Show files, settings, counters, pending work and preference IDs |
| `/essence history` | Snapshot candidate user messages in this resumed conversation |
| `/essence history N` | Read one candidate in full |
| `/essence import independently-typed 1,3` | Attest and import selected independent messages |
| `/essence learn` | Extract from up to 20 pending eligible replies; retry after a model failure |
| `/essence consolidate` | Group related preferences under more general ones |
| `/essence compact` | Slim the evidence log now (also runs daily at session start) |
| `/essence set NAME N` | Change a numeric setting (see Settings) |
| `/essence suggest` | Generate options for the most recent assistant answer |
| `/essence pause` / `/essence resume` | Disable/enable capture, learning, guidance and predictions |
| `/essence guide off` / `/essence guide on` | Switch preference context sent to Claude off/on |
| `/essence model haiku` | Set the model used for extraction and predictions |
| `/essence forget ID` | Remove a preference (or undo a group) and suppress its exact ID |
| `/essence fresh` | Reset provenance after explicitly abandoning an assisted draft |
| `/essence wipe confirm` | Erase all evidence and learned preferences (settings are kept); `/essence wipe` alone explains first |
| `/essence help` | Show in-session help |

## Model calls, privacy and practical limits

Storage is local. **Inference is not offline**: the add-on calls Claude through
your existing Claude Code connection, using `haiku` by default. Those calls consume
usage/billing under that connection. It sends bounded conversation excerpts and
relevant preferences; it does not upload the entire evidence log or call any other
service. The Python helper has no network code. No model training or fine-tuning occurs.

Until compaction, the evidence log contains reply excerpts and preceding assistant
context in plaintext. No automatic secret redaction is claimed. Pause capture for material
you do not want stored; pausing does not delete earlier records. The model is told
not to infer sensitive attributes, credentials or personality diagnoses.

Predictions are a separate asynchronous model call and can take several seconds.
Extraction runs first, so a history import can take longer. There is no extra
blocking model request before Claude starts your task. Typing or starting a new
turn invalidates stale options; the add-on never replaces a non-empty draft or
automatically sends a selected prompt. If insertion races with typing, insertion
mode preserves the existing text instead of overwriting it.

History reads the newest 4096 available session rows and does not reconstruct
messages already lost to compaction. Each import accepts up to 40 reviewed messages;
extract 20 at a time with `/essence learn` as needed. Replies over 16,000 characters
are excluded, and context excerpts are bounded. The JSONL store is replayed in
memory; compaction keeps it small. No graph, vector database or SQLite is used.

## Code and verification

| File | Responsibility |
| --- | --- |
| `.claude-plugin/plugin.json` | Plugin identity |
| `hooks/hooks.json` | Registers the module |
| `hooks/register.js` | Claude event integration, suggestions, keyboard UI, commands |
| `hooks/core.js` | Provenance rules, retrieval, model instructions, payload validation |
| `scripts/store.py` | Locked JSONL evidence and atomic JSON profile; source checks |
| `tests/core.test.js` | Provenance and retrieval regression tests |
| `tests/test_store.py` | Real-file persistence, source gating, crash recovery and concurrent writes |
| `tests/integration.test.ts` | Claude Code mod-runtime tests with mocked model and disk calls |

From the extracted folder:

```sh
npm test
claude plugin validate .
claude plugin test .
```

Prepared and tested against Claude Code **2.1.330** on 22 November 2026; 0.3.0 tested
against **2.1.331** on 27 November 2026. Verification
includes the official plugin validator, API type checking, real-file/concurrency
tests and native mod-runtime tests that render and press the suggestion buttons.
Live authenticated model calls and your Mac's terminal paint still require your
local test; no claim is made that a real personal profile was inferred here.
The mods API is early access and may change in later releases.

Official API references used:

- https://code.claude.com/docs/en/plugins/mods/reference
- https://code.claude.com/docs/en/plugins/mods/api
- https://code.claude.com/docs/en/plugins/mods/interface
- https://raw.githubusercontent.com/anthropics/claude-code/main/mods/types/claude-code.d.ts

## Licence

MIT. See `LICENSE` at the repository root.
