# Afterline

**Follow-up drafts that learn how you work.**

Afterline is a Claude Code mod that learns how you like to work and suggests what you might ask next. For example, if you often ask Claude to run the targeted tests before wrapping up, it can offer that follow-up when it fits.

## Install

You need Claude Code **2.1.330 or later** with mods allowed and **Python 3.9 or later** on macOS or Linux.

At the Claude Code prompt, run:

```
/plugin install afterline --marketplace vasiliskatr/afterline
```

Answer `y` to add the marketplace, then press **Enter** to install for your user. From a shell, run `claude plugin install afterline --marketplace vasiliskatr/afterline` instead. While the repository is private, installing needs read access to it and a GitHub credential on your machine, such as an SSH key or `gh auth login` followed by `gh auth setup-git`.

To update later, run `claude plugin marketplace update afterline`. To develop from a checkout instead, see [Try it for one session](afterline/README.md#try-it-for-one-session).

Start Claude Code in your project and type `/afterline status` at the Claude prompt. To pick up a saved conversation, start with `claude --resume` from that project's directory.

## Try it

1. Type your own replies as usual. To give the mod a clear preference, try something like “In this project, always run the targeted tests before calling a change done.”
2. When a learned preference fits, reply suggestions appear above the empty prompt. Click one or press its number to insert it. Review or edit the draft, then press **Enter** to send it.
3. Use `/afterline status` to see what it has learned. Use `/afterline pause` to stop capture, learning, guidance, and suggestions. Use `/afterline resume` to turn them back on.

To change how many suggestions appear, open `/config` or type `/afterline set suggestion_count 2`. [See all settings](afterline/README.md#configure-afterline).

**Your data.** The profile and activity log are stored on your machine. The mod sends conversation excerpts and relevant preferences to Claude through your existing connection. Those calls count toward your usage.

[User guide](afterline/README.md) · [Try it for one session](afterline/README.md#try-it-for-one-session) · [MIT licence](LICENSE)
