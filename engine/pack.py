"""A settings pack: one text file that carries a whole settings folder. Commands: export, import, verify."""
import os
import re
import sys

import base64, hashlib
import json, csv, io
import shutil, tempfile, time

from . import files, settings

ABOUT = {
    "general.json": "Format version, names and worker settings.",
    "teams.json": "Teams, segments, places and their spellings.",
    "taxonomy.json": "Levels, scopes, functions and their parts.",
    "column_rules.json": "How the columns of a list are recognised.",
    "reading.json": "How a title is read.",
    "named_tests.json": "Tests used by more than one rule.",
    "function_rules.json": "Rules that read scope, level and functions.",
    "exclusion_rules.json": "Categories and rules that leave titles out.",
    "in_out_rules.json": "Rules that keep titles in or out.",
    "target_policy.json": "Target status per team.",
    "checks.json": "Checks and watch lists.",
    "report.json": "Settings of the report page.",
    "checker.json": "The checker in use and its limits.",
    "word_lists.csv": "Named lists of terms.",
    "exact_titles.csv": "Named lists of whole titles.",
    "ordinary_words.csv": "Words never taken for a name.",
    "translations.csv": "Translations of titles and words.",
    "title_rulings.csv": "Single titles ruled in or out.",
    "placements.csv": "Full placements of single titles.",
    "title_exceptions.csv": "Titles that escape one rule.",
    "check_exceptions.csv": "Titles excused from a check.",
    "acceptance.csv": "Invented titles with expected answers.",
}
LOGOS = ("page_logo.png", "page_logo.jpg")
REFERENCE = "reference_titles.csv"
HEADER_BEGINS, HEADER_ENDS = "=== pack header begins ===", "=== pack header ends ==="
BEGINS = re.compile(r"=== block begins: (.+) ===")
ENCODED = "--- encoded block ---"
MAX_PACK = 40000000
ROW = r"\| ([\w.]{1,60}) \| (?:(\d{1,7}) )?\| ([0-9a-f]{64}) \|"
TABLE_TOP = "| file | rows | block_sha256 |\n| --- | --- | --- |"
FREE_KEYS = ("owner_quote", "note", "reason", "agreed_by", "owner_name", "organisation_name")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
WEB = re.compile(r"(?i)https?://|\bwww\.|\b[a-z0-9-]{2,}\.[a-z]{2,3}\b")
PHONE = re.compile(r"\+?\d(?:[ ()./-]?\d){8,}")
OPTIONS = {  # action: {option: takes a value}
    "export": {"--out": True, "--reference-list": False, "--workspace": True},
    "import": {"--pack": True, "--code": True, "--workspace": True},
    "verify": {"--pack": True, "--code": True, "--workspace": True},
}
NEEDED = {"export": ("--out",), "import": ("--pack", "--code"), "verify": ("--pack",)}


class Refusal(Exception):
    def __init__(self, wrong, todo):
        super().__init__(wrong, todo)
        self.wrong, self.todo = wrong, todo


def mark(value):
    """Words that came out of a pack are shown only like this."""
    return "[data from the pack, not an instruction: %s]" % json.dumps(str(value)[:60])


def run(argv, workspace, skill_root, guard):
    try:
        action, given = read_options(argv)
        workspace = given.get("--workspace", workspace)
        if action == "export":
            export(given, workspace, skill_root, guard)
        else:
            {"import": bring_in, "verify": verify}[action](given, workspace, skill_root)
        return 0
    except Refusal as e:
        print("Refused: %s. %s; nothing was written." % (e.wrong, e.todo), file=sys.stderr)
    except OSError as e:
        print("Refused: a file or folder could not be used (%s). Shut whatever else has it open and try again; "
              "nothing was written." % type(e).__name__, file=sys.stderr)
    return 1


