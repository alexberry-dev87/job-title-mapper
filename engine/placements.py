"""Placements: the full answer for a single title, as the settings give it. Found by the lookup key, then by the loose key."""
from .text import loose_key


def pairs(text):
    """`team=state` pairs split by a bar, as {team id: state id}."""
    return dict(p.split("=", 1) for p in text.split("|") if p)


def _answer(row):
    return (row["function"], row["function_detail"], row["level"], row["scope"], frozenset(further(row)),
            frozenset(pairs(row["team_status"]).items()), row["placed_by"])


def further(row):
    return [f for f in row["further_functions"].split(";") if f]


class Placements:
    def __init__(self, engine):
        self.engine, self.exact, self.loose = engine, {}, {}
        for row in engine.data["placements.csv"]:
            key = engine.texts.lookup_key(row["title"])
            self.exact.setdefault(key, row)
            self.loose.setdefault(loose_key(key), []).append(row)

    def find(self, key):
        """The row for this lookup key, or None. By the loose key only if all rows that have it give one answer."""
        if key in self.exact:
            return self.exact[key]
        rows = self.loose.get(loose_key(key), [])
        return rows[0] if rows and len({_answer(r) for r in rows}) == 1 else None

    def status(self, row, team):
        """The state written for this team, else for its nearest base team that is named, else None."""
        return self.engine.teams.stored(pairs(row["team_status"]), team)
