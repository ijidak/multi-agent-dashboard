# ADR 0009: Looking up commits and PRs

Date: 2026-12-24
Status: Accepted

## Context
The history keeps a lot of detail about each commit and PR, but an agent should only have to name them.
The details come from git, which is fast and local, and from GitHub, which is neither. The data format
records no folder for a commit, although `refresh` has to find the commit again later.

## Decision
- `update` and `refresh` do every lookup before taking the write lock.
- Lookups only read. They never run `git fetch`, so "on origin" means that the clone's record of origin
  contains the commit, or that GitHub says it has the commit. The second covers a branch that was merged
  and then deleted.
- The branch is one whose first-parent line contains the commit, trying the checked-out branch first. A
  branch that only merged the commit is used last, after the PR's branch.
- The top folder of a commit's repository is added to `directoriesTouched`, unless a given folder is
  already inside it. That is where `refresh` looks, along with the node's `startDirectory`. If neither
  has the commit, GitHub is asked about the recorded `organization/repo`.
- GitHub is asked through `gh`, which already holds the person's sign-in. If gh is missing, signed out,
  offline or silent for 20 seconds, it isn't asked again in that run. What is known is saved.
- A value the agent gives is kept. Lookups fill in the rest, and always give the full hash.

## Alternatives not taken
- **Running `git fetch` first:** slow, and it changes the person's clone.
- **Calling GitHub's API directly:** the command would have to manage a token.
- **A folder field on each commit:** a change to the data format for something `directoriesTouched`
  already means.

## Consequences
- A commit pushed from another clone, to a host other than GitHub, looks unpushed until this clone
  fetches.
- PRs are looked up only on GitHub, and on GitHub Enterprise when the host has "github" in its name, ends
  in `ghe.com` or is named by `GH_HOST`. Merge requests on other hosts are saved as given.
- A commit already on origin is settled, so `refresh` won't notice a PR opened for it later. Running
  `update` again with the same hash does.
