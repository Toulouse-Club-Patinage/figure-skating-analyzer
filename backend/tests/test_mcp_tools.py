import pytest
import pytest_asyncio

from app.models.competition import Competition
from app.models.score import Score
from app.models.skater import Skater
from tests.mcp_helpers import issue_test_tokens, mcp_call, tool_json

EXPECTED_TOOLS = {
    "whoami", "list_my_skaters", "search_skaters", "get_skater", "get_skater_scores",
    "get_skater_elements", "get_skater_category_results", "get_skater_seasons", "list_seasons",
    "list_competitions", "get_competition", "get_score_elements", "get_team_scores",
    "club_progression_ranking", "club_benchmarks", "club_element_mastery", "competition_club_analysis",
    "get_import_job", "import_competitions", "list_competition_categories", "list_category_scores",
    "france_clubs_reference_scores", "france_clubs_ideal_team",
}
WRITE_TOOLS = {"import_competitions"}


@pytest_asyncio.fixture
async def scored(db_session, skater_user_with_skater):
    _, _, linked = skater_user_with_skater
    other = Skater(first_name="Bob", last_name="Martin", club="TestClub")
    comp = Competition(name="Comp", url="http://example.com/tools", season="2025-2026")
    db_session.add_all([other, comp])
    await db_session.flush()
    s1 = Score(competition_id=comp.id, skater_id=linked.id, segment="FS", total_score=40.5,
               category="R1 Minime Femme", elements=[{"name": "2A", "goe": 0.5}], pdf_path="/nowhere.pdf")
    s2 = Score(competition_id=comp.id, skater_id=other.id, segment="FS", total_score=38.0,
               category="R1 Minime Femme", elements=[])
    sp = Score(competition_id=comp.id, skater_id=other.id, segment="SP", total_score=20.0,
               category="R1 Minime Femme", elements=[])
    db_session.add_all([s1, s2, sp])
    await db_session.commit()
    return comp, linked, other, s1, s2


async def _token(oauth_provider, user):
    return (await issue_test_tokens(oauth_provider, user)).access_token


async def call(mcp_http, token, name, **arguments):
    return await mcp_call(mcp_http, token, "tools/call", {"name": name, "arguments": arguments})


async def test_tools_listed_read_only(mcp_http, oauth_provider, admin_user):
    token = await _token(oauth_provider, admin_user[0])
    tools = (await mcp_call(mcp_http, token, "tools/list"))["tools"]
    assert {t["name"] for t in tools} == EXPECTED_TOOLS
    assert all(t["annotations"]["readOnlyHint"] is (t["name"] not in WRITE_TOOLS) for t in tools)


async def test_glossary_resource(mcp_http, oauth_provider, reader_user):
    token = await _token(oauth_provider, reader_user[0])
    res = await mcp_call(mcp_http, token, "resources/read", {"uri": "skatelab://glossaire"})
    assert "GOE" in res["contents"][0]["text"]


async def test_admin_sees_all_skaters(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "search_skaters", query="a"))
    assert page["total"] >= 2


async def test_skater_scores_trimmed(mcp_http, oauth_provider, skater_user_with_skater, scored):
    user, _, linked = skater_user_with_skater
    token = await _token(oauth_provider, user)
    page = tool_json(await call(mcp_http, token, "get_skater_scores", skater_id=linked.id))
    assert page["total"] == 1
    item = page["items"][0]
    assert "pdf_url" not in item and "elements" not in item


async def test_skater_can_read_linked_only(mcp_http, oauth_provider, skater_user_with_skater, scored):
    user, _, linked = skater_user_with_skater
    _, _, other, s1, s2 = scored
    token = await _token(oauth_provider, user)

    assert tool_json(await call(mcp_http, token, "list_my_skaters"))[0]["id"] == linked.id
    assert tool_json(await call(mcp_http, token, "get_skater", skater_id=linked.id))["id"] == linked.id
    assert tool_json(await call(mcp_http, token, "get_score_elements", score_id=s1.id))
    # Compétitions où un patineur lié a un résultat : visibles (droits hérités des routes).
    comps = tool_json(await call(mcp_http, token, "list_competitions"))
    assert [c["id"] for c in comps["items"]] == [scored[0].id]
    assert tool_json(await call(mcp_http, token, "get_competition", competition_id=scored[0].id))["id"] == scored[0].id

    for name, args in [
        ("get_skater", {"skater_id": other.id}),
        ("get_skater_scores", {"skater_id": other.id}),
        ("get_skater_elements", {"skater_id": other.id}),
        ("get_skater_category_results", {"skater_id": other.id}),
        ("get_skater_seasons", {"skater_id": other.id}),
        ("get_score_elements", {"score_id": s2.id}),
        ("search_skaters", {"query": "Bob"}),
        ("get_team_scores", {"competition_id": scored[0].id}),
        ("club_progression_ranking", {}),
        ("club_element_mastery", {}),
        ("club_benchmarks", {"skating_level": "R1", "age_group": "Minime", "gender": "F"}),
        ("competition_club_analysis", {"competition_id": scored[0].id}),
    ]:
        result = await call(mcp_http, token, name, **args)
        assert result["isError"] is True, name
        assert "Accès refusé" in result["content"][0]["text"], name


async def test_limit_is_capped(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "search_skaters", query="", limit=1))
    assert page["returned"] == 1 and page["total"] >= 2


