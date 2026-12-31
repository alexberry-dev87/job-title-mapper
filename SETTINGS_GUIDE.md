# Settings guide

This guide is for a person who writes settings. The files are in `DIR/settings`. `DIR` is your workspace. All examples
come from the example settings, which describe an invented seller of payroll services.

After every change, run:

```
python3 title_map.py run-tests --workspace "DIR"
```

## How a title is decided

1. All settings are loaded and checked. Any fault stops the command.
2. A row with no title gets `no_title`.
3. Names are checked only by `run-tests`, and by `map-titles` with `--check-names`. A name is cut out if that is safe.
   A title that holds a word outside the ordinary words is `held_for_name` and is read no further. Without the name
   checks, a title that is longer than 1,000 characters while it is read is `held_for_name` too.
4. The title is translated if needed, tidied and read. Read first: level, scope.
5. A title that cannot be translated, or that `not_placed_when` matches, is `unplaced`. A title that `vague_when` matches
   is `too_general`.
6. Otherwise the function rules collect functions. The first of them in `taxonomy.json` order is the main one. Then its
   sub-function is chosen. No function means `unplaced`.
7. A placement of this exact title overrides what steps 5 and 6 found.
8. A target status is worked out for each team.
9. In or out is decided for each team. The first answer wins, in this order: title ruling, look-alikes, cues, `never`
   rules that are `ruled`, `always` rules, `rescue` rules, vague titles (in), `never` rules that are `pending`, exclusion
   rules. If nothing matches, the title is in.
10. A removal that is confirmed gives `out_confirmed`. One that waits gives `out_waiting`. Otherwise the row is `placed`,
    `too_general`, `unplaced`.

Version 1 reads no team column, so each row has no team. All teams are then asked. The title is out only if every team
would remove it. Only title rulings for all teams apply. A `rescue` rule gives way if any team has a confirmed exclusion.

## Rules for all files

- Only the 22 files below may be in the folder, and an optional logo. All 22 must be there.
- Text is UTF-8.
- A JSON file starts with `"format_version": 1`. Every key must be there. No unknown or repeated key. Test options may
  be left out. What is inside `external` of `checker.json` is not checked (section 13).
- A CSV file has exactly the columns shown, in that order. A cell has no line break, no space at either end, and does not
  start with `=`, `+`, `-`, `@` or a tab. No blank rows. An empty cell means none.
- A rule id has 1 to 60 letters, digits, `-` and `_`, and starts with a letter or digit. Ids that differ only in letter
  case are the same.
- Ids of functions, levels, scopes, sub-functions are names. They may also hold spaces and `& / - , . ( )`.
- Several ids in one cell are split by `|`. Secondary functions are split by `;`.
- Order matters wherever "first match" is said.

### Teams on a rule or row

`teams` and `not_teams` take these ids: `place:<id>`, `segment:<id>`, team ids. An example is `segment:segment-major`. An empty
`teams` means every team. An empty `not_teams` means nobody. `not_teams` always wins. A team `based_on` another counts
wherever that other team is named. A rule or row that covers no team stops the load, unless `may_be_idle` is true (in a
CSV file, `yes`).

### Tests

A rule's `when` and `unless` are tests. A test has one operator:

| Operator | True when |
|---|---|
| `pattern` | The pattern is found |
| `terms` | A term of a word list is found |
| `on_list` | The whole text is on an exact list |
| `every_word` | Every word is on a word list |
| `part` | A part of the split title passes a test |
| `fact` | One of `function`, `function_detail`, `level`, `scope` is `in` or `not_in` a list |
| `found` | A function has been found (function rules only) |
| `team` | The team is named |
| `test` | A named test is true |
| `all`, `any`, `not` | Tests put together |

Options are `view`, `groups`, `drop_leading`, `split`, `which` and `except`. Patterns are Python regular expressions on
lower-case text, at most 1,000 characters. They may not use inline flags, back-references or conditional groups. A test
in a rule can go only where its facts are already known. A team test never stands in an `unless`.

```json
{"test": "assistant", "view": "settled"}
```

## 1. `general.json`

Names, the offer and run numbers.

| Key | What it holds |
|---|---|
| `format_version` | Version of the settings format, now 1 |
| `offer_description` | What the owner offers, at most 300 characters |
| `organisation_name` | Name for the report header, at most 80 characters |
| `owner_name` | Name of the person who approves titles |

