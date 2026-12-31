"""One title through the decision order: the name checks, what the rules read, placements, target status, in or out."""
from .conditions import Ctx
from .names import Identity
from .placements import Placements, further
from .settings import every_rule
from .text import TextTooLong, raw_key

FIELDS = ("shown_title", "function", "function_detail", "level", "scope", "further_functions")
NO_IDENTITY = {"given_name": None, "family_name": None, "company": None, "identity": []}


class Rows:
    def __init__(self, engine, check_names=True):
        """check_names: False leaves out the name checks, and reads every title as it stands."""
        self.engine, self.placements, self.check_names = engine, Placements(engine), check_names
        self.identity = Identity(engine.names, [], NO_IDENTITY)       # a title alone: no name columns
        self.labels = {r["id"]: r.get("label", "") for n, _, r, _ in every_rule(engine.data)
                       if n in ("exclusion_rules.json", "in_out_rules.json") and "id" in r}
        self.done = {}

    def answer(self, title, team=None):
        """All the answers for one title, as a dict. team: a team id for in or out, or None for all teams.

        status: {team id: state id or ""}. rule: as written in a result. rule_id: the bare id, or the placement's id if
        a placement gave the answer and no rule decided.
        """
        at = (raw_key(title), team)
        if at not in self.done:
            self.done[at] = self._answer(at[0], team)
        return self.done[at]

    def _blank(self, outcome):
        out = dict.fromkeys(FIELDS, "")
        out.update(status=dict.fromkeys(self.engine.teams.order, ""), row_outcome=outcome, rule="", rule_id="")
        return out

    def _answer(self, title, team):
        if not title:
            return self._blank("no_title")
        try:
            if self.check_names:
                clean = self.engine.names.clean(title, set(), self.identity)
                if not clean.passed:
                    return self._blank("held_for_name")
                title = clean.text
            return self._read(title, team)
        except TextTooLong:
            return self._blank("held_for_name")

    def _read(self, title, team):
        e = self.engine
        m, texts = e.mapping, e.texts
        text, _, translated = texts.translate(title)
        shown = Ctx(e, texts.reading("shown", text))
        stopped = not translated or m.not_placed is not None and m.not_placed(shown, m.subject(shown))
        displayed = texts.cased(texts.reading("unplaced", title) if stopped else shown.text)
        level, scope = shown.fact("level"), shown.fact("scope")
        kind, function, detail, more = m.place(shown, translated)
        key = texts.lookup_key(title)
        placed = self.placements.find(key)
        if placed:
            kind, function, detail = "placed", placed["function"], placed["function_detail"]
            level, scope, more = placed["level"], placed["scope"], further(placed)
        got = e.decisions.in_out(Ctx(e, texts.reading("in_out", text)), team, key)
        status = {}
        for t in e.teams.order:
            status[t] = e.decisions.title_status(title, t)[0]
            if placed:
                status[t] = self.placements.status(placed, t) or status[t] or "target_open"
        rule = got.rule
        label = self.labels.get(rule, "")
        if label:
            rule = "%s: %s" % (rule, label)
        if got.category:
            rule = "%s/%s" % (got.category, rule)
        return {"shown_title": displayed, "function": function or "", "function_detail": detail or "", "level": level or "",
                "scope": scope or "", "further_functions": ";".join(more), "status": status,
                "row_outcome": e.decisions.row_class(kind, got), "rule": rule,
                "rule_id": placed["placement_id"] if placed and got.rule == "default_in" else got.rule}
