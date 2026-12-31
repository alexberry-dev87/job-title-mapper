# job-title-mapper

This tool reads a list of job titles. For each title it gives a function, a finer kind of work, a level and a scope. It
follows the rules in your settings files, so the same title gets the same answer each time with the same settings.

It is a skill for Claude Code. You can also type its commands yourself. A row is one line of your list. It is not a
count of different people.

## What it does

- Reads a comma-separated CSV file with a column `title`.
- Writes a CSV file with one row of answers for each row it read. When your list has several columns, an empty line is
  skipped. When it has the column `title` only, an empty line is a row, and its `row_outcome` is `no_title`.
- Prints counts, not titles, when it maps a list.
- Says which rule decided whether a title is in or out.
- If you ask, holds back a title that may carry the name of a person or a company.
- Carries settings to another machine in one file, called a pack.

## What it does not do

- It has no AI step. A title that no rule can place stays `unplaced`.
- It does not look anything up. It uses the title and the settings only.
- It does not predict anything about the people in a list.
- It does not find people, build lists or add data to them.

## What you need

It is tested on a Mac. It needs Python 3.9 or later and nothing else to install. To install it, read `INSTALL.md`.

## Contact data

The person who owns the settings is called the owner. The owner is responsible for the contact data.

- Make sure your organisation allows you to use the list in this way.
- Keep lists and answers in a private place, outside the skill folder and outside any git working tree.
- The answers file holds your titles, and any names in them. Treat it like the list itself.

Version 1 sends nothing anywhere. The tool makes no call to any service. Claude Code is different: text that Claude Code
reads or shows in a chat is sent to the AI service behind it. This includes settings files that it opens.

## How to start

Run the commands from inside the skill folder. Replace `DIR` with your workspace and `FILE` with a file. Give full
paths. The workspace is a folder you choose, outside the skill folder and outside any git working tree. Your settings are
in `DIR/settings`. In place of `--workspace` you can set the environment variable `TITLE_MAP_WORKSPACE`.

Make the workspace with a copy of the example settings, test the settings, then map a list:

```
python3 title_map.py init --workspace "DIR"
python3 title_map.py run-tests --workspace "DIR"
python3 title_map.py map-titles --workspace "DIR" --input "FILE" --out "FILE"
```

`--out` must be a new file. The tool refuses a file that exists, and one inside the skill folder or a git working tree.
Other columns of your input are not carried into the answers.

A refused command prints what is wrong and what to do, and ends by saying that nothing was written. That holds for
lists, answers and settings. A refused `init` can leave the new, empty workspace folder in place. When settings have
faults, `run-tests`, `map-titles` and `pack export` list them, up to 20. `pack verify` and `pack import` give the names of
the files that hold faults. The exit code is 0 when done, 1 when tests differ or a pack is refused, and 2 when a command
is refused.

## The answers file

| Column | What it holds |
|---|---|
| `title` | The title from your list |
| `shown_title` | The title as tidied by the tool |
| `function` | The main function |
| `function_detail` | The sub-function, a finer kind of work |
| `level` | The rank read from the title |
| `scope` | `global`, `regional`, `country` or `unstated` |
| `further_functions` | Other functions in the title, split by `;` |
| `status_<id>` | One column for each team in `teams.json`: `target_yes`, `target_if`, `target_open` or `target_no` |
| `row_outcome` | What happened to the row |
| `rule` | What decided in or out |

| `row_outcome` | Meaning |
|---|---|
| `placed` | The title has a function |
| `unplaced` | No rule could place it |
| `no_title` | The title is empty |
| `too_general` | Only a rank or a general word |
| `out_confirmed` | A ruling or a confirmed rule keeps it out |
| `out_waiting` | A rule would keep it out, and the owner has not confirmed that rule |
| `held_for_name` | With `--check-names`: a name may be in it. The other answers are blank |

