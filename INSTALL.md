# Install job-title-mapper

You need Python 3.9 or later. You need a Mac. You need Claude Code. There is nothing else to install.

## 1. Check Python

```
python3 --version
```

The number must be 3.9 or higher.

## 2. Bring the release archive

Bring the release archive to your Mac and unpack it. The folder's name must be `job-title-mapper`. That is the name of the skill. If
the folder has another name, rename it.

## 3. Put it where Claude Code keeps skills

On a Mac, Claude Code keeps your skills in the folder `.claude/skills` in your home folder. Put the whole folder there:

```
~/.claude/skills/job-title-mapper
```

Make the `skills` folder first if it does not exist. `title_map.py` must be directly inside `job-title-mapper`.

## 4. Restart and check

Restart Claude Code. Then ask it which skills it has. You should see `job-title-mapper`.

If it is not there, check the folder's name and place, and that `SKILL.md` is inside it.

## 5. Choose a workspace

The workspace holds your settings. Choose a new, private folder. It must be outside the skill folder and outside any git
working tree. In the commands below, `DIR` stands for it.

## 6. Make the workspace

Go into the skill folder, then make the workspace:

```
cd ~/.claude/skills/job-title-mapper
python3 title_map.py init --workspace "DIR"
```

## 7. Test

```
python3 title_map.py run-tests --workspace "DIR"
```

For each line that differs from the expected answers it prints the case id and the column, and then the totals. The
example settings are meant to give no line that differs. If a line differs before you have changed anything, stop and
report its `case_id`.

Next, read "How to start" and "Make it your own" in `README.md`.
