from server import sanitize_fts_query


def test_sanitize_fts_query() -> None:
    assert sanitize_fts_query("c++ / sqlite-fts5?") == '"c" OR "sqlite"* OR "fts5"*'
    assert sanitize_fts_query('  "wakto*" --test  ') == '"wakto"* OR "test"*'
    assert sanitize_fts_query("   ---   ") == ""


def test_plurals_are_reduced() -> None:
    assert sanitize_fts_query("couleurs") == '"couleur"*'
    assert sanitize_fts_query("jeux") == '"jeu"*'
    assert sanitize_fts_query("express") == '"express"*'
