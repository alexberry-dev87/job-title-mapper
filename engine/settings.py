"""The settings files: their shape, their checks and what they refer to. The only module that knows their names.

`load` gives a dict: file name to its values, with every option filled in, plus `warnings`. Added to the values:
`covers` on everything that has `teams` (None for every team, else a frozenset of ids), and `depends` on every view.
"""
import datetime
import os
import re

from . import files, patterns
from .conditions import OPERATORS, Ctx
from .teams import Teams, spelling
from .text import MAX_INPUT, NAME_WORD, raw_key

RULE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}", re.I | re.A)
NAME_SIGNS = " &/-,.()"
REQUIRED_TEST = "assistant"        # the format fixes this id
# ids of the engine itself, refused where a setting could be taken for them
OWN_RULES, OWN_CHECKS = {"vague_in", "default_in"}, {"twins", "no_function"}
OWN_FLAGS = {"name_word", "own_value", "release_lost", "unknown_word", "title_too_long", "text_too_long"}
MAX_FAULTS, MAX_DEPTH, MAX_BLOCKS = 20, 12, 4
STATES = ("target_yes", "target_if", "target_open", "target_no")
READINGS = ("shown", "unplaced", "status", "in_out")
MODES = ("inside", "word", "stem", "equals")
IN_OUT = ("lookalikes", "cues", "never", "always", "rescue")


class SettingsFault(Exception):
    def __init__(self, found):
        self.found = list(found)
        super().__init__("\n".join(self.found[:MAX_FAULTS]))


class Faults(list):
    def add(self, at, text):
        self.append("%s: %s" % (at, text))

    def stop(self):
        if self:
            raise SettingsFault(self)


# ---------------------------------------------------------------- shapes. Each is a function (value, place, faults)
def text(high=2000, low=0):
    def go(v, at, f):
        if not isinstance(v, str):
            f.add(at, "must be text")
        elif files.CONTROL.search(v):
            f.add(at, "holds a line break or a control character")
        elif not low <= len(v) <= high:
            f.add(at, "must have %d to %d characters" % (low, high))
    return go


def number(low, high, whole=False):
    def go(v, at, f):
        if isinstance(v, bool) or not isinstance(v, int if whole else (int, float)) or not low <= v <= high:
            f.add(at, "must be %s from %s to %s" % ("a whole number" if whole else "a number", low, high))
    return go


def yes_no(v, at, f):
    if not isinstance(v, bool):
        f.add(at, "must be true or false")


def one_of(*allowed):
    def go(v, at, f):
        if not isinstance(v, str) or v not in allowed:
            f.add(at, "must be one of: " + ", ".join(allowed))
    return go


def rule_id(v, at, f):
    if not isinstance(v, str) or not RULE_ID.fullmatch(v):
        f.add(at, "must be an id of 1 to 60 letters, digits, '-' and '_'")


def name_id(v, at, f):
    if not isinstance(v, str) or not 1 <= len(v) <= 60 or not all(c.isalnum() or c in NAME_SIGNS for c in v):
        f.add(at, "must have 1 to 60 letters, digits, spaces or the signs & / - , . ( )")


def maybe(shape):
    return lambda v, at, f: None if v is None else shape(v, at, f)


def many(shape, low=0, high=100000):
    def go(v, at, f):
        if not isinstance(v, list):
            return f.add(at, "must be a list")
        if not low <= len(v) <= high:
            f.add(at, "must hold %d or more items" % low if len(v) < low else "holds more than %d items" % high)
        for n, x in enumerate(v, 1):
            mark = x.get("id", x.get("block")) if isinstance(x, dict) else None
            shape(x, "%s[%s]" % (at, mark if isinstance(mark, str) else n), f)
    return go


def table(shape, key=None):
    """An object with free keys."""
    def go(v, at, f):
        if not isinstance(v, dict):
            return f.add(at, "must be an object")
        for k, x in v.items():
            if key:
                key(k, "%s.%s" % (at, k), f)
            shape(x, "%s.%s" % (at, k), f)
    return go


def record(**keys):
    def go(v, at, f):
        if not isinstance(v, dict):
            return f.add(at, "must be an object")
        _keys(v, keys, at, f)
        for k, shape in keys.items():
            if k in v:
                shape(v[k], "%s.%s" % (at, k), f)
    return go


def _keys(v, wanted, at, f):
    for k in v:
        if k not in wanted:
            f.add(at, "does not know the key '%s'" % k)
    for k in wanted:
        if k not in v:
            f.add(at, "the key '%s' is missing" % k)


def pattern(v, at, f):
    text(patterns.MAX_PATTERN, 1)(v, at, f)


# a test: options that are left out are filled in here, in place
_OPTIONS = {"pattern": {"view": "subject"}, "terms": {"view": "subject", "groups": None}, "test": {"view": "subject"},
            "on_list": {"view": "subject", "drop_leading": None}, "every_word": {"view": "subject"},
            "part": {"view": "subject", "which": "any"}}
_VALUES = {"view": rule_id, "groups": maybe(many(rule_id, 1)), "drop_leading": maybe(rule_id), "split": rule_id,
           "which": one_of("any", "first", "last", "every"), "except": many(name_id), "in": many(text(61, 1), 1),
           "not_in": many(text(61, 1), 1), "pattern": pattern, "terms": rule_id, "on_list": rule_id, "every_word": rule_id,
           "test": rule_id, "team": many(text(80, 1), 1), "fact": one_of("function", "function_detail", "level", "scope")}


def a_test(v, at, f, depth=1):
    if not isinstance(v, dict):
        return f.add(at, "must be a test")
    found = [k for k in v if k in OPERATORS]
    if len(found) != 1:
        return f.add(at, "must have exactly one operator, it has %d" % len(found))
    if depth > MAX_DEPTH:
        return f.add(at, "tests are put inside each other more than %d deep" % MAX_DEPTH)
    operator = found[0]
    for k, d in _OPTIONS.get(operator, {}).items():
        v.setdefault(k, d)
    allowed = {operator} | set(_OPTIONS.get(operator, ()))
    if operator == "part":
        allowed.add("split")
    if operator == "fact":
        got = [k for k in ("in", "not_in") if k in v]
        if len(got) != 1:
            return f.add(at, "a fact needs either 'in' or 'not_in'")
        allowed.add(got[0])
    if operator == "found" and v["found"] == "anything":
        v.setdefault("except", [])
        allowed.add("except")
    _keys(v, allowed, at, f)
    for k in allowed & set(v):
        if k in ("all", "any"):
            many(lambda x, a, g: a_test(x, a, g, depth + 1), 1)(v[k], "%s.%s" % (at, k), f)
        elif k in ("not", "part"):
            a_test(v[k], "%s.%s" % (at, k), f, depth + 1)
        elif k == "found":
            if v[k] != "anything":
                many(name_id, 1)(v[k], at + ".found", f)
        else:
            _VALUES[k](v[k], "%s.%s" % (at, k), f)


test_or_null = maybe(a_test)

