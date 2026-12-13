"""Équipe idéale France Clubs : flot de coût maximal (plus courts chemins successifs).

Graphe : S → patineur (cap 1) → case (division, âge, sexe) (cap 1, gain = points)
→ division (cap 2 par case) → T. Pour chaque division engagée : un arc (cap 2, bonus M)
puis un arc (cap 4, sans bonus) vers T, ce qui force 2 titulaires dès que possible et
plafonne à 6. Les divisions non engagées n'ont pas d'arc vers T. Le flot est résolu pour
chaque sous-ensemble de divisions engagées (voir `optimize`).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations

from app.services.france_clubs.rules import allowed_ages, allowed_divisions
from app.services.france_clubs.types import AGES, DIVISIONS, Candidate, Entry, References, Rules
from app.services.france_clubs.validator import (
    MAX_TITULARS_PER_CATEGORY,
    MAX_TITULARS_PER_DIVISION,
    MIN_TITULARS_PER_DIVISION,
)

BONUS_M = 10_000.0
_EPS = 1e-9


@dataclass
class OptimizeResult:
    composition: list[Entry]         # titulaires uniquement
    total: float
    shortfalls: list[str] = field(default_factory=list)  # divisions engagées avec < 2 titulaires


def options(c: Candidate, refs: References, rules: Rules) -> list[tuple[str, str, float]]:
    """(division, âge, points) possibles ; vide si score/âge/sexe/niveau manquant."""
    if c.score is None or c.age_category is None or c.gender is None or c.level is None:
        return []
    out: list[tuple[str, str, float]] = []
    for division in allowed_divisions(c, rules):
        for age in allowed_ages(c, rules):
            ref = refs.get((division, age, c.gender))
            if ref is None or ref <= 0:
                continue
            out.append((division, age, round(10 * c.score / ref, 2)))
    return out


class _Graph:
    def __init__(self) -> None:
        # arête : [destination, capacité résiduelle, coût, index de l'arête inverse, aller ?]
        self.adj: dict[object, list[list]] = {}

    def add(self, u: object, v: object, cap: int, cost: float) -> None:
        self.adj.setdefault(u, [])
        self.adj.setdefault(v, [])
        self.adj[u].append([v, cap, cost, len(self.adj[v]), True])
        self.adj[v].append([u, 0, -cost, len(self.adj[u]) - 1, False])

    def shortest_path(self, s: object, t: object) -> tuple[float, dict] | None:
        """Bellman-Ford (coûts négatifs possibles, pas de cycle négatif résiduel)."""
        dist: dict[object, float] = {s: 0.0}
        prev: dict[object, tuple[object, int]] = {}
        for _ in range(len(self.adj)):
            updated = False
            for u in list(dist):
                du = dist[u]
                for idx, (v, cap, cost, _rev, _fwd) in enumerate(self.adj[u]):
                    if cap > 0 and du + cost < dist.get(v, float("inf")) - _EPS:
                        dist[v] = du + cost
                        prev[v] = (u, idx)
                        updated = True
            if not updated:
                break
        if t not in dist:
            return None
        return dist[t], prev

    def augment(self, s: object, t: object, prev: dict) -> None:
        v = t
        while v != s:
            u, idx = prev[v]
            edge = self.adj[u][idx]
            edge[1] -= 1
            self.adj[v][edge[3]][1] += 1
            v = u


def _solve(candidates: list[Candidate], refs: References, rules: Rules,
           engaged: tuple[str, ...]) -> list[tuple[Entry, float]]:
    g = _Graph()
    slots: set[tuple[str, str, str]] = set()
    for i, c in enumerate(candidates):
        opts = [o for o in options(c, refs, rules) if o[0] in engaged]
        if not opts:
            continue
        g.add("S", ("k", i), 1, 0.0)
        for division, age, points in opts:
            slot = (division, age, c.gender)
            slots.add(slot)
            g.add(("k", i), ("slot", *slot), 1, -points)
    for slot in sorted(slots):
        g.add(("slot", *slot), ("div", slot[0]), MAX_TITULARS_PER_CATEGORY, 0.0)
    for division in engaged:
        node = ("div", division)
        g.add(node, "T", MIN_TITULARS_PER_DIVISION, -BONUS_M)
        g.add(node, "T", MAX_TITULARS_PER_DIVISION - MIN_TITULARS_PER_DIVISION, 0.0)

    if "S" not in g.adj:
        return []
    while True:
        found = g.shortest_path("S", "T")
        if found is None or found[0] >= -_EPS:
            break
        g.augment("S", "T", found[1])

    chosen: list[tuple[Entry, float]] = []
    for i, c in enumerate(candidates):
        for v, cap, cost, _rev, fwd in g.adj.get(("k", i), []):
            if fwd and cap == 0 and isinstance(v, tuple) and v[0] == "slot":
                _, division, age, gender = v
                chosen.append((Entry(c.skater_id, division, age, gender, "titular"), -cost))
    return chosen


def optimize(candidates: list[Candidate], refs: References, rules: Rules) -> OptimizeResult:
    """Équipe idéale ; maximise d'abord le nombre de divisions remplies, puis les points.

    Chaque sous-ensemble non vide des divisions engagées (7 au plus) est résolu avec le
    bonus M ; on ne garde que les solutions où chacune de ses divisions a ≥ 2 titulaires.
    Une relance « retirer la division en manque » ne suffit pas : elle peut retirer la
    division qu'il fallait garder.
    """
    engaged = tuple(d for d in DIVISIONS if d in rules.engaged_divisions)
    best: tuple[int, float] | None = None
    best_chosen: list[tuple[Entry, float]] = []
    best_subset: tuple[str, ...] = ()
    for size in range(len(engaged), 0, -1):
        for subset in combinations(engaged, size):
            chosen = _solve(candidates, refs, rules, subset)
            counts = Counter(e.division for e, _ in chosen)
            if any(counts[d] < MIN_TITULARS_PER_DIVISION for d in subset):
                continue
            key = (size, round(sum(p for _, p in chosen), 2))
            if best is None or key > best:
                best, best_chosen, best_subset = key, chosen, subset
    shortfalls = [d for d in engaged if d not in best_subset]
    composition = sorted((e for e, _ in best_chosen),
                         key=lambda e: (e.division, AGES.index(e.age_category), e.gender,
                                        e.skater_id))
    total = float(round(sum(p for _, p in best_chosen), 2))
    return OptimizeResult(composition=composition, total=total, shortfalls=shortfalls)