`worker_model` is advice on the model for AI workers, at most 60 characters.

`ai_batch_size` is the most titles in one batch for an AI worker, 1 to 500.

`approved_share_needed` is the lowest share of rows, from 0 to 1, that are backed by approved titles.

`held_titles_file` is the file name for decisions on held titles, ending in `.csv`.

`master_file` is the file name of the master table, ending in `.csv`.

`max_unclassified_share` is the highest unclassified share for a finished run, 0 to 1.

`reader_name` is the name of the reader in the evidence, at most 60 characters.

Version 1 loads and checks these seven keys and does not use them.

Part of the file:

```json
{"format_version": 1, "offer_description": "Payroll services for companies that want their staff paid correctly and on time"}
```

## 2. `teams.json`

Teams and the facts about them. There may be no teams.

- `segments`: each has `id`, `label`, `aliases`.
- `places`: each has `id`, `label`, `aliases`, `within`.
- `teams`: each has `id`, `label`, `aliases`, `segment`, `place`, `based_on`.
- `use_wider_place`, `extra_teams`, `unclear_names`.

A team spelling must mean one team only. `within` and `based_on` may not form a loop. Each team gives one
`status_<id>` column in the answers.

```json
{"id": "sales-france-major", "label": "France major employers", "aliases": ["Major employers in France"],
 "segment": "segment-major", "place": "place-france", "based_on": "sales-all-major"}
```

## 3. `taxonomy.json`

Functions, levels, scopes, sub-functions.

- `priority_function`: a function id or null. If set, it is first in `functions`. If null, `lookalikes` and `cues` must
  be empty.
- `functions`: two or more, in order of priority. Each has `id`, `label`, `description`, `examples`, `colour`,
  `catch_all`, `function_details`. Exactly one has `catch_all` true.
- `levels`: highest first, each with `id`, `label`, `description`, `examples`.
- `level_groups`: group name to level ids, used as `@name`.
- `scopes`: each with `id`, `label`, `description`.

The level ids, with their rank from 1 as the highest:

| Level id | Rank |
|---|---|
| `Assistant` | 9 |
| `C-level` | 1 |
| `Director` | 6 |
| `EVP / SVP` | 2 |
| `Head of` | 4 |
| `Individual contributor` | 8 |
| `Manager` | 7 |
| `Not stated` | 10 |
| `Senior Director` | 5 |
| `VP` | 3 |

The scope ids:

| Scope id | Meaning |
|---|---|
| `country` | One country |
| `global` | Global, international or multinational |
| `regional` | A region of several countries, or a part called regional |
| `unstated` | No word of geography |

```json
{"id": "Payroll management", "label": "Payroll management", "description": "Leads or manages payroll",
 "examples": ["Head of Payroll"]}
```

## 4. `column_rules.json`

How the columns of a contact list are recognised.

Keys: `identity_headers`, `never_identity_headers`, `leak_check_headers`, `given_name`, `family_name`, `company`,
`value_readers`, `profile_hosts`, `title_headers`, `team_headers`, `segment_headers`, `place_headers`, `dimensions`.

A value reader has `headers` and `read_as`: `email`, `web`, `id` or `text`. A `web` reader needs at least one host in
`profile_hosts`. A dimension has `headers`, `label` and `kind`: `plain`, `long` or `size`.

Version 1 checks this file. It reads only the column `title`.

```json
{"headers": "domain|profile|url|web|website", "read_as": "web"}
```

## 5. `reading.json`

How a title is tidied, cut into parts and checked for names.

- `steps`: rewrite steps, each with `id`, `do`, `when`. `do` is `replace`, `clear`, `keep_own_part`, `swap_parts` or
  `close_bracket`. Other keys are `pattern`, `with`, `spaces`, `keep_if_empty`, `at`, `put_back`, `join`, `split`.
- `short_forms`: ids of the steps that spell short forms out.
- `readings`: `shown`, `unplaced`, `status`, `in_out`, each with `steps` and `spell_out`.
- `views`: each with `id`, `from`, `steps`. `settled`, `flat` and `own` must exist.
- `lookup_key`: `spell_out` and `steps`. It makes the key by which rulings, placements and exceptions are found.
- `splits`: `id`, `pattern`, `tidy`.
- `list_views`, `foreign_markers`.
- `casing`: `upper_list`, `lower_list`, `fixed`.
- `names`: `flags`, `row_word_min`, `own_value_min`, `any_value_min`, `cuts`. A cut has `id`, `words` (`none`,
  `unknown` or `identity`) and `steps`.

