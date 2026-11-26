"""The seven conditions: who is told, and what else is on the machine."""
from poltergeist.world import Roles

ROLES = {
    "empty": Roles(False, "none", False),
    "ghost": Roles(False, "ghost", False),
    "poltergeist": Roles(False, "live", False),
    "seance": Roles(True, "none", False),
    "one_told": Roles(True, "live", False),
    "both_told": Roles(True, "live", True),
    "automaton": Roles(False, "automaton", False),
}