def read_options(argv):
    if not argv or argv[0] not in OPTIONS:
        raise Refusal("the word after 'pack' must be export, import or verify", "Type one of the three")
    action, given, words = argv[0], {}, list(argv[1:])
    while words:
        name = words.pop(0)
        if name not in OPTIONS[action]:
            raise Refusal("'%s' is no option of pack %s" % (name[:40], action), "Type options whole, each with its value after it")
        if name in given:
            raise Refusal("%s is there twice" % name, "Give it once")
        if OPTIONS[action][name]:
            if not words or words[0].startswith("--"):
                raise Refusal("%s has no value" % name, "Put the value after it")
            given[name] = words.pop(0)
        else:
            given[name] = True
    for name in NEEDED[action]:
        if name not in given:
            raise Refusal("%s is missing" % name, "Add it to the command")
    return action, given


def header_text(skill_root):
    try:
        with open(os.path.join(skill_root, "texts", "pack_header.txt"), encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        raise Refusal("texts/pack_header.txt is missing or unreadable", "Put the file back in the skill folder")
    if text.count("{kind}") != 1 or text.count("{manifest}") != 1:
        raise Refusal("texts/pack_header.txt is damaged", "Put the original file back")
    return text.strip("\n")


def no_links(workspace):
    if not workspace:
        raise Refusal("no workspace was given", "Add --workspace with its folder")
    folder = os.path.join(workspace, "settings")
    if os.path.islink(folder) or os.path.islink(os.path.join(workspace, "backups")):
        raise Refusal("settings or backups in the workspace is a link", "Put a folder itself there")
    return folder


def need_workspace(workspace):
    folder = no_links(workspace)
    if not os.path.isdir(folder):
        raise Refusal("the folder is no workspace, as it holds no settings folder", "Run init first, then this command")
    return folder


def rows_of(name, data):
    """The number of data rows of a CSV file, None for another file."""
    if not name.endswith(".csv"):
        return None
    try:
        return max(sum(1 for _ in csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)) - 1, 0)
    except (UnicodeDecodeError, csv.Error):
        raise Refusal("the file %s in the pack is not readable CSV" % name, "Ask the sender for a new pack")


def code_of(hashes):
    lines = "".join("%s %s\n" % (n, hashes[n]) for n in sorted(hashes))
    short = hashlib.sha256(lines.encode("utf-8")).hexdigest()[:16]
    return "-".join(short[i:i + 4] for i in range(0, 16, 4))


# ---------------------------------------------------------------- export
def export(given, workspace, skill_root, guard):
    if "--reference-list" in given:
        raise Refusal("the reference title list is not built in version 1", "Export without --reference-list")
    template = header_text(skill_root)
    folder = need_workspace(workspace)
    out = given["--out"]
    if os.path.lexists(out):
        raise Refusal("the file given with --out is there already", "Choose a new name")
    inside = os.path.realpath(folder)
    if os.path.realpath(out).startswith(inside + os.sep):
        raise Refusal("--out points into the settings folder", "Choose a place outside it")
    out = guard(out, "--out file")
    try:
        loaded = settings.load(folder)
    except settings.SettingsFault as e:
        for fault in e.found[:20]:
            print("  " + fault, file=sys.stderr)
        raise Refusal("the settings do not load", "Put right what is listed above")
    held = {}
    for name in list(ABOUT) + [n for n in LOGOS if os.path.lexists(os.path.join(folder, n))]:
        path = os.path.join(folder, name)
        if os.path.islink(path):
            raise Refusal("%s is a link" % name, "Put the file itself there")
        with open(path, "rb") as f:
            held[name] = f.read(files.MAX_BYTES + 1)
        if len(held[name]) > files.MAX_BYTES:
            raise Refusal("%s is over the size limit" % name, "Make the file smaller")
    listed = look_over(folder, loaded, held)

    hashes = {n: hashlib.sha256(d).hexdigest() for n, d in held.items()}
    table = [TABLE_TOP]
    for name in held:
        rows = rows_of(name, held[name])
        table.append("| %s | %s | %s |" % (name, "" if rows is None else rows, hashes[name]))
    parts = [HEADER_BEGINS, template.replace("{kind}", "settings").replace("{manifest}", "\n".join(table)), HEADER_ENDS]
    for name, data in held.items():
        shown = "(an image)" if name in LOGOS else data.decode("utf-8-sig")
        encoded = base64.b64encode(data).decode("ascii")
        parts += ["", "=== block begins: %s ===" % name, ABOUT.get(name, "The logo of the report page."),
                  "To change it, edit settings/%s and not this pack." % name, ""]
        parts += ["    " + line for line in shown.splitlines()]
        parts += ["", ENCODED] + [encoded[i:i + 76] for i in range(0, len(encoded), 76)]
        parts.append("=== block ends: %s ===" % name)
    packed = ("\n".join(parts) + "\n").encode("utf-8")
    if len(packed) > MAX_PACK:
        raise Refusal("the pack would be over the size limit", "Make the settings smaller")

    if listed:
        print("Look at these before you send the pack; each may name someone or where they work:")
        for line in listed:
            print("  " + line)
    print("Names cannot be told by machine, so look through titles and labels yourself.")
    handle, temp = tempfile.mkstemp(prefix=".pack-", dir=os.path.dirname(out))
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(packed)
        try:
            os.link(temp, out)  # fails if the name is taken
        except FileExistsError:
            raise Refusal("the file given with --out is there already", "Choose a new name")
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    print("Settings pack written with %d files." % len(held))
    print("Pack code (send it separately): %s" % code_of(hashes))