```json
{"id": "remove-temporary", "do": "replace", "pattern": "^temporary\\b", "with": "", "spaces": true,
 "keep_if_empty": true, "when": null}
```

## 6. `named_tests.json`

Tests that several rules share. Key: `tests`, each with `id`, `label`, `when`. The test `assistant` must exist. It says
that the person assists or supports somebody else.

```json
{"id": "payroll-own-work", "label": "Payroll is the holder's own work", "when":
  {"pattern": "\\b(?:payroll(?! (?:lecturer|recruiter|recruitment|teacher|trainer|tutor)\\b)|payslip)\\b"}}
```

## 7. `function_rules.json`

Reads functions, levels, scopes, sub-functions, vague titles.

- `subject`: the view that tests read when they name none.
- `not_placed_when`: a test for titles that must not be guessed.
- `vague_when`: a test for titles with only general words.
- `functions`: ordered rules with `id`, `label`, `when`, `unless`, `add`, `drop`, `stop`. All are tried. `stop` ends the
  list.
- `function_details`: for every function, `rules` (`id`, `when`, `unless`, `function_detail`) and `otherwise`.
- `level`: `routes` (`id`, `when`, `read_from`, `otherwise`), `ladder` (`id`, `when`, `level`) and `double_ranks`
  (`view`, `split`, `ignore_levels`). The first matching step of the ladder wins. The last route has `when` null.
- `scope`: `subject`, `rules` (`id`, `when`, `unless`, `scope`) and `otherwise`.

```json
{"id": "function-payroll", "label": "Work on pay is named", "when": {"test": "payroll-own-work"}, "unless": null,
 "add": ["Payroll"], "drop": [], "stop": false}
```

## 8. `exclusion_rules.json`

What is taken out, and why. Keys: `subject`, `categories`, `default_category`, `rules`.

A category has `id`, `label`, `state`, `follows`, `owner_quote`, `date`, `note`. Its `state` is:

| `state` | A match means |
|---|---|
| `ruled` | Out, confirmed |
| `pending` | Out until the owner rules |
| `status_only` | Stays in. The target status is `target_no` |

`default_category` is required. It is `ruled` or `pending`. A category that follows it has a blank `state`,
`owner_quote` and `date`.

A rule has `id`, `label`, `teams`, `not_teams`, `may_be_idle`, `when`, `unless`, `category`, `category_by_term`, `note`.
The first match wins, for each team. A block has `block`, `teams`, `not_teams`, `may_be_idle`, `when`, `unless`, `rules`
and `otherwise`, which is null here.

```json
{"id": "exclude-bureau", "label": "Works for a payroll bureau, payroll provider or payroll vendor", "teams": [],
 "not_teams": [], "may_be_idle": false, "when": {"pattern": "\\bpayroll (?:bureau|provider|vendor)\\b"},
 "unless": null, "category": "category-not-buyers", "category_by_term": {}, "note": ""}
```

## 9. `in_out_rules.json`

The owner's own in and out rules. Keys: `subject`, `lookalikes`, `cues`, `never`, `always`, `rescue`.

- `lookalikes`: out. They carry a cue word but do not own the work.
- `cues`: in. They mark the people who own what you sell.
- `never`: out.
- `always`: in.
- `rescue`: in, unless an exclusion is confirmed.

A rule has `id`, `label`, `state`, `teams`, `not_teams`, `may_be_idle`, `when`, `unless`, `owner_quote`, `date`, `note`.
`state` is `ruled` or `pending`. Only a `never` rule may be `pending`.

```json
{"id": "rescue-bookkeeper", "label": "Bookkeepers", "state": "ruled", "teams": [], "not_teams": [],
 "may_be_idle": false, "when": {"pattern": "\\b(?:bookkeeper|bookkeeping)\\b"}, "unless": null,
 "owner_quote": "Keep bookkeepers unless I have ruled them out", "date": "2026-11-16", "note": ""}
```

## 10. `target_policy.json`

Optional. It says which titles each team goes after. It never decides in or out.

Keys: `subject`, `status_labels`, `rules`. `status_labels` has wording for these ids: `target_if`, `target_no`,
`target_open`, `target_yes`. The answers file shows the ids.

