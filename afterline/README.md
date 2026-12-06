# Afterline

**Follow-up drafts that learn how you work.**

Afterline learns working preferences from replies you type yourself. When a learned preference fits the conversation, it offers editable follow-up replies above the Claude Code prompt. [Install Afterline](../README.md#install)

## Use it in a conversation

Type your own replies to teach the mod. It learns from eligible replies in the background after Claude finishes a turn. An explicit, lasting preference can take effect after one reply. An inferred preference usually needs two supporting replies. Preferences apply to the current project unless you explicitly say they apply across projects.

When a suggestion appears, click it or press its number while the prompt is empty. Review the draft, edit it if you like, and press **Enter** when you're ready to send. You can also type a reply of your own. The mod excludes selected or edited suggestions, pasted text, and recalled drafts from learning. To discard a selected suggestion and start a reply that can teach the mod, clear the prompt and run `/afterline fresh`.

If no suggestions appear, check `/afterline status` for pending work and active preferences. Suggestions can take a few seconds and appear only when an active preference matches the conversation. Claude Code's own dim prompt suggestion still appears, except while Afterline's suggestions are showing. Accepting it with Tab never teaches the mod.

## Learn from a saved conversation

You can explicitly import earlier messages you wrote independently. After opening the conversation with `claude --resume` from its project directory:

1. Run `/afterline history` in Claude Code to list candidate messages. Use `/afterline history 3` to read message 3 in full.
2. Type `/afterline import independently-typed 1,3`, replacing the numbers with the messages you reviewed and wrote yourself. Leave out Claude's suggestions, edits of those suggestions, and copied model output.
3. Run `/afterline status` to check progress. Use `/afterline learn` to retry pending extraction or `/afterline suggest` to request suggestions for the latest answer.

## Controls

| Command | What it does |
| --- | --- |
| `/afterline status` | Shows settings, learned preferences, pending work, and storage paths. |
| `/afterline guide off` | Stops adding preferences to prompts while keeping reply suggestions available. Use `/afterline guide on` to restore guidance. |
| `/afterline pause` / `/afterline resume` | Pauses or resumes capture, learning, guidance, and suggestions. Existing records are kept. |
| `/afterline forget ID` | Stops using that preference. Its evidence stays in the log. |
| `/afterline wipe confirm` | Erases saved evidence and preferences. Settings are kept. |
| `/afterline help` | Lists commands for history, learning, settings, and maintenance. |

## Configure Afterline

Open `/config` in Claude Code to see and change Afterline's settings alongside your other settings. You can also type `/afterline set NAME NUMBER`, for example `/afterline set suggestion_count 2`. Settings are saved in your Claude Code user settings and apply to every project.

| Setting (`/afterline set` name) | Default | Range | What it changes |
| --- | ---: | ---: | --- |
| `suggestion_count` | 3 | 1–9 | Maximum number of reply suggestions shown. |
| `guide_limit` | 5 | 0–10 | Maximum number of relevant preferences added to your next prompt as guidance. Use 0 to omit them. |
| `retrieval_limit` | 8 | 1–20 | Maximum number of relevant preferences Claude uses to draft suggestions. |
| `retention_days` | 90 | 7–3650 | Age at which compaction can remove unused evidence and old suggestion records. |
| `consolidate_every` | 0 | 0–100 | How many new preferences in a project or the global scope trigger automatic grouping. With 0, group them manually using `/afterline consolidate`. |

Guidance (**Add preferences to prompts** in `/config`) is on by default. Use `/afterline guide off` to keep suggestions while turning guidance off, and `/afterline guide on` to restore it. The default model is Haiku. Use `/afterline model NAME`, or **Model** in `/config`, to select another model available in your Claude Code session. Pausing with `/afterline pause` is kept in the local profile, so it applies to every open session at once.

## Data and privacy

The mod stores `profile.json` (the profile) and `evidence.jsonl` (the activity log) in `~/.claude/afterline/` by default. A store from before the rename, in `~/.claude/user-essence/`, moves there automatically the first time Afterline runs. The files are readable by your user account and may contain plaintext excerpts from replies and nearby assistant text, including replies excluded from learning. Use `/afterline pause` before a conversation you want the mod to skip. Set `AFTERLINE_DIR` to an absolute path before launch to use a separate profile.

The mod uses your existing Claude Code connection, with Haiku by default. It sends conversation excerpts and relevant preferences when learning or suggesting replies. By default, it can also attach relevant preferences to your next prompt as guidance. These calls count toward your Claude usage. The files stay local.

## Try it for one session

Open a shell in the project you want to work on. Point `--plugin-dir` at the `afterline/` folder in your local copy.

```sh
claude --plugin-dir /path/to/local-copy/afterline
```

Add `--resume` to pick a saved conversation, or `--continue` to open the most recent one in that project. This loads the mod for that launch.

## Development

From the `afterline/` directory, run these checks.

```sh
npm test
claude plugin validate .
claude plugin test .
```

`npm test` uses Node.js and Python. The Claude Code integration tests mock model and disk calls. See the [Claude Code mod reference](https://code.claude.com/docs/en/plugins/mods/reference) for the hook API and [LICENSE](../LICENSE) for the MIT terms.
