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

Run it as one plain command, with nothing chained or piped: no `; echo`, no `&&`, no `| tail`. A permission rule that
allows this command refuses a chain that contains it, and the output itself says what the run did.

1. Run the preview, and read the list of objects and counts. If an object is `NOT COUNTED`, the list is not complete:
   run it once more. If the same object stays so, tell the user with step 2; it is not purged.
2. Show the user the org, the objects and the counts, and get their yes for that org, for two runs in one question:
   the purge, and its [read-back](#read-back). Say that the read-back is the same purge once more, so it also purges
   what was deleted in between, with no preview.
3. Run the same command with `--execute`. Name the objects with `--objects` when you do not want the whole bin.
4. Run the read-back. If the user allowed only the first run, skip it, and report the purge as "unverified: human must
   read back", never as done.

- **The purge takes what is in the bin at that moment**, also records and objects that were not in the previewed
  list. `--objects` limits it to the objects that you name.
- **When a call fails partway**, the line `Stopped at <object>: purged N, already purged M, failed K before the
  failure.` gives the totals so far, and the exit code is 1. The objects before that one are already purged, and
  part of that one may be. The records of the call that failed, up to 200, are in none of the numbers: they may be
  purged or not.
- **The first line of the output** names the org and its URL, so you see which org the alias stands for. Leave that
  line out when you paste the output where others can read it.
- **A name in `--objects` or `--exclude` that the org does not list is refused**, also in a preview: the script exits
  with 2, and the task purges nothing and logs a warning, or fails with `-o fatal true`. The message names every such
  name. The list is the org's global describe, read once per run.
- **A name that is spelled right can be refused too.** The describe lists only objects that the signed-in user can
  access [Dev guide: REST API, Get a List of Objects], and an older `--api-version` lists fewer: 1,210 objects at 50.0
  and 2,710 at 68.0 on one org [Measured: 2026-12-25, 264, scratch org]. Without `--objects`, the script does not
  cover what is not listed.
- **An object that the org lists, but that has no Recycle Bin**, passes this check. In `--exclude` without `--objects`
  it changes nothing. In `--objects`, its count may still be refused, see below.
- **Letter case does not matter:** `--objects account` is Account. The list of objects shows the org's own spelling.
- **`--objects` and `--exclude` choose which objects' own deleted records are purged.** A child deleted together
  with its parent, such as a contact of a deleted account, is lost when the parent is purged, and cannot be
  restored. After a purge with `--exclude Contact`, and also after one with `--objects Account`, the contact of a
  purged account could not be restored, and a contact deleted on its own could
  [Measured: 2026-12-25, 264, scratch org].
- **A name that is not a plain object name is refused** (a letter, then letters, digits or underscores). With a
  space for a comma, `"Account Contact"`, Salesforce would read Account.
- **A blank value is refused** for every option, and so is an empty name in a list, such as `",Quote"` or
  `"Account,"`, also in a preview: an unset shell variable gives them. Leave `--objects` out to cover every object,
  and `--exclude` to exclude nothing. White space around a name does no harm.
- **Write every option in full.** `--exe` is not `--execute`: a shortened option is unknown, and refused.
- **An object named twice** in `--objects`, in any letter case, is counted and purged once.
- **The script takes one org.** A second `--target-org` is refused, and so is any other option with a value given
  twice. Run it once per org. Give several objects in one `--objects`, separated by commas.
- **An object that could not be counted**, without `--objects`, gets a `NOT COUNTED` line with the status and
  error code, and the exit code is 1. An answer without a number is not a count either (`HTTP 200 without a
  count`). The deleted records of that object are not in the list and are not purged: run the preview again before
  you purge. An object that you named stops the run instead, and nothing is purged.
- **A `skip` line is not a failure.** The org lists the object but refuses to count its deleted records, with HTTP 400
  and one of these codes: `MALFORMED_QUERY`, `INVALID_TYPE_FOR_OPERATION`, `INVALID_FIELD` or `INVALID_TYPE`. Without
  `--objects` the object is skipped, the line names it with the code, and the exit code stays 0. Its deleted
  records, if it has any, are not purged. On a bare org and on a full default build two objects are skipped,
  `IdeaComment` and `NetworkUserHistoryRecent`, both with `MALFORMED_QUERY`; no object was skipped there with another
  code [Measured: 2026-12-25, 264].
- **An object that you name** with `--objects` and whose count the org refuses with one of these four codes is exit
  code 2, although the name is right: the message says so, with the code. Any other answer that is not a count is
  exit code 1, with the status and code printed.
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
not be counted, or an API or network call failed or gave an incomplete answer; 2 bad input, a name that the org
does not list, one of the four codes above for an object that you name, an `sf` CLI that is missing or cannot be run, no
sign-in, or no `requests` package.

## When an answer is not complete

Each of these is a failure with exit code 1, never an empty bin or a purge that went well:

- **A purge call that does not give exactly one result for each record it was sent**: one is missing, there twice, or
  for another record. That call has failed. None of its records is counted, although some may be purged, and the
  `Stopped at` line gives the totals of the calls before it.
- **A describe that fails, or that lists no object with a Recycle Bin.** Every org has some, so an empty list is a
  wrong answer, not an empty bin. Neither case says anything about the names that you gave.
- **A count that is not a whole number of zero or more**, or fewer or more counts than objects.

When a later call for the same object fails, the records that failed earlier are counted, but not named.

## With CumulusCI

In a clone, the task `empty_recycle_bin` (`tasks/rlm_empty_recycle_bin.py`) runs the same code. It previews too:

```bash
cci task run empty_recycle_bin --org <cci_alias>                                          # preview
cci task run empty_recycle_bin --org <cci_alias> -o objects Account,Quote -o execute true   # purge
```

A blank `objects` or `exclude`, an empty list (`objects: []`), an empty name in a list, or a name that is not a plain
object name fails the task before any request. So does a `$project_config` value that is not set, which CumulusCI turns into the name `None`. The
task logs any later failure as a warning, a name that the org does not list included, unless you pass
`-o fatal true`. Three things the task cannot see:

- **`exclude:` or `objects:` with nothing after it in YAML** is null, and counts as left out: no exclusion, or every
  object. A list with every line commented out is the same.
- **A misspelled option name in YAML**, such as `excludes:`, is ignored by CumulusCI, and nothing is excluded.
- **`--org`, or the form `--exclude <name>`, given twice:** `cci` keeps the last one without a word. Give `--org`
  once, and write `-o exclude <names>` once: `cci` refuses that form given twice.

Step 35 of `prepare_rlm_org` purges the whole bin of a scratch org through the flow `purge_recycle_bin`,
without a preview. That flow is for the build. To purge by hand, use the script or the task.

## Read-back

No read-back leaves the org unchanged. Purged rows keep matching `IsDeleted = true` until the platform
removes them, so neither a query nor the preview can tell a purged record from one still in the bin. After three
accounts were purged, the preview still counted three [Measured: 2026-12-25, 264, Developer Edition scratch org].

- **Query:** the same command again, with `--execute`. **This is a purge run:** it also purges what was deleted
  since the first one, with no preview. The user's yes must name it. Without that yes, do not run it, and report the
  purge as "unverified: human must read back".
- **Wait for:** none; the purge is synchronous.
- **Compare:** for each object, the number "already purged" with what the first run called "purged" and
  "already purged" together; none may have failed. The number can be lower, or the object gone from the
  list, once the platform has removed the rows. Records counted as "purged" were deleted since the first run.
