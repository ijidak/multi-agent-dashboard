# Instructions for agents working in this repo

This repo is the source of the agent swimlane tracker. Read [README.md](README.md) first, then
[docs/specification.md](docs/specification.md) (what the owner asked for),
[docs/data-format.md](docs/data-format.md) (the contract every part shares) and
[architecture/Architecture.md](architecture/Architecture.md) (how it fits together).

## This repo is public

- Never commit real swimlane data, prompts, transcripts, credentials, or a filled-in `swimlanes.html`.
  Real data lives in `~/agent-swimlanes/`, outside every repo.
- Never commit machine-specific absolute paths or private project names. Write `~` for the home folder.
- Sample data is invented.

## It has to run on macOS, Linux and Windows

- Python 3.9 or later, standard library only. No shell scripts that a feature depends on.
- Build paths with `pathlib`. Open text files as UTF-8 with `\n` line endings, explicitly.
- If something differs by operating system, handle all three or say plainly in the docs what is missing.
- Say which systems you tested on. Don't claim one you didn't.

## Git

- There is no pull request step and `main` is not protected.
- Small changes can be committed straight to `main`. When several agents are working at once, each
  uses its own branch and git worktree in `~/git/multi-agent-dashboard-worktrees/<task>`.
- When the work is finished and the tests pass, pull, merge into `main`, run the tests again and push.
  Never force-push `main`.

## Documentation

- Every command has `--help` with examples.
- Update README.md and the architecture documents in the same change as the code.
- Record a design decision, or a departure from an existing one, as an ADR in `architecture/adrs/`.
