## Linked issue

Refs #

<!-- Keywords: see governance/BRANCHING_POLICY.md, "Merging and promotion". A ticket pull request into a role branch uses "Refs #n"; the integration pull request into dev uses "Closes #n". Provisional. -->

## Branch and baseline

- Branch: `feature/<id>-<short-name>` or `fix/<id>-<short-name>`. `<id>` is the ticket's `L` id, such as `L320`; the issue number goes under "Linked issue" above (provisional).
- Baseline: the short commit id of the `dev` commit this branch was cut from (provisional).
- Goes into: the role branch, or `dev` for an integration or update, or `main` for a hotfix.
- Update PR only: applicability checked for each change, and unfinished work kept.

## Role

- [ ] AI/ML
- [ ] Android/Product
- [ ] Data Integration/Platform
- [ ] Shared foundation

## What changed

## Checks run

<!-- The commands and their results. Say which checks were not run. -->

## Contracts or schemas touched

<!-- Paths, or "none". A change here needs review from the affected roles. -->

## Not done yet

<!-- Anything left for a later ticket. -->

## Ready to merge

- [ ] Finished: the acceptance criteria are met
- [ ] Reviewed by a code owner
- [ ] Short: merged within the week, or the ticket was split
- [ ] Branch deleted after the merge