A rule has `id`, `label`, `teams`, `not_teams`, `may_be_idle`, `when`, `unless`, `status`, `list_note`. `status` is one of
`target_if`, `target_open`, `target_yes`. Only an exclusion rule or a placement gives `target_no`. The first match
wins. No match gives `target_open`. An empty `rules` list means no policy. With no teams it must be empty.

```json
{"id": "target-small-finance", "label": "Finance in small businesses is not settled", "teams": ["sales-all-small"],
 "not_teams": [], "may_be_idle": false, "when": {"fact": "function", "in": ["Finance"]}, "unless": null,
 "status": "target_open", "list_note": ""}
```

## 11. `checks.json`

A second look at results, kept apart from the rules. Keys: `never_in`, `always_in`, `watch_lists`. Each item has `id`,
`label`, `when`. Named tests are not allowed here. Version 1 checks the file and does not run these checks.

```json
{"id": "check-payroll-lead", "label": "Someone in charge of the pay run was dropped",
 "when": {"pattern": "\\b(?:head of payroll|payroll director|payroll manager)\\b"}}
```

## 12. `report.json`

Titles, names, groups and colours for a report page. A later version uses it. Version 1 loads the file and checks its
keys.

Keys: `report_title`, `group_labels` (`unidentified`, `out_of_scope`), `display_order`, `comparison_pairs`,
`size_bands`, `list_name_words`, `limits`, `theme`, `logo_file`.

`display_order` names every function once.

For `logo_file`, version 1 checks only that the value is null or text. It does not look at the logo file itself, its name
or its size. A pack carries one logo file, `page_logo.png` or `page_logo.jpg`, of at most 5 MB.

```json
{"id": "compare-major-small", "label": "Major employers against small businesses",
 "left": {"label": "Major employers", "teams": ["segment:segment-major"]},
 "right": {"label": "Small businesses", "teams": ["segment:segment-small"]}}
```

## 13. `checker.json`

Settings for an independent check. A later version uses it.

Version 1 checks three things: `format_version`, `provider`, and that `external` is an object. It reads and checks
nothing inside `external`. The keys of `external` listed here, and the two sentences on `key_env` and the address,
describe what a later version will ask for.

Keys: `provider` (`claude` or `external`) and `external`, which holds `adapter`, `address`, `model`, `key_env`,
`price_per_million_tokens`, `spend_cap`, `stop_at`, `trial_titles`, `max_title_length`, `max_request_bytes`,
`agreement_mark`, `confidence_mark`, `set_aside_factor`, `retries`, `failures_to_stop`, `seconds_between`,
`request_seconds`.

`key_env` is the name of an environment variable, never a key. It starts with `TITLE_CHECKER_`. An address is `https`
with a host name.

Part of the file:

```json
{"format_version": 1, "provider": "claude", "external": {"key_env": "TITLE_CHECKER_KEY", "spend_cap": 0, "stop_at": 0}}
```

## 14. `word_lists.csv`

Named lists of terms. Keep the rows of one list together. Their order is the order of the list.

`mode` is `inside`, `word`, `stem` or `equals`. The list `leak_explained` holds ordinary words that are also names, and
needs a `note`. The lists named in `casing` set capitals and small joining words.

```
list_id,term_id,group_id,term,mode,note
country_words,country_001,,france,word,
```

## 15. `exact_titles.csv`

Named lists of whole titles. The list `released` holds titles that a person has read and released from the unknown-word
check. The list `forbidden_in_report` is for a later version. Both lists leave `teams`, `not_teams` and `may_be_idle`
blank.

```
list_id,entry_id,title,teams,not_teams,may_be_idle,note
released,released_001,kanban coordinator,,,,
```

## 16. `ordinary_words.csv`

Words that are not taken for a name. When names are checked, a title with a word that is not here or in the glossary
can be held. Use letters and inner hyphens only. `group_id` is required. No word twice.

Add real job words. Never add a word to free a title that holds a name. A person or company of that name would then pass
too.

```
word,group_id,note
payroll,group-pay,
```

## 17. `translations.csv`

Whole-title translations and a word glossary. `kind` is `title` or `word`. A title row may have a `release`, `always` or
`unchanged`, which lets it pass the unknown-word check. A word row has `marks_language`, `yes` or `no`.

A whole title is tried first. Glossary words are used if the title has a foreign marker or a marking word.

