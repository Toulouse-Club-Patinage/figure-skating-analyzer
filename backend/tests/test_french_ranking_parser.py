import pytest

from app.services.french_ranking.parser import (
    NL_PREFIX,
    normalize_birth,
    parse_french_ranking,
    split_csv_line,
)


def test_split_csv_line_protege_les_virgules_entre_guillemets():
    assert split_csv_line('a,"b,c",d') == ["a", "b,c", "d"]


def test_normalize_birth_convertit_le_format_francais():
    assert normalize_birth("5/3/2010") == "2010-03-05"
    assert normalize_birth("") == ""
    assert normalize_birth("n/a") == ""


def test_parse_accepte_l_alias_filiere():
    csv = "Nom,Prénom,Licence,Club,Sexe,Naissance,Filière,Région\nDUPONT,Léa,123456,TOULOUSE,F,5/3/2010,Nationale,OCC"
    rows = parse_french_ranking(csv)
    assert len(rows) == 1
    assert rows[0].licence == "123456"
    assert rows[0].last == "DUPONT"
    assert rows[0].first == "Léa"
    assert rows[0].birth == "2010-03-05"
    assert rows[0].filiere_raw == "Nationale"


def test_parse_accepte_l_alias_categorie_ancienne_saison():
    csv = "Nom,Prénom,Licence,Club,Sexe,Naissance,Catégorie,Region\nDUPONT,Léa,123456,TOULOUSE,F,5/3/2010,Nationale,OCC"
    rows = parse_french_ranking(csv)
    assert rows[0].filiere_raw == "Nationale"


def test_parse_ignore_les_lignes_sans_licence_numerique():
    csv = "Nom,Prénom,Licence,Club\nDUPONT,Léa,ABC,X\nMARTIN,Tom,7890,X"
    rows = parse_french_ranking(csv)
    assert [r.licence for r in rows] == ["7890"]


def test_parse_normalise_le_sexe():
    csv = "Nom,Prénom,Licence,Club,Sexe\nA,B,1,X,Homme\nC,D,2,X,Dame"
    rows = parse_french_ranking(csv)
    assert [r.sex for r in rows] == ["M", "F"]


def test_parse_leve_si_entete_obligatoire_absent():
    with pytest.raises(ValueError):
        parse_french_ranking("Foo,Bar\n1,2")


def test_nl_prefix_marque_les_sans_licence_competition():
    csv = f"Nom,Prénom,Licence,Club\nA,B,1,{NL_PREFIX}TOULOUSE"
    rows = parse_french_ranking(csv)
    assert rows[0].club_name.startswith(NL_PREFIX)


def test_parse_club_sous_un_second_en_tete_prenom():
    """Feuille 2026-2027 : la colonne du club est intitulée « Prénom » (en double)."""
    csv = ("Cl. Gal,Nom,Prénom,Prénom,Région,Naissance,Sexe,Licence,Filière\n"
           "1,DUPONT,Léa,Club Fictif De Patinage,OCC,5/3/2010,F,123456,Fédéral")
    [row] = parse_french_ranking(csv)
    assert row.first == "Léa"
    assert row.club_name == "Club Fictif De Patinage"
    assert row.filiere_raw == "Fédéral"


def test_parse_leve_si_colonne_club_introuvable():
    """Sans club, personne n'appartient au club : refuser plutôt que remplacer le cache."""
    with pytest.raises(ValueError):
        parse_french_ranking("Nom,Prénom,Licence,Sexe\nA,B,1,F")