_STEP_KEYS = {"replace": {"pattern": pattern, "with": text(patterns.MAX_WITH), "spaces": yes_no, "keep_if_empty": yes_no},
              "clear": {}, "keep_own_part": {"at": pattern, "put_back": maybe(pattern), "join": text(patterns.MAX_WITH)},
              "swap_parts": {"split": rule_id}, "close_bracket": {}}


def step(v, at, f):
    do = v.get("do") if isinstance(v, dict) else None
    if not isinstance(do, str) or do not in _STEP_KEYS:
        return f.add(at, "'do' must be one of: " + ", ".join(_STEP_KEYS))
    keys = dict(_STEP_KEYS[do], id=rule_id, do=text(), when=test_or_null)
    record(**keys)(v, at, f)


_TEAMS = dict(teams=many(text(80, 1)), not_teams=many(text(80, 1)), may_be_idle=yes_no)


def rules(rule, otherwise):
    """A list of rules and blocks."""
    def item(v, at, f, depth=1):
        if not isinstance(v, dict) or "block" not in v:
            return rule(v, at, f)
        if depth > MAX_BLOCKS:
            return f.add(at, "blocks are put inside each other more than %d deep" % MAX_BLOCKS)
        record(block=rule_id, when=test_or_null, unless=test_or_null, otherwise=otherwise,
               rules=many(lambda x, a, g: item(x, a, g, depth + 1)), **_TEAMS)(v, at, f)
    return many(item)


def null(v, at, f):
    if v is not None:
        f.add(at, "must be null")


V1 = number(1, 1, whole=True)
IDS = many(rule_id)
LABEL = text(80, 1)
HEADERS = many(text(500, 1))
COLOUR = lambda v, at, f: None if isinstance(v, str) and re.fullmatch(r"#[0-9a-f]{6}", v, re.I | re.A) else f.add(at, "must be a colour written as # and six hex signs")
_DATA = dict(id=name_id, label=LABEL, description=text(300), examples=many(text(120, 1), 0, 10))
_IN_OUT_RULE = many(record(id=rule_id, label=text(), state=one_of("ruled", "pending"), when=a_test, unless=test_or_null,
                           owner_quote=text(), date=text(), note=text(), **_TEAMS))
_RESULT = dict(id=rule_id, label=text(), status=one_of(*STATES[:3]), list_note=text())

JSON = {
    "general.json": record(format_version=V1, organisation_name=text(80), owner_name=text(), offer_description=text(300),
                           approved_share_needed=number(0, 1), max_unclassified_share=number(0, 1),
                           ai_batch_size=number(1, 500, True), worker_model=text(60), reader_name=text(60),
                           master_file=text(100, 5), held_titles_file=text(100, 5)),
    "teams.json": record(format_version=V1, segments=many(record(id=rule_id, label=LABEL, aliases=many(LABEL)), 0, 50),
                         places=many(record(id=rule_id, label=LABEL, aliases=many(LABEL), within=maybe(rule_id)), 0, 500),
                         teams=many(record(id=rule_id, label=LABEL, aliases=many(LABEL), segment=maybe(rule_id),
                                           place=maybe(rule_id), based_on=maybe(rule_id)), 0, 200),
                         use_wider_place=yes_no, extra_teams=many(LABEL), unclear_names=many(LABEL)),
    "taxonomy.json": record(format_version=V1, priority_function=maybe(name_id),
                            functions=many(record(colour=COLOUR, catch_all=yes_no, function_details=many(record(**_DATA), 1), **_DATA), 2),
                            levels=many(record(**_DATA), 1), level_groups=table(many(name_id, 1), rule_id),
                            scopes=many(record(id=name_id, label=LABEL, description=text(300)), 1)),
    "column_rules.json": record(format_version=V1, identity_headers=many(pattern), never_identity_headers=many(pattern),
                                leak_check_headers=many(pattern),
                                given_name=HEADERS, family_name=HEADERS, company=HEADERS,
                                value_readers=many(record(headers=pattern, read_as=one_of("email", "web", "id", "text"))),
                                profile_hosts=many(text(200, 1)), title_headers=HEADERS, team_headers=HEADERS,
                                segment_headers=HEADERS, place_headers=HEADERS,
                                dimensions=many(record(headers=HEADERS, label=LABEL, kind=one_of("plain", "long", "size")))),
    "reading.json": record(format_version=V1, steps=many(step), short_forms=IDS,
                           readings=record(**{r: record(steps=IDS, spell_out=yes_no) for r in READINGS}),
                           views=many(record(**{"id": rule_id, "from": rule_id, "steps": IDS})),
                           lookup_key=record(spell_out=yes_no, steps=IDS),
                           splits=many(record(id=rule_id, pattern=pattern, tidy=yes_no)), list_views=table(rule_id, rule_id),
                           foreign_markers=many(pattern),
                           casing=record(upper_list=rule_id, lower_list=rule_id, fixed=many(text(80, 1))),
                           names=record(flags=many(record(id=rule_id, pattern=pattern)), row_word_min=number(1, 4, True),
                                        own_value_min=number(1, 4, True), any_value_min=number(1, 4, True),
                                        cuts=many(record(id=rule_id, words=one_of("none", "unknown", "identity"), steps=many(rule_id, 1))))),
    "named_tests.json": record(format_version=V1, tests=many(record(id=rule_id, label=text(), when=a_test))),
    "function_rules.json": record(
        format_version=V1, subject=rule_id, not_placed_when=test_or_null, vague_when=test_or_null,
        functions=many(record(id=rule_id, label=text(), when=a_test, unless=test_or_null, add=many(name_id), drop=many(name_id), stop=yes_no)),
        function_details=table(record(rules=many(record(id=rule_id, when=a_test, unless=test_or_null, function_detail=name_id)), otherwise=name_id)),
        level=record(routes=many(record(id=rule_id, when=test_or_null, read_from=maybe(rule_id), otherwise=name_id), 1),
                     ladder=many(record(id=rule_id, when=a_test, level=name_id)),
                     double_ranks=record(view=rule_id, split=rule_id, ignore_levels=many(name_id))),
        scope=record(subject=rule_id, rules=many(record(id=rule_id, when=a_test, unless=test_or_null, scope=name_id)), otherwise=name_id)),
    "exclusion_rules.json": record(
        format_version=V1, subject=rule_id, default_category=rule_id,
        categories=many(record(id=rule_id, label=text(), state=one_of("", "ruled", "pending", "status_only"), follows=text(60),
                               owner_quote=text(), date=text(), note=text()), 1),
        rules=rules(record(id=rule_id, label=text(), when=a_test, unless=test_or_null, category=text(60),
                           category_by_term=table(rule_id, rule_id), note=text(), **_TEAMS), null)),
    "in_out_rules.json": record(format_version=V1, subject=rule_id, **{k: _IN_OUT_RULE for k in IN_OUT}),
    "target_policy.json": record(format_version=V1, subject=rule_id, status_labels=record(**{s: LABEL for s in STATES}),
                                 rules=rules(record(when=a_test, unless=test_or_null, **dict(_RESULT, **_TEAMS)), maybe(record(**_RESULT)))),
    "checks.json": record(format_version=V1, **{k: many(record(id=rule_id, label=text(), when=a_test))
                                                for k in ("never_in", "always_in", "watch_lists")}),
    "report.json": record(format_version=V1, report_title=text(), group_labels=record(unidentified=LABEL, out_of_scope=LABEL),
                          display_order=many(name_id),
                          comparison_pairs=many(record(id=rule_id, label=text(), left=record(label=text(), teams=many(text(80, 1), 1)),
                                                       right=record(label=text(), teams=many(text(80, 1), 1)))),
                          size_bands=many(record(**{"label": text(), "from": number(0, 10 ** 12, True)})),
                          list_name_words=many(text()),
                          limits=record(**{k: number(0, 100000, True) for k in ("side_titles", "long_filter_values", "examples",
                                        "top_function_details", "most_frequent_titles", "list_name_length", "teams_shown")}),
                          theme=record(**{k: COLOUR for k in ("page", "text", "muted", "line", "accent", "accent_text", "heat_low",
                                                              "heat_high", "share_low", "share_high", "warning", "out_of_scope")}),
                          logo_file=maybe(text())),
    # the address, the key name and the spend limits get their own checks when the checker is built
    "checker.json": record(format_version=V1, provider=one_of("claude", "external"), external=table(lambda v, at, f: None)),
}

