# Afterline

**Follow-up drafts that learn how you work.**

Afterline is a Claude Code mod that learns how you like to work and suggests what you might ask next. For example, if you often ask Claude to run the targeted tests before wrapping up, it can offer that follow-up when it fits.

## Install

You need Claude Code **2.1.330 or later** with mods allowed, **Python 3.9 or later**, and git access to this private repository. Use the Claude Code terminal on macOS or Linux.

Run these commands in your shell:

```sh
claude plugin marketplace add vasiliskatr/fibre
claude plugin install afterline@local-plugins
```

If GitHub access fails, check your [Git credentials for private marketplaces](https://code.claude.com/docs/en/plugins/host-marketplace#grant-access-to-a-private-marketplace).

Start Claude Code in your project and type `/afterline status` at the Claude prompt. To pick up a saved conversation, start with `claude --resume` from that project's directory.

## Try it

1. Type your own replies as usual. To give the mod a clear preference, try something like “In this project, always run the targeted tests before calling a change done.”
2. When a learned preference fits, reply suggestions appear above the empty prompt. Click one or press its number to insert it. Review or edit the draft, then press **Enter** to send it.
3. Use `/afterline status` to see what it has learned. Use `/afterline pause` to stop capture, learning, guidance, and suggestions. Use `/afterline resume` to turn them back on.

**Your data.** The profile and activity log are stored on your machine. The mod sends conversation excerpts and relevant preferences to Claude through your existing connection. Those calls count toward your usage.

[User guide](afterline/README.md) · [Run from a local checkout](afterline/README.md#run-from-a-local-checkout) · [MIT licence](LICENSE)
