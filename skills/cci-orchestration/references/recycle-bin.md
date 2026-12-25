# Recycle Bin: count or purge deleted records

Read this before you count or purge the deleted records of an org. A purge is permanent: nothing
restores a purged record.

## Preview, then purge

`<skill_dir>` is the absolute path of the folder that holds this skill's `SKILL.md`. The script needs the
`sf` CLI, signed in to the org, and the Python package `requests`.

```bash
python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias_or_username>                      # preview: only counts
python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias_or_username> --objects Account,Quote --execute   # purge
```

1. Run the preview, and read the list of objects and counts.
2. Get the user's yes for that org.
3. Run the same command with `--execute`. Name the objects with `--objects` when you do not want the whole bin.

- **A misspelled `--exclude` name is ignored, and that object is purged.** The preview shows it in the list, so
  read the list before you add `--execute`.
- **A blank `--objects` or `--exclude` is refused**, also in a preview, because an unset shell variable gives
  one. Leave the option out to cover every object, or to exclude nothing. Either option given twice is refused
  too: give it once, with the names separated by commas.
- **An object that cannot be counted** is left out with a `skip` line when you do not name the objects, and the
  exit code does not show it.
- **Without `--objects`** the script covers every object that is `queryable` and `undeletable` (the describe
  flag for "has a Recycle Bin"): 508 to 535 on 264 scratch orgs, in roughly 30 seconds.
- **Permissions.** Modify All Data purges every user's deleted records; otherwise only the running user's.
- **Metadata** (deleted fields, objects) is not in the Recycle Bin; use `--purge-on-delete` on a destructive
  deploy instead.

Exit codes: 0 previewed, purged or nothing to do; 1 some records could not be purged, or an API or network
call failed; 2 bad input, an `sf` CLI that is missing or cannot be run, no sign-in, or no `requests` package.

## With CumulusCI

In a clone, the task `empty_recycle_bin` (`tasks/rlm_empty_recycle_bin.py`) runs the same code. It previews too:

```bash
cci task run empty_recycle_bin --org <cci_alias>                                          # preview
cci task run empty_recycle_bin --org <cci_alias> -o objects Account,Quote -o execute true   # purge
```

For the task, a blank `objects` means every object, and a blank `exclude` excludes nothing. It logs a failure as a warning unless you pass `-o fatal true`.

Step 35 of `prepare_rlm_org` purges the whole bin of a scratch org through the flow `purge_recycle_bin`,
without a preview. That flow is for the build. To purge by hand, use the script or the task.

## Read-back

No read-back leaves the org unchanged. Purged rows keep matching `IsDeleted = true` until the platform
removes them, so neither a query nor the preview can tell a purged record from one still in the bin. After three
accounts were purged, the preview still counted three [Measured: 2026-12-25, 264, Developer Edition scratch org].

- **Query:** the same command again, with `--execute`. **This is a purge run:** it also purges what was deleted
  since the first one.
- **Wait for:** none; the purge is synchronous.
- **Compare:** for each object, the number "already purged" with what the first run called "purged" and
  "already purged" together; none may have failed.
  The number can be lower, or the object gone from the list, once the platform has removed the rows. Records
  counted as "purged" were deleted since the first run.
