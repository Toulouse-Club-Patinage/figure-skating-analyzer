"""Lecture des corps de requête France Clubs : composition et scores ajustés.

Les erreurs sont des ValueError en français (la route les traduit en 400).
"""

from __future__ import annotations

from typing import Any

from app.services.france_clubs.types import AGES, DIVISIONS, Entry

_ENTRY_FIELDS = ("skater_id", "division", "age_category", "gender", "role")
_ROLES = ("titular", "substitute")


def parse_composition(raw: Any) -> list[Entry]:
    """Composition reçue → entrées du noyau ; ValueError en français si elle est mal formée."""
    if not isinstance(raw, list):
        raise ValueError("La composition doit être une liste d'entrées.")
    out: list[Entry] = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Entrée n° {i} de la composition : objet attendu.")
        missing = [f for f in _ENTRY_FIELDS if f not in item]
        if missing:
            raise ValueError(f"Entrée n° {i} de la composition : champ(s) manquant(s) "
                       f"{', '.join(missing)}.")
        sid = item["skater_id"]
        if not isinstance(sid, int) or isinstance(sid, bool):
            raise ValueError(f"Entrée n° {i} de la composition : identifiant de patineur invalide.")
        if item["division"] not in DIVISIONS:
            raise ValueError(f"Entrée n° {i} de la composition : division inconnue "
                       f"{item['division']!r} (D1, D2 ou D3).")
        if item["age_category"] not in AGES:
            raise ValueError(f"Entrée n° {i} de la composition : catégorie d'âge inconnue "
                       f"{item['age_category']!r}.")
        if item["gender"] not in ("F", "H"):
            raise ValueError(f"Entrée n° {i} de la composition : sexe inconnu "
                       f"{item['gender']!r} (F ou H).")
        if item["role"] not in _ROLES:
            raise ValueError(f"Entrée n° {i} de la composition : rôle inconnu "
                       f"{item['role']!r} (titular ou substitute).")
        out.append(Entry(sid, item["division"], item["age_category"], item["gender"],
                         item["role"]))
    return out


def parse_score_overrides(raw: Any) -> dict[int, float | None]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("Les scores ajustés doivent être un objet {identifiant: score}.")
    out: dict[int, float | None] = {}
    for key, value in raw.items():
        try:
            sid = int(key)
        except (TypeError, ValueError):
            raise ValueError(f"Scores ajustés : identifiant de patineur invalide {key!r}.") from None
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or value < 0):
            raise ValueError("Le score ajusté doit être un nombre positif ou null.")
        out[sid] = float(value) if value is not None else None
    return out
