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
- **`--objects` and `--exclude` choose which objects' own deleted records are purged.** A child deleted together
  with its parent, such as a contact of a deleted account, is lost when the parent is purged, and cannot be
  restored. After a purge with `--exclude Contact`, and also after one with `--objects Account`, the contact of a
  purged account could not be restored, and a contact deleted on its own could
  [Measured: 2026-12-25, 264, scratch org].
- **A name that is not a plain object name is refused** (a letter, then letters, digits or underscores). With a
  space for a comma, `"Account Contact"`, Salesforce would read Account.
- **A blank `--objects` or `--exclude` is refused**, also in a preview, because an unset shell variable gives
  one. Leave the option out to cover every object, or to exclude nothing.
- **The script takes one org.** A second `--target-org` is refused, and so is any other option with a value given
  twice. Run it once per org. Give several objects in one `--objects`, separated by commas.
- **An object that could not be counted**, without `--objects`, gets a `NOT COUNTED` line with the status and
  error code, and the exit code is 1. Its deleted records are not in the list and are not purged: run the
  preview again before you purge. An object that you named stops the run instead, and nothing is purged.
- **A `skip` line is not a failure.** The org refused that count with HTTP 400 and one of these codes:
  `MALFORMED_QUERY` (the object takes no query without a filter on an Id), `INVALID_TYPE_FOR_OPERATION` (it takes
  no query), `INVALID_FIELD` (it has no `IsDeleted` field) or `INVALID_TYPE` (the org does not have it). On a bare
  org and on a full default build two objects do so, `IdeaComment` and `NetworkUserHistoryRecent`
  [Measured: 2026-12-25, 264].
- **An object that you name** with `--objects` and that the org refuses with one of these four codes is exit
  code 2. Any other answer that is not a count is exit code 1, with the status and code printed.
- **Another kind of org** (a template org, a Developer Edition org that is not a scratch org, an org with other
  products) may refuse with a code that the script does not know. The object then gets a `NOT COUNTED` line at
  every run, and on a scratch org step 35 of a build logs a warning. That is not a failed purge: the other
  objects are purged. Report the object and its code, so that the code can be added to the list.
- **Without `--objects`** the script covers every object that is `queryable` and `undeletable` (the describe
  flag for "has a Recycle Bin"): 508 on a bare scratch org and 556 on a full default build
  [Measured: 2026-12-25, 264].
- **Permissions.** Modify All Data purges every user's deleted records; otherwise only the running user's.
- **Metadata** (deleted fields, objects) is not in the Recycle Bin; use `--purge-on-delete` on a destructive
  deploy instead.

Exit codes: 0 previewed, purged or nothing to do; 1 some records could not be purged, some objects could
not be counted, or an API or network call failed; 2 bad input, one of the four codes above for an object that
you name, an `sf` CLI that is missing or cannot be run, no sign-in, or no `requests` package.

## With CumulusCI

In a clone, the task `empty_recycle_bin` (`tasks/rlm_empty_recycle_bin.py`) runs the same code. It previews too:

```bash
cci task run empty_recycle_bin --org <cci_alias>                                          # preview
cci task run empty_recycle_bin --org <cci_alias> -o objects Account,Quote -o execute true   # purge
```

For the task, a blank `objects` means every object, and a blank `exclude` excludes nothing. A bad
option value, such as a name that is not a plain object name, fails the task before any request. The task logs
any later failure as a warning, unless you pass `-o fatal true`.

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
  "already purged" together; none may have failed. The number can be lower, or the object gone from the
  list, once the platform has removed the rows. Records counted as "purged" were deleted since the first run.
