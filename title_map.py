"""The one entry script: python3 title_map.py <command> [options]. Standard library only, nothing to install."""
import sys

if sys.version_info < (3, 9):
    sys.stderr.write("This tool needs Python 3.9 or later, so run it with a newer Python; nothing was written.\n")
    sys.exit(2)

import csv
import os
import shutil
import tempfile
from collections import Counter

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, ROOT)

VARIABLE = "TITLE_MAP_WORKSPACE"
EXAMPLES = os.path.join(ROOT, "examples", "small_settings")
OPTIONS = {"init": ("--workspace",), "run-tests": ("--workspace",), "map-titles": ("--workspace", "--input", "--out", "--check-names")}
FLAGS = ("--check-names",)                                         # options without a value
NOT_BUILT = ("doctor", "inspect", "run", "classify", "hard-checks", "report", "approve", "snapshot", "check", "verify")
COMPARED = ("row_outcome", "function", "function_detail", "level", "scope", "further_functions", "team_status", "rule_id")
FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")
HELP = """title_map.py <command> [options]
  init           make a workspace with a copy of the example settings
    --workspace DIR  the workspace to make
  run-tests      run every line of acceptance.csv
    --workspace DIR  the workspace; without one the example settings are used
  map-titles     map the column title of a CSV file
    --workspace DIR  the workspace
    --input FILE     the CSV file to read
    --out FILE       the CSV file to write, which must not exist
    --check-names    hold back a title that may hold a name
  pack export    write the settings pack
    --workspace DIR  the workspace
    --out FILE       the pack file to write
  pack verify    check a settings pack
    --pack FILE      the pack file
    --code CODE      the code the sender gave, if you have it
    --workspace DIR  the workspace, not needed
  pack import    take in a settings pack
    --workspace DIR  the workspace
    --pack FILE      the pack file
    --code CODE      the code the sender gave
  --help         show this list
Not built in version 1: """ + ", ".join(NOT_BUILT) + """
The workspace may also be named by the environment variable """ + VARIABLE


class Refused(Exception):
    def __init__(self, wrong, todo):
        super().__init__("Refused: %s; %s. Nothing was written." % (wrong, todo))


def options(command, words):
    out = {}
    while words:
        name = words.pop(0)
        if name not in OPTIONS[command]:
            raise Refused("'%s' is not an option of %s" % (name, command), "see --help for the whole option names")
        if name in out:
            raise Refused("%s is given twice" % name, "give it once")
        if name in FLAGS:
            out[name] = True
            continue
        if not words or words[0].startswith("--") or not words[0]:
            raise Refused("%s has no value" % name, "put the value after it")
        out[name] = words.pop(0)
    return out


def within(path, root):
    """Is the path the folder root or inside it? By the files themselves, so another spelling of the name does not slip by."""
    while True:
        if os.path.exists(path) and os.path.samefile(path, root):
            return True
        up = os.path.dirname(path)
        if up == path:
            return False
        path = up


def guard(path, what):
    """Refuse a place inside the skill folder or a git working tree. Returns the full path."""
    full = os.path.realpath(path)
    if within(full, ROOT):
        raise Refused("the %s is inside the skill folder" % what, "choose a place outside it")
    at = full
    while True:
        if os.path.exists(os.path.join(at, ".git")):
            raise Refused("the %s is inside a git working tree" % what, "choose a place outside any repository")
        if os.path.dirname(at) == at:
            return full
        at = os.path.dirname(at)


def workspace(given, needed=True):
    path = given.get("--workspace") or os.environ.get(VARIABLE)
    if path:
        return guard(path, "workspace")
    if needed:
        raise Refused("no workspace is named", "give --workspace DIR or set " + VARIABLE)
    return None


def open_rows(folder, check_names=True):
    from engine import SettingsFault, open_engine
    from engine.row import Rows
    if not os.path.isdir(folder):
        raise Refused("there is no settings folder in this place", "run init first or name another workspace")
    try:
        engine = open_engine(folder)
    except SettingsFault as fault:
        for line in fault.found[:20]:
            print(line, file=sys.stderr)
        raise Refused("the settings have %d fault(s), listed above" % len(fault.found), "correct them and run again")
    return engine, Rows(engine, check_names=check_names)


def init(given):
    target = workspace(given)
    settings = os.path.join(target, "settings")
    if os.path.lexists(settings):
        raise Refused("this workspace already has a settings folder", "name a new workspace")
    if os.path.lexists(target) and not os.path.isdir(target):
        raise Refused("the workspace is a file", "name a folder")
    os.makedirs(target, exist_ok=True)
    new = tempfile.mkdtemp(prefix=".settings-", dir=target)
    try:
        for name in sorted(os.listdir(EXAMPLES)):
            if not name.startswith("."):
                shutil.copyfile(os.path.join(EXAMPLES, name), os.path.join(new, name))
        os.chmod(new, 0o755)
        os.rename(new, settings)
    finally:
        if os.path.isdir(new):
            shutil.rmtree(new)
    print("Workspace made. Its settings folder is a copy of the example settings.")
    return 0


