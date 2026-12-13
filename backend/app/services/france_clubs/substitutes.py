"""Remplaçants France Clubs : heuristique gloutonne avec coulissage (prototype `subs.py`).

Par division, la valeur de recours d'un candidat pour un titulaire est le nombre de points
qu'il ferait dans la meilleure catégorie éligible encore ouverte une fois le titulaire parti
(2 par catégorie au plus). Un candidat titulaire d'une autre division (coulissage) vaut :
gain − ses points actuels + meilleur recomblement de sa place par un non-titulaire (un seul
niveau de cascade). Un titulaire ne coulisse jamais vers une division inférieure (D1 > D2 >
D3) : un titulaire de D1 n'est pas proposé en D2. On retient jusqu'à `max_per_division` remplaçants maximisant
Σ (meilleur recours + 0,5 × deuxième recours) par titulaire.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from app.services.france_clubs.optimizer import options
from app.services.france_clubs.types import DIVISIONS, Candidate, Entry, Gender, References, Rules
from app.services.france_clubs.validator import MAX_TITULARS_PER_CATEGORY, entry_points

MIN_MARGINAL_GAIN = 0.01
SECOND_COVER_WEIGHT = 0.5


@dataclass
class Cover:
    titular_id: int
    points: float                                # points conservés (net du coulissage)
    cascade: tuple[str, int | None, float] | None  # (division d'origine, remplaçant de sa place, points)


@dataclass
class SubstituteProposal:
    skater_id: int
    age_category: str                            # catégorie d'engagement
    gender: Gender
    titular_elsewhere: str | None                # ex. "D2 Novice F"
    covers: list[Cover]


@dataclass
class SlotCoverage:
    titular_id: int
    best_id: int | None
    best_points: float
    second_id: int | None
    second_points: float


Proposals = dict[str, tuple[list[SubstituteProposal], list[SlotCoverage]]]


def _best_option(c: Candidate, division: str, counts: Counter, removed: tuple[str, str],
                 refs: References, rules: Rules) -> tuple[float, str] | None:
    """Meilleure (points, âge) de `c` dans `division` après départ d'un titulaire `removed`."""
    best: tuple[float, str] | None = None
    for d, age, points in options(c, refs, rules):
        if d != division:
            continue
        key = (age, c.gender)
        if counts[key] - (1 if key == removed else 0) >= MAX_TITULARS_PER_CATEGORY:
            continue
        if best is None or points > best[0]:
            best = (points, age)
    return best


def propose_substitutes(candidates: list[Candidate], titulars: list[Entry],
                        refs: References, rules: Rules, max_per_division: int = 6
                        ) -> Proposals:
    starters: dict[int, Entry] = {}
    for e in titulars:
        if e.role == "titular":
            starters.setdefault(e.skater_id, e)
    by_id = {c.skater_id: c for c in candidates}

    def starter_points(e: Entry) -> float:
        c = by_id.get(e.skater_id)
        return (entry_points(c.score, e, refs) or 0.0) if c else 0.0

    counts: dict[str, Counter] = {
        d: Counter((e.age_category, e.gender) for e in starters.values() if e.division == d)
        for d in DIVISIONS}

    refills: dict[int, tuple[float, int | None]] = {}

    def refill(e: Entry) -> tuple[float, int | None]:
        """Meilleur non-titulaire pour reprendre la place du titulaire `e` (cascade)."""
        if e.skater_id not in refills:
            best: tuple[float, int | None] = (0.0, None)
            for c in candidates:
                if c.skater_id in starters:
                    continue
                o = _best_option(c, e.division, counts[e.division],
                                 (e.age_category, e.gender), refs, rules)
                if o and o[0] > best[0]:
                    best = (o[0], c.skater_id)
            refills[e.skater_id] = best
        return refills[e.skater_id]

    result: Proposals = {}
    for division in DIVISIONS:
        slots = [e for e in starters.values() if e.division == division]
        # recours : candidat -> titulaire -> (points nets, âge, cascade)
        rows: dict[int, dict[int, tuple[float, str, tuple[str, int | None, float] | None]]] = {}
        for c in candidates:
            own = starters.get(c.skater_id)
            if own is not None and DIVISIONS.index(own.division) <= DIVISIONS.index(division):
                continue  # même division, ou descente interdite
            row = {}
            for t in slots:
                o = _best_option(c, division, counts[division], (t.age_category, t.gender),
                                 refs, rules)
                if not o:
                    continue
                gain, age = o
                cascade = None
                if own is not None:
                    # Limite connue (heuristique à un niveau, comme le prototype) : le même
                    # non-titulaire peut servir de recomblement à plusieurs coulissages, et
                    # son apport est alors compté dans le gain de chacun.
                    refill_points, refill_id = refill(own)
                    gain = gain - starter_points(own) + refill_points
                    cascade = (own.division, refill_id, refill_points)
                row[t.skater_id] = (round(gain, 2), age, cascade)
            if row:
                rows[c.skater_id] = row

        def value(chosen: list[int]) -> float:
            total = 0.0
            for t in slots:
                v = sorted((rows[n].get(t.skater_id, (0.0,))[0] for n in chosen), reverse=True)
                v += [0.0, 0.0]
                total += max(0.0, v[0]) + SECOND_COVER_WEIGHT * max(0.0, v[1])
            return total

        chosen: list[int] = []
        for _ in range(max_per_division):
            base = value(chosen)
            best_id, best_gain = None, MIN_MARGINAL_GAIN
            for n in rows:
                if n in chosen:
                    continue
                g = value(chosen + [n]) - base
                if g > best_gain:
                    best_id, best_gain = n, g
            if best_id is None:
                break
            chosen.append(best_id)

        proposals: list[SubstituteProposal] = []
        for n in chosen:
            row = rows[n]
            ranked = sorted(row.items(), key=lambda kv: -kv[1][0])
            primary_age = ranked[0][1][1]
            own = starters.get(n)
            proposals.append(SubstituteProposal(
                skater_id=n,
                age_category=primary_age,
                gender=by_id[n].gender,  # type: ignore[arg-type]
                titular_elsewhere=(f"{own.division} {own.age_category} {own.gender}"
                                   if own else None),
                covers=[Cover(t_id, pts, cascade) for t_id, (pts, _age, cascade) in ranked
                        if pts > 0],
            ))

        coverage: list[SlotCoverage] = []
        for t in slots:
            opts = sorted(((rows[n][t.skater_id][0], n) for n in chosen
                           if t.skater_id in rows[n] and rows[n][t.skater_id][0] > 0),
                          key=lambda x: -x[0])
            coverage.append(SlotCoverage(
                titular_id=t.skater_id,
                best_id=opts[0][1] if opts else None,
                best_points=opts[0][0] if opts else 0.0,
                second_id=opts[1][1] if len(opts) > 1 else None,
                second_points=opts[1][0] if len(opts) > 1 else 0.0,
            ))
        result[division] = (proposals, coverage)
    return result


def as_entries(proposals: Proposals) -> list[Entry]:
    """Remplaçants proposés sous forme d'entrées de composition (rôle « substitute »)."""
    return [Entry(p.skater_id, division, p.age_category, p.gender, "substitute")
            for division, (props, _coverage) in proposals.items() for p in props]
