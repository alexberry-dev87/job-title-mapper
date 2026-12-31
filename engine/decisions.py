"""Decisions for a title and a team. Built so far: the rule lists of exclusions, target policy and in or out, each with
its first match and with all matches, the category of a removal, exceptions for one title, title rulings, the fixed
order from a title to in or out with the agreement of teams, and the target status.

Placements are in placements.py.
"""
from collections import namedtuple

from .conditions import Ctx
from .mapping import build, first, matches
from .text import loose_key

IN_OUT_LISTS = ("lookalikes", "cues", "never", "always", "rescue")

# keeps: is the title in? rule: id of what decided. state: of a removal, or of a rule that keeps. category: only for an exclusion
Answer = namedtuple("Answer", "keeps rule state category")
Answer.__new__.__defaults__ = ("", "")


class Decisions:
    def __init__(self, engine):
        self.engine, d = engine, engine.data
        x, t, io = d["exclusion_rules.json"], d["target_policy.json"], d["in_out_rules.json"]
        self.lists = {"exclusions": (x["subject"], build(engine, x["rules"], "exclusion_rules.json")),
                      "targets": (t["subject"], build(engine, t["rules"], "target_policy.json"))}
        for name in IN_OUT_LISTS:
            self.lists[name] = (io["subject"], build(engine, io[name], "in_out_rules.json"))
        self.categories = {c["id"]: c for c in x["categories"]}
        self.default = x["default_category"]
        self.exceptions, self._rulings = {}, None
        for e in d["title_exceptions.csv"]:
            self.exceptions.setdefault(engine.texts.lookup_key(e["title"]), []).append((e["covers"], e["rule_id"]))

    def first(self, name, ctx):
        """The rule of this list that decides, as a Hit, or None. The context names the team."""
        view, rules = self.lists[name]
        return first(rules, ctx, ctx.view(view, ctx.text))

    def every(self, name, ctx):
        """Every rule of this list that matches, in order."""
        view, rules = self.lists[name]
        return list(matches(rules, ctx, ctx.view(view, ctx.text)))

    def category(self, hit):
        """(id, state) of the removal: the one for the term found, else the rule's own, else the default."""
        i = hit.row["category_by_term"].get(hit.term) or hit.row["category"] or self.default
        c = self.categories[i]
        return i, (self.categories[self.default] if c["follows"] else c)["state"]

    def skips(self, key, team):
        """Ids of the rules that the title with this lookup key escapes, for this team."""
        return frozenset(r for covers, r in self.exceptions.get(key, ()) if covers is None or team in covers)

    # ------------------------------------------------ rulings on one title
    def ruling(self, key, team):
        """The live ruling that decides for this lookup key and team, as its row, or None. First by the key itself, then by
        the loose key, which is not used if two equally near rulings give different answers."""
        if self._rulings is None:
            exact, loose = {}, {}
            for r in self.engine.data["title_rulings.csv"]:
                if r["state"] != "superseded":
                    k = self.engine.texts.lookup_key(r["title"])
                    exact.setdefault(k, []).append((r["teams"], r["covers"], r))
                    loose.setdefault(loose_key(k), []).append((r["teams"], r["covers"], r))
            self._rulings = exact, loose
        for rows in (self._rulings[0].get(key, ()), self._rulings[1].get(loose_key(key), ())):
            near = [r for _, _, r in self.engine.teams.nearest(rows, team)]
            if near and len({(r["decision"], r["state"]) for r in near}) == 1:
                return near[0]
        return None

    # ------------------------------------------------ in or out
    def in_out(self, ctx, team=None, key=None):
        """In or out for a title in its `in_out` reading. team: a set team, or None for a row without one: then every set
        team is asked, and the title is out only if all of them lose it. key: the lookup key, for rulings and exceptions."""
        ruled = self.ruling(key, team) if key is not None else None
        if ruled:
            return Answer(ruled["decision"] == "in", ruled["ruling_id"], ruled["state"])
        teams = [team] if team is not None else self.engine.teams.order or [None]
        skip = {t: self.skips(key, t) if key is not None else frozenset() for t in teams}
        lost = None
        for t in teams:
            got = self._walk(ctx, t, skip)
            if got.keeps:
                return got
            lost = lost or got
        return lost

    def _walk(self, ctx, team, skip):
        """The fixed order for one team. skip: for every team looked at, the ids of the rules the title escapes."""
        ctx.team, ctx.skip = team, skip[team]
        for name, keeps in (("lookalikes", False), ("cues", True)):
            hit = self.first(name, ctx)
            if hit:
                return self._answer(keeps, hit)
        never = self.every("never", ctx)
        firm = [h for h in never if h.row["state"] == "ruled"]
        if firm:
            return self._answer(False, firm[0])
        kept = self.first("always", ctx)
        if kept:
            return self._answer(True, kept)
        kept = self.first("rescue", ctx)
        if kept and not self._confirmed(ctx, skip):
            return self._answer(True, kept)
        if self.engine.mapping.is_vague(ctx):
            return Answer(True, "vague_in")
        if never:
            return self._answer(False, never[0])
        hit = self.first("exclusions", ctx)
        if hit is None:
            return Answer(True, "default_in")
        category, state = self.category(hit)
        return Answer(state == "status_only", hit.id, state, category)

    def _answer(self, keeps, hit):
        return Answer(keeps, hit.id, hit.row["state"])

    def _confirmed(self, ctx, skip):
        """Does the exclusion that decides for any team looked at belong to a confirmed category?"""
        team, was = ctx.team, ctx.skip
        found = False
        for t in skip:
            ctx.team, ctx.skip = t, skip[t]
            hit = self.first("exclusions", ctx)
            found = found or hit is not None and self.category(hit)[1] == "ruled"
        ctx.team, ctx.skip = team, was
        return found

    # ------------------------------------------------ class and group of a row
    def row_class(self, kind, answer):
        """kind: placed, too_general or unplaced. answer: what in_out gave. Out comes before the kind."""
        if not answer.keeps:
            return "out_confirmed" if answer.state == "ruled" else "out_waiting"
        return kind

    def group(self, row_class, function):
        """The one group of a row: ("function", id), ("out_of_scope", "") or ("unidentified", "")."""
        if row_class == "out_confirmed":
            return "out_of_scope", ""
        named = {f["id"] for f in self.engine.data["taxonomy.json"]["functions"] if not f["catch_all"]}
        return ("function", function) if row_class == "placed" and function in named else ("unidentified", "")

    # ------------------------------------------------ target status
    def title_status(self, title, team):
        """The status of a title as it stands in a list. Blank for a row without a set team, and for a title that was not
        translated, has an unclear short form, or is too general in the form that is shown."""
        e = self.engine
        text, _, translated = e.texts.translate(title)
        if team not in e.teams.order or not translated:
            return "", "", ""
        m, shown = e.mapping, Ctx(e, e.texts.reading("shown", text))
        if m.not_placed is not None and m.not_placed(shown, m.subject(shown)) or m.is_vague(shown):
            return "", "", ""
        return self.status(Ctx(e, e.texts.reading("status", text)), team, e.texts.lookup_key(title))

    def status(self, ctx, team, key=None):
        """(state id or "", rule id, list note) for a title in its `status` reading and one set team."""
        ctx.team, ctx.skip = team, self.skips(key, team) if key is not None else frozenset()
        hit = self.first("exclusions", ctx)
        if hit:
            return "target_no", hit.id, ""
        if self.engine.mapping.is_vague(ctx) or ctx.fact("function") is None:
            return "", "", ""
        hit = self.first("targets", ctx)
        return (hit.row["status"], hit.id, hit.row["list_note"]) if hit else ("target_open", "", "")
