# ADR 0016: The setup guide is also a test

Date: 2026-12-24
Status: Accepted

## Context
`SETUP.md` is followed by an agent on a machine that nobody here can see, on three systems. A wrong command in it
costs more than one in the README, because the agent may start to improvise with someone's settings.

## Decisions

**The tests run the guide's own commands.** `tests/test_setup_guide.py` reads the code blocks under each heading and runs
them in an empty home folder whose name has a space and an accent. It uses sh, bash and zsh on macOS and Linux, and
Windows PowerShell, PowerShell 7 and Git Bash on Windows. A new block fails the tests until it is given for both kinds of shell and run.

**Git gets the project from the working copy.** The guide's address stays as it is, and a git setting for the test leads it to
a local repository. Otherwise the tests would check the version on GitHub, not the one being changed.

**Each command stands alone.** Agents often start a new shell for every command, so none relies on an earlier `cd` or variable.

**Consent comes first, in words the guide supplies.** The agent lists every file and gets one yes. The change to Codex's
sandbox is asked about separately, and no answer counts as a no ([ADR 0014](0014-recording-codex.md)). Approving Codex's hooks is
left to the person.

**The by-hand route starts with `install --settings` in a new folder.** That gives the exact entries for the machine without
touching its settings. The entry printed in the guide is compared with what `install` writes.

## Alternatives not taken
- **A separate script for the job:** it would pass while the guide itself was wrong.
- **An `install` that asks questions:** the person talks to the agent, not to the command.

## Consequences
The person's own steps are played by the test, such as approving the hooks. Whether the real apps behave the same way still
has to be tried by a person, and the guide's table says where that has been done.
