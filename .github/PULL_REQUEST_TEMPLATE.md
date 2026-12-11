## What changes and why

<!-- One or two sentences. Link the issue or the finding it answers. -->

## Evidence

- [ ] A failing test was written first and I watched it fail before the fix
- [ ] The full suite passes (`.venv/bin/python -m pytest -q`)
- [ ] No safety, privacy or security behaviour is weakened (a child's disclosure still gets a deterministic care reply and a teacher-visible row; nothing leaves the device)
- [ ] The benchmarked model profile (chunk size, context, grounding) is unchanged, or an A/B on correctness and latency is attached
- [ ] CHANGELOG.md and the docs that describe this behaviour are updated
- [ ] If this touches a route, the CSRF, login and role checks are covered by a test
- [ ] If this touches the vault, key slots or provisioning: dry-run output attached and nothing sensitive in logs or argv

## What I did not test

<!-- Name the gaps. An untested area stated plainly is better than a green check that hides it. -->