_T3 = ("teams", "not_teams", "may_be_idle")
CSV = {
    "word_lists.csv": ("list_id", "term_id", "group_id", "term", "mode", "note"),
    "exact_titles.csv": ("list_id", "entry_id", "title") + _T3 + ("note",),
    "ordinary_words.csv": ("word", "group_id", "note"),
    "translations.csv": ("entry_id", "kind", "language", "source", "english", "release", "marks_language", "note"),
    "title_rulings.csv": ("ruling_id", "title") + _T3 + ("decision", "state", "owner_quote", "date", "note"),
    "placements.csv": ("placement_id", "title", "function", "function_detail", "level", "scope", "further_functions",
                       "team_status", "confidence", "placed_by", "reason", "date"),
    "title_exceptions.csv": ("exception_id", "title", "rule_id") + _T3 + ("reason", "agreed_by", "date"),
    "check_exceptions.csv": ("exception_id", "title", "check_id", "spelling", "owner_quote", "date"),
    "acceptance.csv": ("case_id", "title", "team", "row_outcome", "function", "function_detail", "level", "scope",
                       "further_functions", "team_status", "rule_id"),
}
_CELLS = {   # cells with fixed values, and cells that may not be blank
    "word_lists.csv": dict(list_id=rule_id, term_id=rule_id, term=text(MAX_INPUT, 1), mode=one_of(*MODES)),
    "exact_titles.csv": dict(list_id=rule_id, entry_id=rule_id, title=text(MAX_INPUT, 1)),
    "ordinary_words.csv": dict(word=text(200, 1), group_id=rule_id),
    "translations.csv": dict(entry_id=rule_id, kind=one_of("title", "word"), language=text(20, 1), source=text(MAX_INPUT, 1),
                             english=text(MAX_INPUT, 1)),
    "title_rulings.csv": dict(ruling_id=rule_id, title=text(MAX_INPUT, 1), decision=one_of("in", "out"),
                              state=one_of("ruled", "pending", "superseded")),
    "placements.csv": dict(placement_id=rule_id, title=text(MAX_INPUT, 1), confidence=one_of("high", "medium", "low"),
                           placed_by=one_of("ai", "owner"), reason=text(2000, 1)),
    "title_exceptions.csv": dict(exception_id=rule_id, title=text(MAX_INPUT, 1), rule_id=rule_id),
    "check_exceptions.csv": dict(exception_id=rule_id, title=text(MAX_INPUT, 1), check_id=rule_id, spelling=one_of("any", "exact")),
    "acceptance.csv": dict(case_id=rule_id, title=text(MAX_INPUT, 1)),
}
_OWN_ID = {"exact_titles.csv": ("list_id", "entry_id"), "word_lists.csv": ("list_id", "term_id"), "translations.csv": ("entry_id",),
           "title_rulings.csv": ("ruling_id",), "placements.csv": ("placement_id",), "title_exceptions.csv": ("exception_id",),
           "check_exceptions.csv": ("exception_id",), "acceptance.csv": ("case_id",)}


# ---------------------------------------------------------------- loading
def load(folder, known=None):
    """Every file of a settings folder, checked. known: patterns that already passed the runaway test."""
    f, d = Faults(), {}
    names = set(os.listdir(folder))
    for n in sorted(names - set(JSON) - set(CSV) - {"page_logo.png", "page_logo.jpg"}):
        f.add(n, "is no settings file. Take it out of the folder")
    for n in list(JSON) + list(CSV):
        if n not in names:
            f.add(n, "is missing")
            continue
        try:
            d[n] = files.read_json(os.path.join(folder, n)) if n in JSON else files.read_csv(os.path.join(folder, n), CSV[n])
        except files.FileFault as e:
            for at, why in e.found:
                f.add(n + (": " + at if at else ""), why)
    f.stop()
    for n, shape in JSON.items():
        shape(d[n], n, f)
    for n, cells in _CELLS.items():
        for row in d[n]:
            for c, shape in cells.items():
                shape(row[c], "%s: line %d, %s" % (n, row[0], c), f)
    f.stop()
    d["warnings"] = []
    for part in (_check_teams, _check_ids, _check_csv, _check_references, _check_covers, _check_reach, _check_patterns):
        part(d, f, known) if part is _check_patterns else part(d, f)
        f.stop()
    return d


def _repeats(pairs, f, what="this id is there twice"):
    """pairs: [(value, place)]. Letter case is ignored."""
    seen = set()
    for v, at in pairs:
        if v.lower() in seen:
            f.add(at, "'%s': %s" % (v, what))
        seen.add(v.lower())


# ------------------------------------------------ teams
def _check_teams(d, f):
    t, at = d["teams.json"], "teams.json"
    for kind in ("segments", "places", "teams"):
        _repeats([(x["id"], at + ": " + kind) for x in t[kind]], f)
        seen = {}
        for x in t[kind]:
            for name in {spelling(n) for n in [x["id"], x["label"]] + x["aliases"]}:
                if seen.setdefault(name, x["id"]) != x["id"]:
                    f.add("%s: %s" % (at, kind), "'%s' is a spelling of both '%s' and '%s'" % (name, seen[name], x["id"]))
        t["_" + kind] = seen
    ids = {k: {x["id"] for x in t[k]} for k in ("segments", "places", "teams")}
    for x, key, kind in [(p, "within", "places") for p in t["places"]] + [
            (x, k, n) for x in t["teams"] for k, n in (("segment", "segments"), ("place", "places"), ("based_on", "teams"))]:
        if x[key] is not None and x[key] not in ids[kind]:
            f.add("%s: %s.%s" % (at, x["id"], key), "there is no '%s' in %s" % (x[key], kind))
    if f:
        return
    teams = Teams(t)
    for key, i in teams.loops():
        f.add("%s: %s.%s" % (at, i, key), "leads back to itself")
    unclear = {spelling(n) for n in t["unclear_names"]}
    for n in unclear & set(t["_teams"]):
        f.add(at + ": unclear_names", "'%s' is also a spelling of a team" % n)
    for n in t["extra_teams"]:
        k = spelling(n)
        if k in unclear or any(" %s " % s in " %s " % k for s in t["_teams"]):
            f.add(at + ": extra_teams", "'%s' is an unclear name, or holds the spelling of a team" % n)
    _repeats([(spelling(n), at + ": extra_teams") for n in t["extra_teams"]], f, "is there twice")
    rows, pairs = {x["id"]: x for x in t["teams"]}, {}
    for x in t["teams"]:
        if x["segment"] and x["place"] and pairs.setdefault((x["segment"], x["place"]), x["id"]) != x["id"]:
            d["warnings"].append("%s: '%s' and '%s' have the same segment and place" % (at, pairs[x["segment"], x["place"]], x["id"]))
        if x["based_on"] and rows[x["based_on"]]["segment"] != x["segment"]:
            d["warnings"].append("%s: '%s' is based on a team with another segment" % (at, x["id"]))
    for k in ("_segments", "_places", "_teams"):
        del t[k]