def run_tests(given):
    from engine.teams import UnknownTeam
    place = workspace(given, needed=False)
    engine, rows = open_rows(os.path.join(place, "settings") if place else EXAMPLES)
    lines = engine.data["acceptance.csv"]
    good = cells = 0
    for line in lines:
        try:
            kind, team = engine.teams.by_name(line["team"])
        except UnknownTeam:
            print("%s: team differs" % line["case_id"])
            continue
        team = team if kind == "team" else None
        got = rows.answer(line["title"], team)
        got = dict(got, team_status=got["status"][team] if team else "")
        wrong = [c for c in COMPARED if line[c] != "*" and line[c] != got[c]]
        cells += sum(line[c] != "*" for c in COMPARED)
        for column in wrong:
            print("%s: %s differs" % (line["case_id"], column))
        good += not wrong
    print("%d lines, %d as expected, %d not, %d cells compared" % (len(lines), good, len(lines) - good, cells))
    return 0 if good == len(lines) else 1


def read_titles(path):
    if not os.path.isfile(path):
        raise Refused("the input file is not there", "check the name given to --input")
    with open(path, "rb") as f:
        if f.read(4) == b"PK\x03\x04":
            raise Refused("the input is a workbook or a zip file", "save the sheet as CSV")
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            table = list(csv.reader(f, strict=True))
    except UnicodeDecodeError:
        raise Refused("the input is not UTF-8", "save it as CSV in UTF-8")
    except csv.Error:
        raise Refused("the input is not valid CSV", "save it again from a spreadsheet as CSV")
    header = table[0] if table else []
    if header.count("title") != 1:
        raise Refused("the input needs exactly one column named title", "name one column title and separate columns with commas")
    at = header.index("title")
    # a line with nothing on it is no row, unless the file has one column: then it is a row with an empty title
    return [r[at] if at < len(r) else "" for r in table[1:] if r or len(header) == 1]


def safe(cell):
    return "'" + cell if cell.startswith(FORMULA) else cell


def map_titles(given):
    for name in ("--input", "--out"):
        if name not in given:
            raise Refused("%s is missing" % name, "give it with a file name")
    place = workspace(given)
    out = given["--out"]
    if os.path.lexists(out):
        raise Refused("the --out file exists already", "name a new file")
    out = guard(out, "--out file")
    if not os.path.isdir(os.path.dirname(out)):
        raise Refused("the folder of the --out file is not there", "make it first or name another")
    titles = read_titles(given["--input"])
    engine, rows = open_rows(os.path.join(place, "settings"), check_names="--check-names" in given)
    teams = engine.teams.order
    table, outcomes, functions, levels = [], Counter(), Counter(), Counter()
    for title in titles:
        got = rows.answer(title)
        outcomes[got["row_outcome"]] += 1
        functions[got["function"] or "(none)"] += 1
        levels[got["level"] or "(none)"] += 1
        cells = [title] + [got[k] for k in ("shown_title", "function", "function_detail", "level", "scope", "further_functions")]
        cells += [got["status"][t] for t in teams] + [got["row_outcome"], got["rule"]]
        table.append([safe(c) for c in cells])
    header = ["title", "shown_title", "function", "function_detail", "level", "scope", "further_functions"]
    header += ["status_" + t for t in teams] + ["row_outcome", "rule"]
    f = open(out, "x", encoding="utf-8", newline="")
    try:
        with f:
            sheet = csv.writer(f)
            sheet.writerow(header)
            sheet.writerows(table)
    except BaseException:
        os.remove(out)
        raise
    print("rows: %d" % len(table))
    for name, counts in (("row_outcome", outcomes), ("function", functions), ("level", levels)):
        print("by %s:" % name)
        for value, n in sorted(counts.items(), key=lambda p: (-p[1], p[0])):
            print("  %s: %d" % (value, n))
    return 0


def pack(words):
    place = None
    if "--workspace" in words[:-1]:
        place = words[words.index("--workspace") + 1]
    place = place or os.environ.get(VARIABLE)
    if place:
        place = guard(place, "workspace")
    if not os.path.isfile(os.path.join(ROOT, "engine", "pack.py")):
        raise Refused("pack is not built", "use a copy of the skill that has it")
    from engine import pack as module
    return module.run(words, place, ROOT, guard)


def main(argv):
    if not argv or "--help" in argv:
        print(HELP)
        return 0 if argv else 2
    command, words = argv[0], list(argv[1:])
    if command in NOT_BUILT:
        print("Refused: %s is not built in version 1; see --help for what is. Nothing was written." % command, file=sys.stderr)
        return 2
    if command == "pack":
        return pack(words)
    if command not in OPTIONS:
        raise Refused("'%s' is not a command" % command, "see --help for the commands")
    given = options(command, words)
    return {"init": init, "run-tests": run_tests, "map-titles": map_titles}[command](given)


def start():
    try:
        return main(sys.argv[1:])
    except Refused as refusal:
        print(refusal, file=sys.stderr)
    except OSError as error:
        print("Refused: a file or folder could not be used (%s); check the names and your rights to them. Nothing was written."
              % (error.strerror or "unknown cause"), file=sys.stderr)
    except RuntimeError as error:                                 # a pattern that ran too long
        print("Refused: %s; change that pattern in the settings. Nothing was written." % error, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(start())
