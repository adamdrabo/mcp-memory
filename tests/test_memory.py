import asyncio

import pytest

import server


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Chaque test utilise une base temporaire, jamais la vraie memory.db."""
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "test.db")
    server.init_db()


def save(project="wakto", tags="couleur theme interface", summary="Le mode sombre est actif."):
    return server.save_fact(project, "ui", tags, summary)


@pytest.mark.parametrize("query", ["couleur", "couleurs", "COULEURS", "thème"])
def test_search_finds_variants(query):
    save()
    assert "mode sombre" in server.search_memory(query)


def test_short_words_stay_exact():
    save()
    assert server.search_memory("cou") != "Aucun souvenir trouvé."  # trouvé par le repli LIKE
    assert server.sanitize_fts_query("cou") == '"cou"'


def test_project_name_ignores_case():
    save(project="Wakto")
    save(project=" wakto ")
    assert len(server.get_project_index("WAKTO").splitlines()) == 2
    assert "mode sombre" in server.search_memory("couleur", project="WAKTO")


def test_old_project_names_are_migrated():
    with server.get_connection() as conn:
        conn.execute(
            "INSERT INTO memories (project, category, tags, content) VALUES (?, ?, ?, ?)",
            ("Wakto", "db", "a b c", "Ancien fait."),
        )
    server.init_db()
    assert "Ancien fait." in server.get_project_index("wakto")
    assert "[wakto/db]" in server.search_memory("ancien")


def test_limits_update_and_delete():
    assert save(tags="un deux").startswith("Erreur")
    assert save(summary="x" * 201).startswith("Erreur")
    save()
    server.save_fact("wakto", "ui", "couleur theme clair", "Le mode clair est actif.", replaces_id=1)
    assert "mode clair" in server.search_memory("couleur")
    assert "sombre" not in server.search_memory("couleur")
    server.delete_fact(1)
    assert server.search_memory("couleur") == "Aucun souvenir trouvé."


def test_every_tool_has_a_description():
    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 4
    assert all(tool.description for tool in tools)
