"""The engine: general parts only. Every choice of the owner is in the settings it is opened with."""
from .conditions import Conditions, Ctx
from .decisions import Decisions
from .hard_checks import HardChecks
from .mapping import Mapping
from .names import Names
from .patterns import SAMPLE_WORDS, Clock, Rx, fill
from .settings import SettingsFault, check_with_engine, load
from .teams import Teams
from .text import Texts


class Engine:
    """Everything made from one set of settings. All caches sit in here, so none can outlive the settings."""

    def __init__(self, data, clock=None):
        self.data, self.clock = data, clock or Clock()
        self.teams = Teams(data["teams.json"])
        self.groups = data["taxonomy.json"]["level_groups"]
        self.conditions = Conditions(self)
        self.texts = Texts(self)
        self.texts.finish()
        self.mapping = Mapping(self)
        self.names = Names(self)
        self.decisions = Decisions(self)
        self.checks = HardChecks(self)

    def rx(self, id, pattern):
        return Rx(id, fill(pattern, SAMPLE_WORDS), self.clock)

    def ids(self, written):
        """A list of ids with every @group spelled out."""
        return frozenset(i for w in written for i in (self.groups[w[1:]] if w.startswith("@") else [w]))

    def open(self, title, reading="shown", team=None):
        """The context of one title in one reading, from the title as it stands in a list."""
        return Ctx(self, self.texts.reading(reading, self.texts.translate(title)[0]), team)


def open_engine(folder, known=None):
    """Load a settings folder with every check, and make the engine. Raises SettingsFault with all that was found.

    known: a dict of patterns that already passed the runaway test on this Python. It is added to.
    """
    data = load(folder, known)
    engine = Engine(data)
    engine.warnings = data["warnings"]
    check_with_engine(engine)
    engine.clock.start()
    return engine
