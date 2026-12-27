# mcp-memory

Serveur **MCP (Model Context Protocol)** local ultra-léger en Python (`FastMCP` + `SQLite FTS5`) servant de mémoire externe persistante pour des assistants IA (Claude Desktop, Claude Code, etc.).

## Pourquoi ce projet ?
Les conversations longues coûtent cher en tokens et finissent par perdre le fil. `mcp-memory` stocke uniquement des **faits atomiques** (≤ 200 caractères) dans une base SQLite locale indexée en plein texte (FTS5), pour que l'IA retrouve le bon contexte en quelques lignes.

Le gain apparaît surtout quand on **ouvre une nouvelle conversation** au lieu de prolonger une longue : dans une même conversation, l'historique reste envoyé et les outils s'y ajoutent.

## Fonctionnalités & garde-fous
- **Recherche FTS5 + fallback `LIKE`** : `sanitize_fts_query` neutralise les caractères spéciaux (`-`, `*`, `"`, `?`), et la recherche bascule en `LIKE` si le plein texte échoue ou ne renvoie rien.
- **Pluriels et suffixes tolérés** : « couleurs » trouve « couleur ». Les mots de moins de 4 lettres restent exacts.
- **Anti-trou sémantique** : au moins 3 tags (synonymes) obligatoires à chaque sauvegarde.
- **Anti-doublons & anti-bloat** : paramètre `replaces_id` pour mettre à jour un fait existant, limite de **100 faits par projet** et **200 caractères max** par résumé.
- **Noms de projet insensibles à la casse** : `Wakto` et `wakto` désignent le même projet.
- **Concurrence SQLite** : mode `WAL` et `timeout=10.0`.
- **Synchronisation automatique** : triggers SQLite pour garder `memories_fts` aligné avec `memories`.

## Outils MCP exposés
| Outil | Rôle |
|---|---|
| `save_fact(project, category, tags, summary, replaces_id=None)` | Enregistre ou met à jour un fait compact (≤ 200 car., ≥ 3 tags). |
| `search_memory(query, project=None)` | Recherche FTS5 classée par BM25 avec fallback `LIKE` (10 résultats max). |
| `get_project_index(project)` | Liste tous les faits d'un projet. Coûteux en tokens sur un projet plein. |
| `delete_fact(fact_id)` | Supprime un fait par son identifiant. |

## Installation (macOS / Linux)
```bash
git clone https://github.com/adamdrabo/mcp-memory.git
cd mcp-memory
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`mcp` est limité à la version 1.x : la version 2 a renommé `FastMCP` et ferait planter le serveur.

## Configuration

### Claude Desktop (macOS)
Settings → Developer → **Edit Config** ouvre `~/Library/Application Support/Claude/claude_desktop_config.json`. Ajoutez-y, avec des chemins absolus (sans `~`) :

```json
{
  "mcpServers": {
    "mcp-memory": {
      "command": "/CHEMIN/VERS/mcp-memory/.venv/bin/python",
      "args": ["/CHEMIN/VERS/mcp-memory/server.py"]
    }
  }
}
```

Quittez complètement Claude (Cmd+Q), puis rouvrez-le. Journaux : `~/Library/Logs/Claude/`.

### Claude Code
Depuis le dossier du projet :

```bash
claude mcp add --scope user mcp-memory -- "$PWD/.venv/bin/python" "$PWD/server.py"
```

## Mesurer les tokens
```bash
.venv/bin/python stats.py
```

Compare les tokens réellement utilisés par question dans les sessions Claude Code locales, selon qu'elles ont lu la mémoire ou non. `--dossier wakto` limite la comparaison à un projet, ce qui la rend plus juste.

- Le script lit les journaux de `~/.claude/projects` sur votre machine. Il n'envoie rien et n'affiche que des nombres.
- Il ne voit ni les chats classiques, ni les sessions cloud.
- L'écart est une estimation : le nombre de tokens qu'une même tâche aurait coûté sans la mémoire ne peut pas être connu.
- Les tokens relus depuis le cache coûtent bien moins cher que les nouveaux.
- Claude Code supprime ses journaux après 30 jours par défaut.

## Tests
```bash
.venv/bin/pip install pytest
.venv/bin/pytest
```