# ------------------------------------------------ ids
def every_rule(d):
    """(file, kind, row, the block it stands in or None) for every rule, block and result of the rule files."""
    def deep(n, kind, rows, inside=None):
        for r in rows:
            yield n, kind, r, inside
            if "block" in r:
                for x in deep(n, kind, r["rules"], r):
                    yield x
                if r["otherwise"]:
                    yield n, "result", r["otherwise"], r

    fr = d["function_rules.json"]
    lists = [("function_rules.json", "functions", fr["functions"]), ("function_rules.json", "level", fr["level"]["routes"]),
             ("function_rules.json", "level", fr["level"]["ladder"]), ("function_rules.json", "scope", fr["scope"]["rules"])]
    lists += [("function_rules.json", "details", v["rules"]) for v in fr["function_details"].values()]
    lists += [("exclusion_rules.json", "exclusions", d["exclusion_rules.json"]["rules"]),
              ("target_policy.json", "targets", d["target_policy.json"]["rules"])]
    lists += [("in_out_rules.json", "in_out", d["in_out_rules.json"][k]) for k in IN_OUT]
    for n, kind, rows in lists:
        for x in deep(n, kind, rows):
            yield x


def _id(r):
    return r.get("block", r.get("id"))


def _check_ids(d, f):
    r, x = d["reading.json"], d["taxonomy.json"]
    # one column of the results holds the ids of rules, blocks, rulings and placements, so they share one space
    one_space = [(_id(row), n) for n, _, row, _ in every_rule(d)] + [(row[k], "%s: line %d" % (n, row[0])) for n, k in
              (("title_rulings.csv", "ruling_id"), ("placements.csv", "placement_id")) for row in d[n]]
    checks = [(c["id"], "checks.json") for k in ("never_in", "always_in", "watch_lists") for c in d["checks.json"][k]]
    flags = [(x["id"], "reading.json: flags") for x in r["names"]["flags"]]
    for pairs, own in ((one_space, OWN_RULES), (checks, OWN_CHECKS), (flags, OWN_FLAGS)):
        _repeats(pairs, f)
        for i, at in pairs:
            if i.lower() in own:
                f.add(at, "the id '%s' is kept for the engine" % i)
    for rows, at in ((r["steps"], "reading.json: steps"), (r["views"], "reading.json: views"), (r["splits"], "reading.json: splits"),
                     (r["names"]["cuts"], "reading.json: cuts"),
                     (d["named_tests.json"]["tests"], "named_tests.json"), (d["exclusion_rules.json"]["categories"], "exclusion_rules.json: categories"),
                     (x["functions"], "taxonomy.json: functions"), (x["levels"], "taxonomy.json: levels"), (x["scopes"], "taxonomy.json: scopes"),
                     (d["report.json"]["comparison_pairs"], "report.json: comparison_pairs")):
        _repeats([(row["id"], at) for row in rows], f)
    for fn in x["functions"]:
        _repeats([(s["id"], "taxonomy.json: " + fn["id"]) for s in fn["function_details"]], f)
    for n, cols in _OWN_ID.items():
        _repeats([(" / ".join(row[c] for c in cols), "%s: line %d" % (n, row[0])) for row in d[n]], f)
    if sum(fn["catch_all"] for fn in x["functions"]) != 1:
        f.add("taxonomy.json: functions", "exactly one function has catch_all true")
    if x["priority_function"] not in (None, x["functions"][0]["id"]):
        f.add("taxonomy.json: priority_function", "must be the first of the functions")
    if x["priority_function"] is None and (d["in_out_rules.json"]["lookalikes"] or d["in_out_rules.json"]["cues"]):
        f.add("in_out_rules.json", "lookalikes and cues must be empty while there is no priority function")
    if REQUIRED_TEST not in {t["id"] for t in d["named_tests.json"]["tests"]}:
        f.add("named_tests.json", "the test '%s' is required" % REQUIRED_TEST)
    for v in ("settled", "flat", "own"):
        if v not in {w["id"] for w in r["views"]}:
            f.add("reading.json: views", "the view '%s' is required" % v)
    for v in r["views"]:
        if v["id"] in ("text", "subject"):
            f.add("reading.json: views", "'%s' is built in" % v["id"])


# ------------------------------------------------ CSV files
def _date(v, at, f, needed=False):
    if not v and not needed:
        return
    try:
        if datetime.datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d") != v or v > datetime.date.today().isoformat():
            f.add(at, "'%s' is no date up to today" % v)
    except ValueError:
        f.add(at, "'%s' is no date such as 2026-01-15" % v)


def _check_csv(d, f):
    for n in CSV:
        for row in d[n]:
            at = "%s: line %d" % (n, row[0])
            if "teams" in row:
                for k in ("teams", "not_teams"):
                    row[k] = row[k].split("|") if row[k] else []
                    if "" in [e.strip() for e in row[k]]:
                        f.add(at, k + " holds an empty entry")
                if row["may_be_idle"] not in ("", "yes"):
                    f.add(at, "may_be_idle must be yes or empty")
                row["may_be_idle"] = row["may_be_idle"] == "yes"
            if "date" in row:
                _date(row["date"], at, f)
    seen, last = set(), None
    for row in d["word_lists.csv"]:
        at = "word_lists.csv: line %d" % row[0]
        if row["list_id"] != last and row["list_id"] in {i for i, _, _ in seen}:
            f.add(at, "the rows of the list '%s' must stand together" % row["list_id"])
        last, key = row["list_id"], (row["list_id"], raw_key(row["term"]), row["mode"])
        if key in seen:
            f.add(at, "the same term and mode are there twice in this list")
        seen.add(key)
        if row["group_id"]:
            rule_id(row["group_id"], at + ", group_id", f)
        if row["list_id"] == "leak_explained" and not row["note"]:
            f.add(at, "this list needs a note")
    for row in d["ordinary_words.csv"]:
        if not NAME_WORD.fullmatch(raw_key(row["word"])):
            f.add("ordinary_words.csv: line %d" % row[0], "must be one word of letters, with hyphens only between letters")
    _repeats([(raw_key(r["word"]), "ordinary_words.csv: line %d" % r[0]) for r in d["ordinary_words.csv"]], f, "is there twice")
    for row in d["translations.csv"]:
        at, title = "translations.csv: line %d" % row[0], row["kind"] == "title"
        if row["release"] not in (("", "always", "unchanged") if title else ("",)):
            f.add(at, "release is always, unchanged or empty for a title, and empty for a word")
        if row["marks_language"] not in (("",) if title else ("yes", "no")):
            f.add(at, "marks_language is empty for a title, and yes or no for a word")
    _repeats([(r["kind"] + " " + raw_key(r["source"]), "translations.csv: line %d" % r[0]) for r in d["translations.csv"]], f, "is there twice")
    for row in d["title_rulings.csv"]:
        if row["decision"] == "in" and row["state"] == "pending":
            f.add("title_rulings.csv: line %d" % row[0], "a ruling that keeps a title in may not be pending")


