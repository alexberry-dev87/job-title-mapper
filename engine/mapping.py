"""Reads a title with the rules: blocks of rules, level and scope, the functions and their parts, and two ranks in one title."""


class Rule:
    """A rule or a block, ready to run. covers: None for every team, else a frozenset, which may be empty."""
    __slots__ = ("id", "covers", "when", "unless", "row", "rules", "otherwise")

    def __init__(self, row, covers=None, when=None, unless=None, rules=None):
        self.id = row.get("block", row.get("id"))
        self.row, self.covers, self.when, self.unless, self.rules = row, covers, when, unless, rules
        self.otherwise = row.get("otherwise") if rules is not None else None


class Hit:
    """A rule that matched. row: the rule as written, or the `otherwise` of a block. term, entry: what a list reported."""
    __slots__ = ("id", "row", "term", "entry")

    def __init__(self, row, term=None, entry=None):
        self.id, self.row, self.term, self.entry = row["id"], row, term, entry


def matches(rules, ctx, subject):
    """Every rule that matches, in order. The first one decides; take it with `first`."""
    for r in rules:
        if r.covers is not None and ctx.team not in r.covers or r.id in ctx.skip:
            continue
        ctx.term = ctx.entry = None
        if r.when is not None and not r.when(ctx, subject):
            continue
        term, entry = ctx.term, ctx.entry
        if r.unless is not None and r.unless(ctx, subject):
            continue
        if r.rules is None:
            yield Hit(r.row, term, entry)
            continue
        inner = False
        for h in matches(r.rules, ctx, subject):
            inner = True
            yield h
        if not inner and r.otherwise:
            yield Hit(r.otherwise)


def first(rules, ctx, subject):
    return next(matches(rules, ctx, subject), None)


def build(engine, rows, at):
    """Rows of a rule file as rules. The loader has put the teams each one covers under `covers`."""
    out = []
    for row in rows:
        name = "%s: %s" % (at, row.get("block", row.get("id")))
        out.append(Rule(row, row.get("covers"), engine.conditions.compile(row.get("when"), name + ".when"),
                        engine.conditions.compile(row.get("unless"), name + ".unless"),
                        build(engine, row["rules"], at) if "block" in row else None))
    return out


class Mapping:
    def __init__(self, engine):
        self.engine, f = engine, engine.data["function_rules.json"]
        at, test = "function_rules.json", engine.conditions.compile
        self.file = f
        self.not_placed = test(f["not_placed_when"], at + ": not_placed_when")
        self.vague = test(f["vague_when"], at + ": vague_when")
        self.functions = build(engine, f["functions"], at)
        self.details = {k: (build(engine, v["rules"], at), v["otherwise"]) for k, v in f["function_details"].items()}
        self.routes = build(engine, f["level"]["routes"], at)
        self.ladder = build(engine, f["level"]["ladder"], at)
        self.scopes = build(engine, f["scope"]["rules"], at)
        self.order = [x["id"] for x in engine.data["taxonomy.json"]["functions"]]

    def subject(self, ctx):
        return ctx.view(self.file["subject"], ctx.text)

    # ------------------------------------------------ facts, each worked out once for one reading
    def fact(self, ctx, name):
        if name == "level":
            return self.level(ctx)
        if name == "scope":
            hit = first(self.scopes, ctx, ctx.view(self.file["scope"]["subject"], ctx.text))
            return hit.row["scope"] if hit else self.file["scope"]["otherwise"]
        if name == "function":
            return (self.collect(ctx) or [None])[0]
        main = ctx.fact("function")
        if name != "function_detail" or main is None:
            return None
        rules, otherwise = self.details[main]
        hit = first(rules, ctx, self.subject(ctx))
        return hit.row["function_detail"] if hit else otherwise

    def route(self, ctx):
        return first(self.routes, ctx, self.subject(ctx)).row

    def rank(self, ctx, text):
        """What the ladder alone says about a text, or None."""
        hit = first(self.ladder, ctx, text)
        return hit.row["level"] if hit else None

    def level(self, ctx):
        way = self.route(ctx)
        got = self.rank(ctx, ctx.view(way["read_from"], ctx.text)) if way["read_from"] is not None else None
        return got or way["otherwise"]

    def two_ranks(self, ctx):
        """Do the parts of the title give two different levels?"""
        d = self.file["level"]["double_ranks"]
        got = {self.rank(ctx, p) for p in self.engine.texts.parts(d["split"], ctx.view(d["view"], ctx.text))}
        return len(got - {None} - set(d["ignore_levels"])) > 1

    # ------------------------------------------------ functions
    def is_vague(self, ctx):
        return self.vague is not None and self.vague(ctx, self.subject(ctx))

    def place(self, ctx, translated=True):
        """(kind, main function, its sub-function, further functions) of a title in its `shown` reading."""
        none = (None, None, [])
        if not translated or self.not_placed is not None and self.not_placed(ctx, self.subject(ctx)):
            return ("unplaced",) + none
        if self.is_vague(ctx):
            return ("too_general",) + none
        got = self.collect(ctx)
        if not got:
            return ("unplaced",) + none
        ctx.facts["function"] = got[0]
        return "placed", got[0], ctx.fact("function_detail"), got[1:]

    def collect(self, ctx):
        """The functions of the title, the main one first. Vague titles are for the caller to ask about before."""
        ctx.found = []
        for hit in matches(self.functions, ctx, self.subject(ctx)):
            for f in hit.row["add"]:
                if f not in ctx.found:
                    ctx.found.append(f)
            for f in hit.row["drop"]:
                if f in ctx.found:
                    ctx.found.remove(f)
            if hit.row["stop"]:
                break
        got, ctx.found = ctx.found, None
        return [f for f in self.order if f in got]