Without `--check-names`, one case gives `held_for_name` too: a title that is longer than 1,000 characters while the tool
reads it.

A cell that would start with `=`, `+`, `-`, `@`, a tab, a carriage return or a line feed gets an apostrophe in front.

A `status_<id>` cell is empty when the title has no function, and on a row with `held_for_name` or `no_title`.

Version 1 reads no team column. Each row is treated as a row with no team. So a title is out only if every team in the
settings would keep it out. A ruling for some teams only is not applied. The `status_<id>` columns still show the target
status of the title for each team.

## Names in titles

`map-titles` does not check for names unless you add `--check-names`. Without it, every title is read and decided, except
one that is too long, as said above. With it, the cuts in `reading.json` are tried first. A title that still has a word
that is not an ordinary word is held. The tool sees the title only, so a name that is an ordinary word can pass. Read
your answers before you send them to anyone. `run-tests` always checks for names, in the same way.

## Make it your own

The example settings describe one invented seller of payroll services. Every company, person, quotation, decision, date
and made-up word in them is invented. They are small. With your own list, expect many `unplaced` rows, and held rows with
`--check-names`, until you add your own words and rules.

1. Change the files in `DIR/settings`. `SETTINGS_GUIDE.md` explains each one.
2. Add expected answers to `acceptance.csv`. Use invented titles only, because a pack carries this list.
3. Run `run-tests` after every change. For a line that differs it prints the case id and the column, never the title.
4. Map the list again, to a new file.

## Carry settings to another machine

A pack is one Markdown file with your settings. It does not hold your lists. It can hold titles and free text that you
put into the settings. Each file is in a pack twice: once to read and once encoded. `pack verify` and `pack import` use
the encoded part only. The part to read is there for people.

On the first machine, give `--out` a new file. It must be outside the settings folder, outside the skill folder and
outside any git working tree, and on the disk of the Mac itself:

```
python3 title_map.py pack export --workspace "DIR" --out "FILE"
```

It prints the places to look at before you send the file, as file and line or key, never the words. It also prints the
number of files and the content code, 16 signs in four groups. Send the code apart from the file. `TEXT` is that code.

On the other machine, follow these four steps in this order:

```
python3 title_map.py pack verify --pack "FILE" --code "TEXT"
python3 title_map.py init --workspace "DIR"
python3 title_map.py pack import --workspace "DIR" --pack "FILE" --code "TEXT"
python3 title_map.py run-tests --workspace "DIR"
```

`pack verify` needs no workspace and changes none of your files. It unpacks the pack into a temporary folder and removes
that folder when it ends. `pack import` needs a workspace made by `init`. It keeps the old settings in a backup folder
inside the workspace and prints where.

## Known limits of version 1

- A workspace is for one person and one command at a time. Version 1 has no lock.
- Settings and packs hold patterns and tests, and some can make the tool run for a very long time. Use settings and packs
  that you made yourself, or that someone you trust sent to you.
- The size of a list has no limit, and the tool holds the whole list in memory.
- When the `settings` folder of a workspace is a link, `run-tests` and `map-titles` follow it.
- A pack that passes `pack verify` can still give lines that differ in `run-tests`. Step 4 above shows them.
- Version 1 gathers warnings about settings and does not print them.

## Not in version 1

- The commands `doctor`, `inspect`, `run`, `classify`, `hard-checks`, `report`, `approve`, `snapshot`, `check` and
  `verify`, and `pack export --reference-list`. Each answers that it is not built in version 1.
- A master table of titles, its history, approval, and recorded decisions on held titles.
- Review lists, run folders, a report page, a summary and an independent check.
- AI workers and an outside checking service.
- Reading other columns of a list: names, employer, team and filters.
- Fitting status columns after teams change, and a reference title list.
- Starter settings for many industries, and example lists.

## Licence

The licence is MIT, see the file `LICENSE`. Every file of version 1 is under that licence. Version 1 holds no material
from any other source.