# ------------------------------------------------ references
def tests_in(test):
    """The test and every test inside it."""
    yield test
    for k in ("all", "any"):
        for t in test.get(k, ()):
            for x in tests_in(t):
                yield x
    for k in ("not", "part"):
        if k in test:
            for x in tests_in(test[k]):
                yield x


def every_test(d):
    """(place, kind, which key, test, row) for every test that stands in a file."""
    for s in d["reading.json"]["steps"]:
        if s["when"]:
            yield "reading.json: " + s["id"], "step", "when", s["when"], s
    for t in d["named_tests.json"]["tests"]:
        yield "named_tests.json: " + t["id"], "named", "when", t["when"], t
    fr = d["function_rules.json"]
    for k in ("not_placed_when", "vague_when"):
        if fr[k]:
            yield "function_rules.json: " + k, "scope", "when", fr[k], fr
    for n, kind, r, _ in every_rule(d):
        for k in ("when", "unless"):
            if r.get(k):
                yield "%s: %s" % (n, _id(r)), kind, k, r[k], r
    for k in ("never_in", "always_in", "watch_lists"):
        for c in d["checks.json"][k]:
            yield "checks.json: " + c["id"], "checks", "when", c["when"], c


def _check_references(d, f):
    r, x, fr, ex = d["reading.json"], d["taxonomy.json"], d["function_rules.json"], d["exclusion_rules.json"]
    known = {"view": {"text", "subject"} | {v["id"] for v in r["views"]}, "step": {s["id"] for s in r["steps"]},
             "split": {s["id"] for s in r["splits"]}, "test": {t["id"] for t in d["named_tests.json"]["tests"]},
             "word list": {w["list_id"] for w in d["word_lists.csv"]}, "exact list": {w["list_id"] for w in d["exact_titles.csv"]},
             "function": {a["id"] for a in x["functions"]}, "level": {a["id"] for a in x["levels"]}, "scope": {a["id"] for a in x["scopes"]},
             "sub-function": {b["id"] for a in x["functions"] for b in a["function_details"]}, "level group": set(x["level_groups"]),
             "category": {c["id"] for c in ex["categories"]}, "check": {c["id"] for k in ("never_in", "always_in") for c in d["checks.json"][k]},
             "rule": {_id(a) for _, kind, a, _ in every_rule(d) if kind in ("exclusions", "targets", "in_out") and "block" not in a}}
    used = set()

    def need(kind, ids, at):
        for i in ids:
            used.add((kind, i))
            if i not in known[kind]:
                f.add(at, "there is no %s '%s'" % (kind, i))

    for v in r["views"]:
        need("view", [v["from"]], "reading.json: " + v["id"])
        need("step", v["steps"], "reading.json: " + v["id"])
    need("step", r["short_forms"] + r["lookup_key"]["steps"], "reading.json")
    for k in READINGS:
        need("step", r["readings"][k]["steps"], "reading.json: readings." + k)
    plain = {i for v in r["views"] for i in v["steps"]} | {i for k in READINGS for i in r["readings"][k]["steps"]} | set(r["lookup_key"]["steps"])
    for i in set(r["short_forms"]) & plain:
        f.add("reading.json: short_forms", "'%s' may not also stand in the steps of a view, a reading or lookup_key" % i)
    with_words = set()
    for c in r["names"]["cuts"]:
        need("step", c["steps"], "reading.json: " + c["id"])
        if c["words"] != "none":
            with_words |= set(c["steps"])
        else:
            plain |= set(c["steps"])
    for s in r["steps"]:
        at = "reading.json: " + s["id"]
        if "split" in s:
            need("split", [s["split"]], at)
        slot = patterns.SLOT in s.get("pattern", "")
        if slot and (s["id"] in plain or s["id"] in r["short_forms"] or s["id"] not in with_words):
            f.add(at, "%s may stand only in a step of a group of cuts that finds words" % patterns.SLOT)
    for i in r["short_forms"]:
        if next(s for s in r["steps"] if s["id"] == i)["do"] != "replace":
            f.add("reading.json: short_forms", "'%s' is no replace step" % i)
    for i, v in r["list_views"].items():
        need("view", [v], "reading.json: list_views")
        need("exact list", [i], "reading.json: list_views")
        if i in ("released", "forbidden_in_report"):
            f.add("reading.json: list_views", "'%s' is compared as typed and has no view" % i)
    need("word list", [r["casing"]["upper_list"], r["casing"]["lower_list"]], "reading.json: casing")

    for at, _, _, whole, _ in every_test(d):
        for t in tests_in(whole):
            if "view" in t:
                need("view", [t["view"]], at)
            if "split" in t:
                need("split", [t["split"]], at)
            if "test" in t:
                need("test", [t["test"]], at)
            if "on_list" in t:
                need("exact list", [t["on_list"]], at)
                need("word list", [t["drop_leading"]] if t["drop_leading"] else [], at)
            for k in ("terms", "every_word"):
                if k in t:
                    need("word list", [t[k]], at)
            if t.get("groups"):
                have = {w["group_id"] for w in d["word_lists.csv"] if w["list_id"] == t["terms"]}
                for g in set(t["groups"]) - have:
                    f.add(at, "the list '%s' has no group '%s'" % (t["terms"], g))
            if "fact" in t:
                ids = t.get("in", t.get("not_in"))
                groups = [i[1:] for i in ids if i.startswith("@")]
                if groups and t["fact"] != "level":
                    f.add(at, "only a level can be named by its group")
                need("level group", groups, at)
                need({"function_detail": "sub-function"}.get(t["fact"], t["fact"]), [i for i in ids if not i.startswith("@")], at)
            if "found" in t:
                need("function", t["except"] if t["found"] == "anything" else t["found"], at)

    need("view", [fr["subject"], fr["scope"]["subject"], fr["level"]["double_ranks"]["view"]], "function_rules.json")
    need("split", [fr["level"]["double_ranks"]["split"]], "function_rules.json: double_ranks")
    need("level", fr["level"]["double_ranks"]["ignore_levels"], "function_rules.json: double_ranks")
    for g, ids in x["level_groups"].items():
        need("level", ids, "taxonomy.json: level_groups." + g)
    for a in fr["level"]["routes"]:
        need("level", [a["otherwise"]], "function_rules.json: " + a["id"])
        need("view", [a["read_from"]] if a["read_from"] else [], "function_rules.json: " + a["id"])
    if fr["level"]["routes"][-1]["when"] is not None:
        f.add("function_rules.json: level.routes", "'when' of the last route must be null")
    need("level", [a["level"] for a in fr["level"]["ladder"]], "function_rules.json: ladder")
    need("scope", [a["scope"] for a in fr["scope"]["rules"]] + [fr["scope"]["otherwise"]], "function_rules.json: scope")
    for a in fr["functions"]:
        need("function", a["add"] + a["drop"], "function_rules.json: " + a["id"])
    parts = {a["id"]: {b["id"] for b in a["function_details"]} for a in x["functions"]}
    if set(fr["function_details"]) != set(parts):
        f.add("function_rules.json: function_details", "must have one entry for each function of the taxonomy, and no other")
    for k, v in fr["function_details"].items():
        for i in [a["function_detail"] for a in v["rules"]] + [v["otherwise"]]:
            if i not in parts.get(k, ()):
                f.add("function_rules.json: function_details." + k, "the function has no sub-function '%s'" % i)

    for n in ("exclusion_rules.json", "in_out_rules.json", "target_policy.json"):
        need("view", [d[n]["subject"]], n + ": subject")
    states = {c["id"]: c for c in ex["categories"]}
    if ex["default_category"] not in states or states[ex["default_category"]]["state"] not in ("ruled", "pending"):
        f.add("exclusion_rules.json: default_category", "must name a category with state ruled or pending")
    for c in ex["categories"]:
        at = "exclusion_rules.json: " + c["id"]
        _date(c["date"], at, f)
        if c["follows"]:
            if c["follows"] != ex["default_category"] or c["id"] == c["follows"]:
                f.add(at, "'follows' can only name the default category, and the default follows nothing")
            if c["state"] or c["owner_quote"] or c["date"]:
                f.add(at, "a category that follows has a blank state, owner_quote and date")
        elif not c["state"]:
            f.add(at, "needs a state, or must follow the default")
        if c["state"] == "status_only" and not d["teams.json"]["teams"]:
            d["warnings"].append(at + ": status_only does nothing while there are no teams")
    for n, kind, a, _ in every_rule(d):
        at = "%s: %s" % (n, _id(a))
        if kind == "in_out":
            _date(a["date"], at, f)
        if kind != "exclusions" or "block" in a:
            continue
        need("category", [a["category"]] if a["category"] else [], at)
        if not a["category"]:
            d["warnings"].append(at + ": has no category, so it takes the default")
        if a["category_by_term"]:
            need("category", a["category_by_term"].values(), at)
            lists = [t["terms"] for t in tests_in(a["when"]) if "terms" in t]
            under = [x2 for t in tests_in(a["when"]) if "not" in t for x2 in tests_in(t["not"]) if "terms" in x2]
            if len(lists) != 1 or under:
                f.add(at, "category_by_term needs exactly one test on a word list in 'when', not under 'not'")
            else:
                for i in set(a["category_by_term"]) - {w["term_id"] for w in d["word_lists.csv"] if w["list_id"] == lists[0]}:
                    f.add(at, "the list '%s' has no term '%s'" % (lists[0], i))
    for k in ("lookalikes", "cues", "always", "rescue"):
        for a in d["in_out_rules.json"][k]:
            if a["state"] == "pending":
                f.add("in_out_rules.json: " + a["id"], "only a rule in 'never' may be pending")
    if d["target_policy.json"]["rules"] and not d["teams.json"]["teams"]:
        f.add("target_policy.json: rules", "must be empty while there are no teams")
    labels = list(d["target_policy.json"]["status_labels"].values())
    if len(set(labels)) != len(labels):
        f.add("target_policy.json: status_labels", "no two labels may be the same")
    if sorted(d["report.json"]["display_order"]) != sorted(parts):
        f.add("report.json: display_order", "must name every function once")
    for row in d["title_exceptions.csv"]:
        need("rule", [row["rule_id"]], "title_exceptions.csv: line %d" % row[0])
    for row in d["check_exceptions.csv"]:
        need("check", [row["check_id"]], "check_exceptions.csv: line %d" % row[0])
    for row in d["placements.csv"]:
        at = "placements.csv: line %d" % row[0]
        more = row["further_functions"].split(";") if row["further_functions"] else []
        need("function", [row["function"]] + more, at)
        need("level", [row["level"]], at)
        need("scope", [row["scope"]], at)
        if row["function_detail"] not in parts.get(row["function"], ()):
            f.add(at, "the sub-function does not belong to the function")
        if len(set(more)) != len(more) or row["function"] in more:
            f.add(at, "further_functions holds a repeat or the main function")
        for pair in row["team_status"].split("|") if row["team_status"] else []:
            team, _, state = pair.partition("=")
            if team not in {t["id"] for t in d["teams.json"]["teams"]} or state not in STATES:
                f.add(at, "team_status holds pairs such as team=target_yes")
    if any(a["read_as"] == "web" for a in d["column_rules.json"]["value_readers"]) and not d["column_rules.json"]["profile_hosts"]:
        f.add("column_rules.json: profile_hosts", "may not be empty while there is a web reader")
    if not d["column_rules.json"]["leak_check_headers"]:
        d["warnings"].append("column_rules.json: leak_check_headers is empty")
    if d["general.json"]["approved_share_needed"] < 0.5:
        d["warnings"].append("general.json: approved_share_needed is below 0.5")
    if not d["general.json"]["owner_name"]:
        d["warnings"].append("general.json: owner_name is blank, so nothing can be approved")
    used |= {("test", REQUIRED_TEST)} | {("view", v) for v in ("settled", "flat", "own")} | {
        ("word list", "leak_explained"), ("exact list", "released"), ("exact list", "forbidden_in_report")}
    for kind in ("test", "view", "step", "split", "word list", "exact list"):
        for i in sorted(known[kind] - {b for a, b in used if a == kind} - {"text", "subject"}):
            d["warnings"].append("the %s '%s' is not used" % (kind, i))
    _circles(d, f)


