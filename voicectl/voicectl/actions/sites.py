"""Websites per Name („öffne DartCounter“) oder Adresse („geh auf beispiel punkt de“) finden."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..nlu.normalize import compact
from .apps import score_alias

_THRESHOLD = 88
_MIN_FUZZY_LEN = 5  # kurze Namen nur exakt
_ADDRESS = re.compile(
    r"(?:https?://)?(?:www\.)?((?:[a-z0-9äöüß](?:[a-z0-9äöüß-]*[a-z0-9äöüß])?\.)+"
    r"(?:de|com|net|org|io|tv|eu|at|ch|info|app|gg|shop|nl|uk))"
)


@dataclass(frozen=True)
class Site:
    name: str
    url: str


class Sites:
    def __init__(self, configured: dict, learned: dict[str, str]):
        self.learned = learned
        self.entries = [
            (Site(str(c.get("name") or key), c["url"]), [str(key), *map(str, c.get("aliases") or [])])
            for key, c in configured.items()
        ]

    def names(self) -> list[str]:
        return [site.name for site, _ in self.entries]

    def find(self, spoken: str) -> Site | None:
        spoken = self.learned.get(compact(spoken), spoken)
        address = re.sub(r"\s+punkt\s+", ".", spoken.lower())
        found = _ADDRESS.fullmatch(re.sub(r"\s+", "", address))
        if found:
            return Site(found[1], f"https://{found[1]}")
        best, best_score = None, 0.0
        for site, aliases in self.entries:
            for alias in [site.name, *aliases]:
                score = score_alias(spoken, alias)
                if score < 100 and (score < _THRESHOLD or len(compact(spoken)) < _MIN_FUZZY_LEN):
                    continue
                if score > best_score:
                    best, best_score = site, score
        return best