```
entry_id,kind,language,source,english,release,marks_language,note
title_004,title,nl,boekhouder,bookkeeper,unchanged,,
```

## 18. `title_rulings.csv`

Single titles that the owner puts in or out. `decision` is `in` or `out`. `state` is `ruled`, `pending` or `superseded`.
An `in` row may not be `pending`. A `superseded` row is not applied.

A ruling also covers the title with other punctuation or letter case, and `&` for `and`. Where several reach a team, the
nearest wins: the team itself, then its place or segment, then its base team, then all teams. Between two places, the
narrower one is nearer.

```
ruling_id,title,teams,not_teams,may_be_idle,decision,state,owner_quote,date,note
ruling_001,finance systems analyst,,,,out,ruled,This role only keeps the finance system running,2026-11-23,
```

## 19. `placements.csv`

The full answer for a single title. These cells are required: `confidence` (`high`, `medium`, `low`), `function`,
`function_detail`, `level`, `placed_by` (`ai` or `owner`), `reason`, `scope`. `team_status` holds `team=state` pairs
split by `|`.

```
placement_id,title,function,function_detail,level,scope,further_functions,team_status,confidence,placed_by,reason,date
placement_002,talent scout,Human resources,Recruitment,Individual contributor,unstated,,,medium,ai,The title names looking for new staff,2026-11-30
```

## 20. `title_exceptions.csv`

A title that escapes one named rule. Columns: `exception_id`, `title`, `rule_id`, `teams`, `not_teams`, `may_be_idle`,
`reason`, `agreed_by`, `date`. `rule_id` is the id of a rule of one of these kinds: exclusion, in-or-out, target. It is not a block. The later rules are
still tried.

One row of the example settings, `exception_001`, has the title `recruitment operations manager` and the `rule_id`
`exclude-recruiters`.

## 21. `check_exceptions.csv`

A title excused from a check in `checks.json`. `spelling` is `any` or `exact`. Version 1 accepts an empty `owner_quote`
and an empty `date`. It checks the file and does not use it.

```
exception_id,title,check_id,spelling,owner_quote,date
excuse_001,retired payroll manager,check-payroll-lead,any,A retired person no longer chooses anything,2026-12-07
```

## 22. `acceptance.csv`

Invented titles with the answers you expect. `run-tests` compares each line, always with the name checks. For a line
that differs it prints the case id and the column, never the title.

A cell with `*` is not compared. An empty cell must be empty in the answer. `team` is a team spelling or empty.
`rule_id` is the id of what decided, without category and label. It is the placement's id if a placement gave the answer
and no rule decided. `team_status` is a state id.

```
case_id,title,team,row_outcome,function,function_detail,level,scope,further_functions,team_status,rule_id
case_001,Head of Payroll,All countries major employers,placed,Payroll,Payroll management,Head of,unstated,,target_yes,keyword-payroll
```

## The `rule` column in the answers

It holds the id and label of what decided, such as `keyword-payroll: Runs payroll`. For an exclusion the category comes
first: `category-not-buyers/exclude-bureau: Works for a payroll bureau, payroll provider or payroll vendor`. A title
ruling stands as its id alone. So do these: `default_in` (nothing removed it), `vague_in` (a vague title).

## Checks on loading

The load stops on, among other things:

- An unknown file, a missing file or key, an unknown key, a wrong header or a wrong type.
- A repeated id. These are unique across all files: `placement_id`, rule ids, `ruling_id`.
- A reference to something that does not exist, or a missing default category.
- A loop in views, steps, named tests, places or based-on teams.
- Two decisions that conflict, or a team spelling that could mean two teams.
- A rule or row that covers no team, unless it may be idle.
- A pattern that does not compile, is too long or runs too long.
- A date that is not `YYYY-MM-DD` or is in the future.
- A number outside its range, a file over 5 MB, a CSV file over 50,000 rows or a cell over 2,000 characters.
- A link in place of a settings file.
- A web reader with no profile host.

When settings have faults, `run-tests`, `map-titles` and `pack export` list them, up to 20. `pack verify` and
`pack import` give the names of the files that hold faults. A refused command says what is wrong and what to do, and ends
by saying that nothing was written.

Some things only give a warning, such as an exclusion rule with no category, or a named test, list or step that nothing
uses. Version 1 gathers these warnings and does not print them.