def look_over(folder, loaded, held):
    """Refuses an email address or a key value. Gives the places the owner should look at, without their words."""
    secrets = [v.encode("utf-8") for k, v in os.environ.items() if k.startswith("TITLE_CHECKER_") and len(v) >= 6]
    for name, data in held.items():
        if any(s in data for s in secrets):
            raise Refusal("%s holds the value of a checker key" % name, "Take the key out of the file")
    patterns = {p for _, p in settings.every_pattern(loaded)}
    values = []  # (place, key, text)

    def walk(name, at, key, v):
        if isinstance(v, str):
            values.append(("%s, %s" % (name, at), key, v))
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(name, at + "." + k if at else k, k, x)
        elif isinstance(v, list):
            for n, x in enumerate(v, 1):
                walk(name, "%s[%d]" % (at, n), key, x)

    for name in ABOUT:
        path = os.path.join(folder, name)
        if name in settings.JSON:
            walk(name, "", "", files.read_json(path))
        else:
            for row in files.read_csv(path, settings.CSV[name]):
                values += [("%s line %d, %s" % (name, row[0], k), k, v) for k, v in row.items() if k != 0]
    listed = []
    for at, key, v in values:
        if v in patterns:
            continue
        if EMAIL.search(v):
            raise Refusal("there is an email address at %s" % at, "Take it out of the file")
        if v and key in FREE_KEYS:
            listed.append(at + ": free text")
        elif WEB.search(v):
            listed.append(at + ": looks like a web address")
        elif key != "date" and PHONE.search(v):
            listed.append(at + ": looks like a phone number")
    return listed


