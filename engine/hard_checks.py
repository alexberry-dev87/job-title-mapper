"""The second look at finished rows: titles that must never be in, titles that must never be out, near-identical titles with
different answers, rows without a function, titles that may not be shown, and lists to watch.

A row here is a dict with shown_title, row_outcome, function, function_detail, level and scope, as in the list with answers.
"""
from collections import Counter

from .conditions import Ctx
from .text import loose_key, near_key, raw_key

OUT = ("out_confirmed", "out_waiting")
ANSWER = ("function", "function_detail", "level", "scope")


class HardChecks:
    def __init__(self, engine):
        self.engine, d = engine, engine.data
        self.tests = {kind: [(c["id"], engine.conditions.compile(c["when"], "checks.json: " + c["id"])) for c in d["checks.json"][kind]]
                      for kind in ("never_in", "always_in", "watch_lists")}
        # three tables, asked in this order. Of equal rows the first in the file stays
        self.exact, self.by_key, self.by_loose = {}, {}, {}
        for r in d["check_exceptions.csv"]:
            if r["spelling"] == "exact":       # only as written; letter case and extra spaces do not matter
                self.exact.setdefault((r["check_id"], raw_key(r["title"])), r)
                continue
            key = engine.texts.lookup_key(r["title"])
            self.by_key.setdefault((r["check_id"], key), r)
            self.by_loose.setdefault((r["check_id"], loose_key(key)), r)
        self.barred = {raw_key(r["title"]) for r in d["exact_titles.csv"] if r["list_id"] == "forbidden_in_report"}

    def _fires(self, kind, title):
        """Ids of the checks of this kind that are true for a displayed title."""
        text = title.lower()
        return [i for i, test in self.tests[kind] if test(Ctx(self.engine, text), text)]

    def exception(self, check_id, title):
        """The row that lets this title pass this check, or None: an `exact` row first, then an `any` row by the lookup key,
        then one by the loose key."""
        exact = self.exact.get((check_id, raw_key(title)))
        if exact:
            return exact
        key = self.engine.texts.lookup_key(title)
        return self.by_key.get((check_id, key)) or self.by_loose.get((check_id, loose_key(key)))

    def one(self, row):
        """(ids of the checks that object to this row, rows of the exceptions used)"""
        title, outcome = row["shown_title"], row["row_outcome"]
        found, used = [], []
        kind = "never_in" if outcome == "placed" else "always_in" if outcome in OUT else None
        for i in self._fires(kind, title) if kind and title else ():
            let = self.exception(i, title)
            if let:
                used.append(let)
            else:
                found.append(i)
        if outcome == "placed" and not row["function"]:
            found.append("no_function")
        return found, used

    def watched(self, row):
        """Ids of the watch lists a row stands on."""
        return self._fires("watch_lists", row["shown_title"]) if row["shown_title"] else []

    def may_not_show(self, row):
        """Is this a placed row with a title that may never be in a report?"""
        return row["row_outcome"] == "placed" and raw_key(row["shown_title"]) in self.barred

    def twins(self, rows):
        """Groups of titles that differ only in signs, letter case apart, or in the word "and", and do not have the same answers."""
        groups = {}
        for r in rows:
            if r["shown_title"]:
                answer = (r["row_outcome"] == "placed",) + tuple(r[k] for k in ANSWER)
                groups.setdefault(near_key(r["shown_title"]), {}).setdefault(r["shown_title"].lower(), set()).add(answer)
        return sorted(sorted(g) for g in groups.values() if len({frozenset(a) for a in g.values()}) > 1)

    def findings(self, rows):
        """(findings, exceptions used), one line for each title and check. A group of twins gives one line for each further title."""
        found, used, count = Counter(), {}, Counter(r["shown_title"].lower() for r in rows)
        for r in rows:
            ids, let = self.one(r)
            for i in ids:
                found[i, r["shown_title"], ""] += 1
            for x in let:
                used[x["exception_id"]] = x
        for first, *more in self.twins(rows):
            for other in more:
                found["twins", first, other] = count[first] + count[other]
        return ([dict(check_id=i, title=t, other_title=o, row_count=n) for (i, t, o), n in sorted(found.items())],
                [used[i] for i in sorted(used)])