def _circles(d, f):
    """A view or a named test that leads back to itself, through anything it reads."""
    r = d["reading.json"]
    steps, views = {s["id"]: s for s in r["steps"]}, {v["id"]: v for v in r["views"]}
    named = {t["id"]: t["when"] for t in d["named_tests.json"]["tests"]}

    def of_test(test):
        for t in tests_in(test):
            if t.get("view") in views:
                yield ("view", t["view"])
            if "test" in t:
                yield ("test", t["test"])

    def next_to(node):
        if node[0] == "test":
            return list(of_test(named[node[1]]))
        v = views[node[1]]
        out = [("view", v["from"])] if v["from"] in views else []
        return out + [n for i in v["steps"] if steps[i]["when"] for n in of_test(steps[i]["when"])]

    done, path = set(), []

    def walk(node):
        if node in path:
            f.add("reading.json" if node[0] == "view" else "named_tests.json", "the %s '%s' leads back to itself" % node)
        elif node not in done:
            path.append(node)
            for n in next_to(node):
                walk(n)
            done.add(path.pop())

    for node in [("view", v) for v in views] + [("test", t) for t in named]:
        walk(node)


# ------------------------------------------------ which teams a rule or a row covers
def _check_covers(d, f):
    teams = Teams(d["teams.json"])

    def cover(row, at, inside=None):
        try:
            got = teams.covers(row["teams"], row["not_teams"])
        except ValueError as e:
            f.add(at, str(e))
            got = None
        if inside is not None:
            got = inside if got is None else got & inside
        if inside is not None and not inside:
            pass                         # the block itself is idle, and is the one that is listed
        elif got is not None and not got:
            if row["may_be_idle"]:
                d["warnings"].append(at + ": covers no team, so it is never tried")
            else:
                f.add(at, "covers no team. Change its teams, or set may_be_idle")
        row["covers"] = got

    blocks = {}
    for n, kind, r, inside in every_rule(d):
        if kind == "result" or "teams" not in r:
            continue
        cover(r, "%s: %s" % (n, _id(r)), blocks[id(inside)] if inside else None)
        blocks[id(r)] = r["covers"]
    for n in ("exact_titles.csv", "title_rulings.csv", "title_exceptions.csv"):
        for row in d[n]:
            cover(row, "%s: line %d" % (n, row[0]))
            if n == "exact_titles.csv" and row["list_id"] in ("released", "forbidden_in_report") and (
                    row["teams"] or row["not_teams"] or row["may_be_idle"]):
                f.add("%s: line %d" % (n, row[0]), "the team cells of this list must be blank")
    for at, _, _, whole, _ in every_test(d):
        for t in tests_in(whole):
            if "team" in t:
                try:
                    teams.named(t["team"])
                except ValueError as e:
                    f.add(at, str(e))
    for p in d["report.json"]["comparison_pairs"]:
        sides = []
        for k in ("left", "right"):
            got = [teams.named_by(e) for e in p[k]["teams"]]
            if not all(got):
                f.add("report.json: " + p["id"], "'%s' names no team" % p[k]["teams"][[bool(g) for g in got].index(False)])
            sides.append(set().union(*[g for g in got if g]))
        if sides[0] & sides[1]:
            f.add("report.json: " + p["id"], "a team stands on both sides")