async def test_list_competition_categories_tool(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    rows = tool_json(await call(mcp_http, token, "list_competition_categories", competition_id=scored[0].id))
    assert len(rows) == 1
    assert rows[0]["skater_count"] == 2


async def test_list_category_scores_tool(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "list_category_scores", competition_id=scored[0].id,
                                category="R1 Minime Femme", segment="FS"))
    assert page["total"] == 2
    assert all("elements" not in r and "pdf_url" not in r for r in page["items"])


async def test_list_category_scores_segment_alias(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    kwargs = {"competition_id": scored[0].id, "category": "R1 Minime Femme"}
    libre = tool_json(await call(mcp_http, token, "list_category_scores", segment="libre", **kwargs))
    assert libre["total"] == 2 and {r["segment"] for r in libre["items"]} == {"FS"}
    court = tool_json(await call(mcp_http, token, "list_category_scores", segment="Court", **kwargs))
    assert {r["segment"] for r in court["items"]} == {"SP"}
    assert tool_json(await call(mcp_http, token, "list_category_scores", **kwargs))["total"] == 3


async def test_list_category_scores_skater_scope(mcp_http, oauth_provider, skater_user_with_skater, db_session,
                                                 scored):
    user, _, _ = skater_user_with_skater
    other_comp = Competition(name="Autre", url="http://example.com/other", season="2025-2026")
    db_session.add(other_comp)
    await db_session.flush()
    bob = scored[2]
    db_session.add(Score(competition_id=other_comp.id, skater_id=bob.id, segment="FS", total_score=30.0,
                         category="R1 Minime Femme", elements=[]))
    await db_session.commit()
    token = await _token(oauth_provider, user)
    page = tool_json(await call(mcp_http, token, "list_category_scores", competition_id=other_comp.id,
                                category="R1 Minime Femme"))
    assert page["total"] == 0


async def test_france_clubs_reference_tool(mcp_http, oauth_provider, reader_user, scored):
    token = await _token(oauth_provider, reader_user[0])
    result = tool_json(await call(mcp_http, token, "france_clubs_reference_scores", season="2025-2026"))
    assert "categories" in result and "rules" in result


async def test_france_clubs_reference_tool_skater(mcp_http, oauth_provider, skater_user_with_skater, scored):
    token = await _token(oauth_provider, skater_user_with_skater[0])
    result = await call(mcp_http, token, "france_clubs_reference_scores", season="2025-2026")
    assert result["isError"] is True
    assert "Accès refusé" in result["content"][0]["text"]


async def test_list_competitions_type_filter(mcp_http, oauth_provider, admin_user, db_session, scored):
    db_session.add(Competition(name="TDF", url="http://example.com/tdf", season="2025-2026",
                               competition_type="tdf"))
    await db_session.commit()
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "list_competitions", competition_type="tdf"))
    assert page["total"] == 1 and page["items"][0]["name"] == "TDF"


async def test_france_clubs_reference_invalid_season_message(mcp_http, oauth_provider, reader_user, scored):
    token = await _token(oauth_provider, reader_user[0])
    result = await call(mcp_http, token, "france_clubs_reference_scores", season="2026")
    assert result["isError"] is True
    assert "Saison invalide" in result["content"][0]["text"]


@pytest.mark.parametrize("segment", ["free", "  X  "])
async def test_list_category_scores_unknown_segment(mcp_http, oauth_provider, admin_user, scored, segment):
    token = await _token(oauth_provider, admin_user[0])
    result = await call(mcp_http, token, "list_category_scores", competition_id=scored[0].id,
                        category="R1 Minime Femme", segment=segment)
    assert result["isError"] is True
    assert "Segment inconnu" in result["content"][0]["text"]


async def test_list_category_scores_blank_segment_means_all(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "list_category_scores", competition_id=scored[0].id,
                                category="R1 Minime Femme", segment="  "))
    assert page["total"] == 3


async def test_list_competitions_type_filter_case_insensitive(mcp_http, oauth_provider, admin_user, db_session,
                                                               scored):
    db_session.add(Competition(name="TDF", url="http://example.com/tdf2", season="2025-2026",
                               competition_type="tdf"))
    await db_session.commit()
    token = await _token(oauth_provider, admin_user[0])
    page = tool_json(await call(mcp_http, token, "list_competitions", competition_type="TDF"))
    assert page["total"] == 1 and page["items"][0]["name"] == "TDF"


async def test_france_clubs_ideal_team_tool(mcp_http, oauth_provider, admin_user, scored):
    token = await _token(oauth_provider, admin_user[0])
    result = tool_json(await call(mcp_http, token, "france_clubs_ideal_team", season="2026-2027"))
    assert {"composition", "total", "shortfalls", "substitutes", "evaluation"} <= set(result)


async def test_france_clubs_ideal_team_tool_skater(mcp_http, oauth_provider, skater_user_with_skater,
                                                   scored):
    token = await _token(oauth_provider, skater_user_with_skater[0])
    result = await call(mcp_http, token, "france_clubs_ideal_team", season="2026-2027")
    assert result["isError"] is True
    assert "Accès refusé" in result["content"][0]["text"]


async def test_france_clubs_ideal_team_invalid_season(mcp_http, oauth_provider, reader_user, scored):
    token = await _token(oauth_provider, reader_user[0])
    result = await call(mcp_http, token, "france_clubs_ideal_team", season="2026")
    assert result["isError"] is True
    assert "Saison invalide" in result["content"][0]["text"]
