"""Teams: turns every written list of teams into plain ids, and finds the row that is nearest to a team.

No other module knows segments, places, `based_on` or `not_teams`. They get None for "every team" or a frozenset
of ids. The empty frozenset means nobody.
"""
import re
import unicodedata


def spelling(text):
    """How a label, an id or an alias is compared."""
    return " ".join(re.sub(r"[-/_]+", " ", unicodedata.normalize("NFC", text).lower()).split())


class UnknownTeam(ValueError):
    """A value of a list that names no team, or more than one."""


class Teams:
    def __init__(self, data):
        self.data = data
        self.order = [t["id"] for t in data["teams"]]
        self.rows = {t["id"]: t for t in data["teams"]}
        self.segments = {s["id"] for s in data["segments"]}
        self.within = {p["id"]: p["within"] for p in data["places"]}

    # ------------------------------------------------ chains
    def loops(self):
        """Ids whose chain of `based_on` or `within` leads back to itself."""
        out = []
        for kind, up in (("based_on", {i: t["based_on"] for i, t in self.rows.items()}), ("within", self.within)):
            for start in up:
                seen, at = set(), start
                while at in up and at is not None and at not in seen:
                    seen.add(at)
                    at = up[at]
                if at == start:
                    out.append((kind, start))
        return out

    def bases(self, team):
        """The teams this one is based on, nearest first."""
        out, at = [], self.rows[team]["based_on"]
        while at:
            out.append(at)
            at = self.rows[at]["based_on"]
        return out

    def _wider(self, place):
        """The place and the places it lies in, narrowest first."""
        out = []
        while place:
            out.append(place)
            place = self.within[place]
        return out

    def stored(self, values, team):
        """What stands for this team in {team id: value}: its own value, else that of its nearest base team, else None."""
        return next((values[t] for t in [team] + self.bases(team) if t in values), None)

    # ------------------------------------------------ the team of a row. A pair: ("team", id), ("extra", name) or ("blank", "")
    def _spelled(self, kind):
        """{spelling: id} of the teams, the segments or the places."""
        return {spelling(n): x["id"] for x in self.data[kind] for n in [x["id"], x["label"]] + x["aliases"]}

    def _extra(self, name):
        got = next((n for n in self.data["extra_teams"] if spelling(n) == spelling(name)), None)
        return ("extra", got) if got is not None else None

    def by_name(self, value):
        """The team that a cell of the team column names."""
        k = spelling(value)
        if not k:
            return "blank", ""
        if k in {spelling(n) for n in self.data["unclear_names"]}:
            raise UnknownTeam(value)
        found = self._spelled("teams").get(k)
        got = ("team", found) if found else self._extra(value)
        if got is None:
            raise UnknownTeam(value)
        return got

    def by_facts(self, segment, place):
        """The team found by a segment cell and a place cell. The narrowest place that has one decides."""
        if not spelling(segment) or not spelling(place):
            return "blank", ""
        s, p = self._spelled("segments").get(spelling(segment)), self._spelled("places").get(spelling(place))
        if s is None or p is None:
            raise UnknownTeam(segment if s is None else place)
        for n, at in enumerate(self._wider(p) if self.data["use_wider_place"] else [p]):
            fit = [i for i, t in self.rows.items() if t["segment"] == s and t["place"] == at]
            if len(fit) > 1:
                raise UnknownTeam("%s, %s" % (segment, place))
            if fit:
                return "team", fit[0]
            if n == 0:
                label = {kind: next(x["label"] for x in self.data[kind] if x["id"] == i) for kind, i in (("places", p), ("segments", s))}
                got = self._extra("%s %s" % (label["places"], label["segments"]))
                if got:
                    return got
        raise UnknownTeam("%s, %s" % (segment, place))

    # ------------------------------------------------ one entry, one list
    def named_by(self, entry):
        """The teams an entry names by itself, without those based on them. None: the address is not known."""
        kind, _, name = entry.rpartition(":")
        if not kind:
            return {entry} if entry in self.rows else None
        if kind == "segment" and name in self.segments:
            return {i for i, t in self.rows.items() if t["segment"] == name}
        if kind == "place" and name in self.within:
            return {i for i, t in self.rows.items() if name in self._wider(t["place"])}
        return None

    def named(self, entries):
        """Every team the entries name, with the teams based on them. Faults are raised as ValueError."""
        out = set()
        for e in entries:
            got = self.named_by(e)
            if got is None:
                raise ValueError("'%s' is no team, segment or place" % e)
            if not got:
                raise ValueError("'%s' names no team" % e)
            out |= got
        return out | {t for t in self.order if out & set(self.bases(t))}

    def covers(self, teams, not_teams):
        """None for every team, else a frozenset, which may be empty."""
        if not teams and not not_teams:
            return None
        return frozenset((self.named(teams) if teams else set(self.order)) - self.named(not_teams))

    # ------------------------------------------------ the nearest row
    def _reach(self, team, entries):
        """How entries reach a team by its own facts: (step, by segment, steps up to the place or None), or None."""
        if team in entries:
            return (1, False, None)
        t = self.rows[team]
        up = [n for n, p in enumerate(self._wider(t["place"])) if "place:" + p in entries]
        seg = t["segment"] is not None and "segment:" + t["segment"] in entries
        return (2, seg, up[0] if up else None) if up or seg else None

    def nearest(self, rows, team):
        """The rows that are nearest to the team, in the order given. rows: [(entries, covers, anything)]."""
        rows = [r for r in rows if r[1] is None or team in r[1]]
        return self._nearest(rows, team)

    def _nearest(self, rows, team):
        base = self.rows[team]["based_on"] if team is not None else None
        near = {1: [], 2: [], 3: [], 4: []}
        for r in rows:
            if not r[0]:
                near[4].append((None, r))
                continue
            got = self._reach(team, r[0]) if team is not None else None
            if got and got[0] == 1:
                near[1].append((got, r))
            elif base and self._reaches_chain(base, r[0]):
                near[3].append((None, r))
            elif got:
                near[2].append((got, r))
        if near[1]:
            return [r for _, r in near[1]]
        if near[2]:
            return [r for g, r in near[2] if not any(_beats(o, g) for o, _ in near[2])]
        if near[3]:
            return self._nearest([r for _, r in near[3]], base)
        return [r for _, r in near[4]]

    def _reaches_chain(self, team, entries):
        return any(self._reach(t, entries) for t in [team] + self.bases(team))


def _beats(a, b):
    """Of two ways to reach a team at the second step: is a nearer than b? A row that names both the segment and a
    place stands as near as one for the team's own place. A segment alone and a place alone cannot be compared."""
    (_, seg_a, up_a), (_, seg_b, up_b) = a, b
    if up_b is None:
        return seg_a and up_a is not None
    if up_a is None:
        return False
    return (0 if seg_a else up_a) < (0 if seg_b else up_b)