# ------------------------------------------------ what each place may read
_MAY_READ = {"level": set(), "scope": {"level"}, "functions": {"found", "level"}, "details": {"function", "level"},
             "exclusions": {"level", "scope", "team"}, "in_out": {"level", "scope"},
             "targets": {"level", "scope", "function", "function_detail", "team"}}
_WORDS = {"team": "a team test, or a view or list that depends on the team", "level": "the level", "found": "the functions found so far"}
_FOR_CHECKS = {"pattern", "terms", "on_list", "all", "any", "not"}


class _Reach:
    """What a test or a view depends on: team, level, scope, function, function_detail, found; and text, if it reads
    a view that starts from the text of the reading. A view that depends on the level adds `view:level`."""

    def __init__(self, d):
        r = d["reading.json"]
        self.steps, self.views = {s["id"]: s for s in r["steps"]}, {v["id"]: v for v in r["views"]}
        self.named = {t["id"]: t["when"] for t in d["named_tests.json"]["tests"]}
        self.team_lists = {x["list_id"] for x in d["exact_titles.csv"] if x["teams"] or x["not_teams"]}
        self.kept = {}

    def view(self, name):
        if name == "subject":
            return {"subject"}
        if name == "text":
            return {"text"}
        if name not in self.kept:
            v = self.views[name]
            out = set(self.view(v["from"]))
            for i in v["steps"]:
                if self.steps[i]["when"]:
                    out |= self.test(self.steps[i]["when"]) - {"subject"}
            self.kept[name] = out | ({"view:level"} if "level" in out else set())
        return self.kept[name]

    def test(self, test):
        out = set()
        for t in tests_in(test):
            out |= self.view(t["view"]) if "view" in t else set()
            if "team" in t or t.get("on_list") in self.team_lists:
                out.add("team")
            if "fact" in t:
                out.add(t["fact"])
            if "found" in t:
                out.add("found")
            if "test" in t:
                out |= self.test(self.named[t["test"]])
        return out


def _check_reach(d, f):
    r, reach = d["reading.json"], _Reach(d)
    for s in r["steps"]:
        _check_step(s, reach, f)
    f.stop()
    for v in r["views"]:
        v["depends"] = reach.view(v["id"])
        if v["id"] in ("settled", "flat", "own") and v["depends"] & {"team", "level"}:
            f.add("reading.json: " + v["id"], "this view may not depend on the team or the level")
    before = set(r["short_forms"]) | set(r["lookup_key"]["steps"]) | {i for k in READINGS for i in r["readings"][k]["steps"]}
    before |= {i for c in r["names"]["cuts"] for i in c["steps"]}
    for i in sorted(before):
        when = reach.steps[i]["when"]
        got = reach.test(when) if when else set()
        if got & {"team", "level", "text"}:
            f.add("reading.json: " + i, "it runs before the reading is ready, so its 'when' may read only views that start from "
                                        "'subject', and neither the team nor the level")
    fr = d["function_rules.json"]
    fixed = [("reading.json: list_views." + k, v) for k, v in r["list_views"].items()] + [
        ("function_rules.json", v) for v in [fr["subject"], fr["scope"]["subject"], fr["level"]["double_ranks"]["view"]]
        + [a["read_from"] for a in fr["level"]["routes"] if a["read_from"]]] + [("in_out_rules.json: subject", d["in_out_rules.json"]["subject"])]
    for at, v in fixed:
        if reach.view(v) & {"team", "level"}:
            f.add(at, "the view '%s' depends on the team or the level, so only exclusion rules and target policy may read it" % v)
    for at, kind, key, test, row in every_test(d):
        if kind in ("step", "named"):
            continue
        if kind == "checks":
            if {k for t in tests_in(test) for k in t if k in OPERATORS} - _FOR_CHECKS:
                f.add(at, "a check may use only: " + ", ".join(sorted(_FOR_CHECKS)))
            if "team" in reach.test(test) or any(t.get("view", "subject") != "subject" for t in tests_in(test)):
                f.add(at, "a check reads the displayed title only, and no team")
            continue
        may = set(_MAY_READ[kind])
        if kind in ("exclusions", "targets"):
            may.add("view:level")
            if key == "unless":
                may.discard("team")
        got = reach.test(test) - {"subject", "text"}
        for x in sorted(got - may):
            f.add("%s.%s" % (at, key), "may not read " + _WORDS.get(x, "a view that depends on the level" if x == "view:level" else "the " + x))
        if any("not" in t and "team" in {k for x in tests_in(t["not"]) for k in x} for t in tests_in(test)):
            d["warnings"].append(at + ": a team test under 'not'. not_teams on the rule says the same")


