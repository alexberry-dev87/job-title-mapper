"""The tests: every operator of a condition, turned into a function of (context, subject).

A context (`Ctx`) is one text of one title, the team that is walked, and the facts worked out so far.
"""
import re

LETTERS = re.compile(r"[^\W\d_]+")          # what counts as a word for `every_word`


class Ctx:
    """One reading of one title. Change `team` and go on: what does not depend on the team is kept."""
    __slots__ = ("engine", "text", "team", "facts", "found", "term", "entry", "skip", "_kept")

    def __init__(self, engine, text, team=None, facts=None):
        self.engine, self.text, self.team = engine, text, team
        self.facts = {} if facts is None else facts
        self.found = None          # the functions found so far, only while they are collected
        self.term = None           # id of the word list term that the last `terms` test reported
        self.entry = None          # the row that the last `on_list` test reported
        self.skip = frozenset()    # ids of rules this title escapes for this team
        self._kept = {}

    def view(self, name, subject):
        if name == "subject":
            return subject
        if name == "text":
            return self.text
        v = self.engine.texts.views[name]
        key = (name, subject if v.from_subject else None, self.team if v.by_team else None)
        if key not in self._kept:
            self._kept[key] = self.engine.texts.run(v.steps, self.view(v.start, subject), self)
        return self._kept[key]

    def fact(self, name):
        if name not in self.facts:
            self.facts[name] = self.engine.mapping.fact(self, name)
        return self.facts[name]


class Conditions:
    def __init__(self, engine):
        self.engine = engine
        self.named, self.words, self.exact = {}, {}, {}

    # ------------------------------------------------ word lists
    def term_finders(self, list_id):
        """[(term id, group, finder)] in list order."""
        if list_id not in self.words:
            self.words[list_id] = None       # a list that needs itself while it is being made is found by this
            out = []
            for row in self.engine.data["word_lists.csv"]:
                if row["list_id"] == list_id:
                    term = self.engine.texts.settle(row["term"])
                    out.append((row["term_id"], row["group_id"], finder(term, row["mode"]), term))
            self.words[list_id] = out
        if self.words[list_id] is None:
            raise ValueError("the word list '%s' is needed to settle its own terms" % list_id)
        return self.words[list_id]

    # ------------------------------------------------ exact lists
    def exact_list(self, list_id):
        """{key: {team: row}}; under None the row for a title with no team."""
        if list_id not in self.exact:
            e, by_key = self.engine, {}
            view = e.data["reading.json"]["list_views"].get(list_id, "flat")
            for row in e.data["exact_titles.csv"]:
                if row["list_id"] == list_id:
                    by_key.setdefault(e.texts.through(view, row["title"]), []).append((row["teams"], row["covers"], row))
            self.exact[list_id] = {k: {t: (e.teams.nearest(rows, t) or [(None, None, None)])[0][2] for t in e.teams.order + [None]}
                                   for k, rows in by_key.items()}
        return self.exact[list_id]

    # ------------------------------------------------ one test into one function
    def compile(self, test, at):
        """at: where the test stands. It is the id of the patterns inside it."""
        if test is None:
            return None
        operator = next(k for k in test if k in OPERATORS)
        return getattr(self, "_" + operator)(test, at)

    def _pattern(self, test, at):
        rx, view = self.engine.rx(at, test["pattern"]), test["view"]
        return lambda c, s: rx.search(c.view(view, s)) is not None

    def _terms(self, test, at):
        groups, view, list_id = test["groups"], test["view"], test["terms"]
        found = [(i, f) for i, g, f, _ in self.term_finders(list_id) if groups is None or g in groups]

        def run(c, s):
            text = c.view(view, s)
            for term_id, find in found:
                if find(text):
                    c.term = term_id
                    return True
            return False
        return run

    def _on_list(self, test, at):
        table, view = self.exact_list(test["on_list"]), test["view"]
        leading = [t for _, _, _, t in self.term_finders(test["drop_leading"])] if test["drop_leading"] else []

        def run(c, s):
            text = c.view(view, s)
            while text:
                row = table.get(text, {}).get(c.team)
                if row:
                    c.entry = row
                    return True
                cut = next((t for t in leading if text.startswith(t) and not _joined(text, len(t))), None)
                if cut is None:
                    return False
                text = text[len(cut):].lstrip()
            return False
        return run

    def _every_word(self, test, at):
        words, view = {t for _, _, _, t in self.term_finders(test["every_word"])}, test["view"]

        def run(c, s):
            got = LETTERS.findall(c.view(view, s))
            return bool(got) and all(w in words for w in got)
        return run

    def _part(self, test, at):
        inner, view = self.compile(test["part"], at + ".part"), test["view"]
        split, which = test["split"], test["which"]

        def run(c, s):
            parts = c.engine.texts.parts(split, c.view(view, s))
            if which in ("first", "last"):
                parts = parts[:1] if which == "first" else parts[-1:]
            if which == "every":
                return bool(parts) and all(inner(c, p) for p in parts)
            return any(inner(c, p) for p in parts)
        return run

    def _fact(self, test, at):
        name = test["fact"]
        key = "in" if "in" in test else "not_in"
        ids, want = self.engine.ids(test[key]), key == "in"
        return lambda c, s: (c.fact(name) in ids) is want

    def _found(self, test, at):
        if test["found"] == "anything":
            leave = frozenset(test["except"])
            return lambda c, s: any(f not in leave for f in c.found)
        ids = frozenset(test["found"])
        return lambda c, s: any(f in ids for f in c.found)

    def _team(self, test, at):
        ids = self.engine.teams.named(test["team"])
        return lambda c, s: c.team in ids

    def _test(self, test, at):
        name, view = test["test"], test["view"]
        if name not in self.named:
            row = next(t for t in self.engine.data["named_tests.json"]["tests"] if t["id"] == name)
            self.named[name] = self.compile(row["when"], "named_tests.json: " + name)
        run = self.named[name]
        return run if view == "subject" else lambda c, s: run(c, c.view(view, s))

    def _all(self, test, at):
        inner = [self.compile(t, "%s.all[%d]" % (at, n)) for n, t in enumerate(test["all"], 1)]
        return lambda c, s: all(f(c, s) for f in inner)

    def _any(self, test, at):
        inner = [self.compile(t, "%s.any[%d]" % (at, n)) for n, t in enumerate(test["any"], 1)]
        return lambda c, s: any(f(c, s) for f in inner)

    def _not(self, test, at):
        inner = self.compile(test["not"], at + ".not")
        return lambda c, s: not inner(c, s)


OPERATORS = ("pattern", "terms", "on_list", "every_word", "part", "fact", "found", "team", "test", "all", "any", "not")


def _joined(text, i):
    """Does the text go on at i with a sign that counts as part of a word at the edge of a list term?"""
    c = text[i:i + 1]
    return bool(c) and (c.isalnum() or c in "_&" or re.match(r"\w", c) is not None)


def finder(term, mode):
    """A function that says whether the term stands in a text, in one of the four ways."""
    if mode == "inside":
        return lambda text: term in text
    if mode == "equals":
        return lambda text: term == text

    def run(text):
        i = text.find(term)
        while i >= 0:
            if (i == 0 or not _joined(text, i - 1)) and (mode == "stem" or not _joined(text, i + len(term))):
                return True
            i = text.find(term, i + 1)
        return False
    return run