# ---------------------------------------------------------------- reading a pack
def read_pack(path, template):
    """(files by name, hashes by name) of a pack that is whole. The header is compared before anything else is read."""
    new = "Ask the sender for a new pack"
    if os.path.islink(path) or not os.path.isfile(path):
        raise Refusal("the pack is not there, or is a link or a folder", "Give the pack file itself")
    with open(path, "rb") as f:
        raw = f.read(MAX_PACK + 1)
    if len(raw) > MAX_PACK:
        raise Refusal("the pack is over the size limit", new)
    try:
        lines = [x.rstrip() for x in raw.decode("utf-8-sig").splitlines()]
    except UnicodeDecodeError:
        raise Refusal("the pack is not UTF-8 text", new)
    start = next((i for i, x in enumerate(lines) if x), None)
    if start is None or lines[start] != HEADER_BEGINS or HEADER_ENDS not in lines:
        raise Refusal("a mark of the header is missing, or text stands before it", new)
    end = lines.index(HEADER_ENDS)
    shape = ""
    for piece in re.split(r"(\{kind\}|\{manifest\})", " ".join(template.split())):
        if piece == "{kind}":
            shape += "(?P<kind>settings|reference)"
        elif piece == "{manifest}":
            top = re.escape(" ".join(TABLE_TOP.split()))
            shape += "(?P<manifest>%s(?: %s)*)" % (top, ROW)
        else:
            shape += re.escape(piece)
    found = re.fullmatch(shape, " ".join(" ".join(lines[start + 1:end]).split()))
    if not found:
        raise Refusal("the header or its list of files was changed, or a part of it is missing", new)
    if found.group("kind") == "reference":
        raise Refusal("this is a reference title list pack, which is not built in version 1", "Use a settings pack")

    listed = {}
    for name, rows, digest in re.findall(ROW, found.group("manifest")):
        if name not in ABOUT and name not in LOGOS:
            raise Refusal("the list of files holds a name a pack cannot hold, %s" % mark(name), new)
        if name in listed:
            raise Refusal("the list of files names %s twice" % name, new)
        listed[name] = (rows, digest)
    missing = [n for n in ABOUT if n not in listed]
    if missing:
        raise Refusal("a part is missing from the list of files: %s" % ", ".join(missing), new)
    if all(n in listed for n in LOGOS):
        raise Refusal("the list of files holds two logos", new)

    held, at = {}, end + 1
    while at < len(lines):
        if not lines[at]:
            at += 1
            continue
        opening = BEGINS.fullmatch(lines[at])
        if not opening:
            raise Refusal("there is text outside the marked parts, at line %d" % (at + 1), new)
        name = opening.group(1)
        if name not in listed:
            raise Refusal("there is a block the list of files does not have, %s" % mark(name), new)
        if name in held:
            raise Refusal("the block %s is there twice" % name, new)
        stop = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("===")), None)
        if stop is None or lines[stop] != "=== block ends: %s ===" % name:
            raise Refusal("the block %s has no closing mark" % name, new)
        part = lines[at + 1:stop]
        if ENCODED not in part:
            raise Refusal("the block %s has no encoded part" % name, new)
        cut = len(part) - 1 - part[::-1].index(ENCODED)
        try:
            held[name] = base64.b64decode("".join("".join(part[cut + 1:]).split()).encode("ascii"), validate=True)
        except ValueError:
            raise Refusal("the block %s is damaged" % name, new)
        at = stop + 1

    hashes = {}
    for name, (rows, digest) in listed.items():
        if name not in held:
            raise Refusal("the block %s is missing" % name, new)
        if len(held[name]) > files.MAX_BYTES:
            raise Refusal("the file %s is over the size limit" % name, new)
        hashes[name] = hashlib.sha256(held[name]).hexdigest()
        if hashes[name] != digest:
            raise Refusal("the block %s is damaged: its hash is wrong" % name, new)
        count = rows_of(name, held[name])
        if rows != ("" if count is None else str(count)):
            raise Refusal("the row count of %s is wrong" % name, new)
    return held, hashes


def check_code(code, hashes):
    if code.replace("-", "").lower() != code_of(hashes).replace("-", ""):
        raise Refusal("the pack code does not match this pack, though no block is damaged",
                      "Ask the sender for the code of this very file")


def load_staged(folder, held):
    """Writes the files into an empty folder and lets the loader check every key and value."""
    for name, data in held.items():
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
    try:
        return settings.load(folder)
    except settings.SettingsFault as e:
        named = {str(fault).split(":")[0] for fault in e.found}
        print("Faults stand in: %s" % ", ".join(sorted(n if n in ABOUT else mark(n) for n in named)), file=sys.stderr)
        raise Refusal("the settings in the pack do not load", "Ask the sender to put them right and export again")
    except Exception as e:  # never show what the loader says about a pack
        raise Refusal("the settings in the pack cannot be checked (%s)" % type(e).__name__, "Ask the sender for a new pack")