def _check_step(s, reach, f):
    """The two exceptions for a step: a team test in replace and clear, and the level in one shape in replace."""
    if not s["when"]:
        return
    at, inside = "reading.json: " + s["id"], list(tests_in(s["when"]))
    for t in inside:
        if "found" in t or "fact" in t and t["fact"] != "level":
            f.add(at, "a step may read no fact but the level")
        if "test" in t and reach.test(reach.named[t["test"]]) - {"subject", "text"}:
            f.add(at, "the named test '%s' may read only text here" % t["test"])
    if s["do"] not in ("replace", "clear") and any("team" in t or t.get("on_list") in reach.team_lists for t in inside):
        f.add(at, "only replace and clear steps may ask for the team")
    level = [t for t in inside if t.get("fact") == "level"]
    if level:
        beside = [t for t in s["when"].get("all", ()) if t.get("fact") == "level"]
        s["others"] = [t for t in s["when"].get("all", ()) if not reach.test(t) - {"subject", "text"}]
        if s["do"] != "replace" or len(level) != 1 or len(beside) != 1 or not s["others"]:
            f.add(at, "the level may stand only in a replace step, once, directly in an 'all', beside a text test")


# ------------------------------------------------ patterns
def every_pattern(d):
    """(place, pattern) for every pattern of the settings."""
    r, c = d["reading.json"], d["column_rules.json"]
    for s in r["steps"]:
        for k in ("pattern", "at", "put_back"):
            if s.get(k):
                yield "reading.json: %s.%s" % (s["id"], k), s[k]
    for s in r["splits"] + r["names"]["flags"]:
        yield "reading.json: " + s["id"], s["pattern"]
    for k, rows in (("reading.json: foreign_markers", r["foreign_markers"]), ("column_rules.json: identity_headers", c["identity_headers"]),
                    ("column_rules.json: leak_check_headers", c["leak_check_headers"]),
                    ("column_rules.json: never_identity_headers", c["never_identity_headers"]),
                    ("column_rules.json: value_readers", [v["headers"] for v in c["value_readers"]])):
        for n, p in enumerate(rows, 1):
            yield "%s[%d]" % (k, n), p
    for at, _, key, test, _ in every_test(d):
        for t in tests_in(test):
            if "pattern" in t:
                yield "%s.%s" % (at, key), t["pattern"]


def _check_patterns(d, f, known):
    groups, good = {}, []
    for at, p in every_pattern(d):
        if patterns.SLOT in p and not at.startswith("reading.json: ") or p.count("{{") != p.count(patterns.SLOT):
            f.add(at, "%s may stand only in a step of a group of cuts that finds words" % patterns.SLOT)
            continue
        try:
            groups[p] = patterns.check(p).groups
            good.append((at, patterns.fill(p, patterns.SAMPLE_WORDS)))
        except patterns.PatternFault as e:
            f.add(at, "the pattern " + str(e))
    for s in d["reading.json"]["steps"]:
        at = "reading.json: " + s["id"]
        if "with" in s:
            marks = re.findall(r"\\(.?)", s["with"])
            if any(m not in tuple("123456789") for m in marks):
                f.add(at, "after a \\ in 'with' only the digits 1 to 9 may stand")
            elif marks and s["pattern"] in groups and max(map(int, marks)) > groups[s["pattern"]]:
                f.add(at, "'with' uses a group that the pattern does not have")
        for k in ("at", "put_back"):
            if s.get(k) and groups.get(s[k]) == 0:
                f.add(at, "'%s' needs a group" % k)
    f.stop()
    spent = patterns.runaway_test([p for _, p in good], known)
    for at, p in good:
        if spent[p] is None:
            f.add(at, "the pattern needs more than %d seconds on the test texts" % patterns.SECONDS)
    d["pattern_seconds"] = max([s for s in spent.values() if s] or [0])


# ---------------------------------------------------------------- checks that need the engine
def check_with_engine(e):
    """Keys of stored titles, words of lists, and steps that must be false for an empty text."""
    d, f = e.data, Faults()
    lists = {}
    for row in d["word_lists.csv"]:
        term = e.texts.settle(row["term"])
        at = "word_lists.csv: line %d" % row[0]
        if not term:
            f.add(at, "nothing is left of the term after the steps of 'settled'")
        lists.setdefault(row["list_id"], []).append((term, row["mode"], at))
    for rows in lists.values():
        for n, (term, mode, at) in enumerate(rows):
            if any(m == "inside" and t in term or t == term and m == mode for t, m, _ in rows[:n]):
                d["warnings"].append(at + ": an earlier term of the list is always found first")
    for at, _, _, whole, _ in every_test(d):
        for t in tests_in(whole):
            if "every_word" in t:
                for term, _, where in lists[t["every_word"]]:
                    if not term.isalpha():
                        f.add(where, "is used by 'every_word', so it must be one word of letters")
    for s in d["reading.json"]["steps"]:
        if "others" in s and all(e.conditions.compile(t, "reading.json: " + s["id"])(Ctx(e, ""), "") for t in s.pop("others")):
            f.add("reading.json: " + s["id"], "beside the level it needs a text test that is false for an empty text")

    def key(row, at):
        k = e.texts.lookup_key(row["title"])
        if not k:
            f.add(at, "nothing is left of the title")
        return k

    for n, by in (("title_rulings.csv", key), ("exact_titles.csv", None)):
        groups = {}
        for row in d[n]:
            if row.get("state") == "superseded":
                continue
            at = "%s: line %d" % (n, row[0])
            if by:
                row["key"] = k = key(row, at)
            else:
                view = d["reading.json"]["list_views"].get(row["list_id"], "flat")
                fixed = row["list_id"] in ("released", "forbidden_in_report")
                k = (row["list_id"], raw_key(row["title"]) if fixed else e.texts.through(view, row["title"]))
                if not k[1]:
                    f.add(at, "nothing is left of the title")
            groups.setdefault(k, []).append(row)
        for rows in groups.values():
            _one_title(e, n, rows, f)
    seen = {}
    for row in d["placements.csv"]:
        at = "placements.csv: line %d" % row[0]
        row["key"] = key(row, at)
        if seen.setdefault(row["key"], at) != at:
            f.add(at, "has the same key as " + seen[row["key"]])
    for n in ("title_exceptions.csv", "check_exceptions.csv"):
        for row in d[n]:
            row["key"] = key(row, "%s: line %d" % (n, row[0]))
    f.stop()


def _one_title(e, n, rows, f):
    """Rows for one title: no repeat, and for no team two nearest rows with different answers."""
    for i, a in enumerate(rows):
        for b in rows[:i]:
            if set(a["teams"]) == set(b["teams"]) and set(a["not_teams"]) == set(b["not_teams"]):
                f.add("%s: line %d" % (n, a[0]), "repeats line %d" % b[0])
    if "decision" not in rows[0] or f:
        return
    for team in e.teams.order:
        near = [r for _, _, r in e.teams.nearest([(r["teams"], r["covers"], r) for r in rows], team)]
        if len({(r["decision"], r["state"]) for r in near}) > 1:
            f.add("%s: lines %s" % (n, " and ".join(str(r[0]) for r in near)),
                  "they are equally near to the team '%s' and give different answers. Add a row that names the team by its id" % team)
