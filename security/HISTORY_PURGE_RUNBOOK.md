# Git history purge runbook

**Do not run this before the live credentials are rotated and verified dead.** A purge hides the value from the current repository; it does not revoke it. If the old key still works, the exposure remains.

**Owner approval required.** This rewrites every commit SHA and requires a coordinated force-push.

---

## 1. Preconditions

- [ ] Supabase `service_role` key rotated; old key returns 401; new key returns 200.
- [ ] Racing API pair rotated; old pair returns 401; new pair returns 200.
- [ ] Supabase PAT and the two dead Racing API pairs explicitly revoked or confirmed dead.
- [ ] All active services (Railway, GitHub Actions, local `.env`) use the new values.
- [ ] Repository backup exists: a mirror clone stored offline/encrypted.
- [ ] Collaborators, fork owners and open-PR authors notified of the rewrite window.
- [ ] Merge freeze in place; no one pushes during the rewrite.
- [ ] GitHub secret scanning and push protection enabled.

---

## 2. Build the replacement file (secret material)

Create the replacement file **outside the repository**, in an encrypted/restricted folder. It must contain one line per exact secret value:

```text
literal:<old-secret-value>==>REDACTED
```

Include every value from the incident report: Supabase service-role JWT, Supabase PAT, all Racing API username/password pairs, and any other credential confirmed by the scan. Do not use regexes that could redact unrelated text.

Set permissions:

```bash
chmod 600 /secure/velo-purge/replacements.txt
```

Delete this file after the purge. Never commit it, attach it, or paste it into an issue.

---

## 3. Backup and rewrite

```bash
# 1. Mirror backup
git clone --mirror https://github.com/elpresidentepiff/velo-oracle-prime.git /secure/velo-purge/repo.git
cd /secure/velo-purge/repo.git

# 2. Rewrite every ref
git filter-repo --replace-text /secure/velo-purge/replacements.txt --force

# 3. Drop unreachable objects
git reflog expire --expire=now --all
git gc --prune=now --aggressive

# 4. Verify locally before pushing
git log --all --oneline | wc -l
git grep -I -n -E 'sbp_[a-f0-9]{40}|service_role' $(git rev-list --all) -- . || true
```

`git filter-repo` is not bundled with Git. Install it from the official package or `pip install git-filter-repo`.

---

## 4. Force-push

```bash
git push --force --all
git push --force --tags
```

Then:

- Re-clone every working copy; old clones still contain the secrets.
- Rebase or reopen every open PR; old PR heads may be invalid.
- Ask GitHub Support to purge cached views and references for the old commits. GitHub may retain unreachable objects for a period even after a force-push.
- Forks are independent copies. The owner cannot rewrite them; ask known fork owners to delete/recreate, and treat unknown forks as still exposed.
- Update any commit SHAs recorded in issues, dashboards or deployment records.

---

## 5. Verification

```bash
# Fresh clone, not the rewritten working copy
git clone https://github.com/elpresidentepiff/velo-oracle-prime.git /tmp/velo-verify
cd /tmp/velo-verify

# Full patch-stream scan with the repository policy
git log -p -U0 --all --no-color \
  | gitleaks stdin --config .gitleaks.toml --redact --exit-code 1
```

Expected: no findings for the custom Supabase/Racing API rules. `generic-api-key` may still produce historical noise; triage it separately.

Also verify:

- [ ] `git log` no longer contains the old values in any commit.
- [ ] GitHub UI search for the old prefixes returns nothing.
- [ ] Secret scanning alerts are closed as revoked.
- [ ] Open PRs have been rebased or closed.
- [ ] Railway deploy still works from the rewritten `main`.

---

## 6. Rollback

The mirror backup in `/secure/velo-purge/repo.git` is the rollback. If the rewrite breaks the repository:

```bash
cd /secure/velo-purge/repo.git
git push --force --all
git push --force --tags
```

A rollback restores the secrets in history. Only do it if the rewrite is unusable, and re-run the purge after fixing the cause.

---

## 7. Close-out

- [ ] Replacement file deleted.
- [ ] Mirror backup retained offline/encrypted for the agreed retention period.
- [ ] Incident report updated with the purge date, operator initials and verification result.
- [ ] Collaborators and fork owners notified.
- [ ] Old clone warning added to the incident report.