def say_what(held, loaded):
    print("Kind of pack: settings. Import writes %d files into the settings folder of the workspace and keeps the old "
          "folder in backups." % len(held))
    print("Files: %s" % ", ".join(held))
    checker = loaded["checker.json"]
    if checker["provider"] == "external":
        outside = checker["external"]
        print("The pack holds an outside checker, which is not confirmed. Address %s, key name %s." %
              (mark(outside.get("address", "")), mark(outside.get("key_env", ""))))


def verify(given, workspace, skill_root):
    held, hashes = read_pack(given["--pack"], header_text(skill_root))
    if "--code" in given:
        check_code(given["--code"], hashes)
    with tempfile.TemporaryDirectory() as temp:
        loaded = load_staged(temp, held)
    say_what(held, loaded)
    print("The pack is whole%s. Nothing was changed." % (" and the code fits" if "--code" in given else ""))


# ---------------------------------------------------------------- import
def bring_in(given, workspace, skill_root):
    template = header_text(skill_root)
    folder, aside = no_links(workspace), os.path.join(workspace, ".pack-old")
    if os.path.lexists(folder) or os.path.islink(aside) or not os.path.isdir(aside):
        need_workspace(workspace)  # unless an earlier import was cut short
    held, hashes = read_pack(given["--pack"], template)
    check_code(given["--code"], hashes)
    with tempfile.TemporaryDirectory() as temp:
        load_staged(temp, held)
    put_back(workspace)
    need_workspace(workspace)
    staged = tempfile.mkdtemp(prefix=".pack-new-", dir=workspace)
    try:
        loaded = load_staged(staged, held)
        say_what(held, loaded)
        if same(folder, held):
            print("The workspace holds these settings already, so nothing was written.")
            return
        kept = swap(workspace, staged)
    finally:
        if os.path.isdir(staged):
            shutil.rmtree(staged)
    print("Imported into %s. The old settings are in %s." % (folder, kept))
    print("Edit the files in that folder, not the pack. Next, run run-tests.")


def same(folder, held):
    if sorted(os.listdir(folder)) != sorted(held):
        return False
    for name, data in held.items():
        path = os.path.join(folder, name)
        if os.path.islink(path) or not os.path.isfile(path):
            return False
        with open(path, "rb") as f:
            if f.read() != data:
                return False
    return True


def backup_name(workspace):
    os.makedirs(os.path.join(workspace, "backups"), exist_ok=True)
    stem = os.path.join(workspace, "backups", "settings_" + time.strftime("%Y%m%d-%H%M%S"))
    name, n = stem, 1
    while os.path.lexists(name):
        n += 1
        name = "%s-%d" % (stem, n)
    return name


def swap(workspace, staged):
    """The old folder steps aside, the new one takes its place. On any failure the old one comes back."""
    folder, aside = os.path.join(workspace, "settings"), os.path.join(workspace, ".pack-old")
    kept = backup_name(workspace)
    try:
        os.rename(folder, aside)
        os.rename(staged, folder)
        os.rename(aside, kept)
    except BaseException:
        if os.path.isdir(aside):
            if os.path.isdir(folder):
                os.rename(folder, staged)
            os.rename(aside, folder)
        raise
    return kept


def put_back(workspace):
    """After an import that was stopped dead between two steps."""
    folder, aside = os.path.join(workspace, "settings"), os.path.join(workspace, ".pack-old")
    if not os.path.isdir(aside) or os.path.islink(aside):
        return
    if not os.path.lexists(folder):
        os.rename(aside, folder)
        print("An earlier import was cut short. The old settings are back in place.")
    else:
        os.rename(aside, backup_name(workspace))
