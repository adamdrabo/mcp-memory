"""Compare les tokens des sessions Claude Code avec et sans mcp-memory.

Lit les journaux locaux de Claude Code et n'affiche que des nombres : aucun
appel réseau, aucun contenu de conversation. Le format de ces journaux est
interne à Claude Code et peut changer d'une version à l'autre.
"""

import argparse
import json
import os
from dataclasses import dataclass
from pathlib import Path
from statistics import median

SERVER_NAME = "mcp-memory"
READ_TOOLS = ("search_memory", "get_project_index")
MIN_SESSIONS = 5
CHARS_PER_TOKEN = 3.5  # Ordre de grandeur, pour les résultats de la mémoire seulement.


@dataclass
class Session:
    questions: int = 0
    new: int = 0
    cached: int = 0
    written: int = 0
    calls: int = 0
    memory_calls: int = 0
    memory_chars: int = 0
    read_memory: bool = False

    @property
    def total(self) -> int:
        return self.new + self.cached + self.written


def _is_question(entry: dict) -> bool:
    if entry.get("isMeta") or entry.get("isSidechain"):
        return False
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("kind") != "human":
        return False
    content = entry["message"].get("content")
    if isinstance(content, list):
        if any(block.get("type") == "tool_result" for block in content):
            return False
        content = " ".join(block.get("text", "") for block in content)
    return not str(content).lstrip().startswith(("<local-command", "<command-", "<bash-"))


def _read_entries(path: Path):
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("message"), dict):
                yield entry


def load_sessions(root: Path, folder: str = "") -> list[Session]:
    sessions: dict[str, Session] = {}
    # Une session reprise peut recopier son historique, et une réponse occupe
    # plusieurs lignes qui répètent les mêmes tokens : ne compter qu'une fois.
    seen: set[str] = set()
    files = [p for p in root.glob("**/*.jsonl") if folder.lower() in str(p.relative_to(root)).lower()]
    for path in sorted(files, key=lambda p: p.stat().st_mtime):
        is_subagent = path.parent.name == "subagents"
        session_id = path.parent.parent.name if is_subagent else path.stem
        session = sessions.setdefault(session_id, Session())
        memory_ids: set[str] = set()
        for entry in _read_entries(path):
            uuid = entry.get("uuid")
            if uuid in seen:
                continue
            if uuid:
                seen.add(uuid)
            message = entry["message"]
            content = message.get("content")
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []

            if entry.get("type") == "user":
                if not is_subagent and _is_question(entry):
                    session.questions += 1
                for block in blocks:
                    if block.get("type") == "tool_result" and block.get("tool_use_id") in memory_ids:
                        result = block.get("content") or ""
                        if isinstance(result, list):
                            result = "".join(b.get("text", "") for b in result)
                        session.memory_chars += len(result)

            elif entry.get("type") == "assistant":
                for block in blocks:
                    name = block.get("name") or ""
                    if block.get("type") == "tool_use" and SERVER_NAME in name:
                        memory_ids.add(block["id"])
                        session.memory_calls += 1
                        session.read_memory |= name.endswith(READ_TOOLS)
                usage = message.get("usage")
                if not usage or message.get("id") in seen:
                    continue
                seen.add(message.get("id"))
                session.new += (usage.get("input_tokens") or 0) + (
                    usage.get("cache_creation_input_tokens") or 0
                )
                session.cached += usage.get("cache_read_input_tokens") or 0
                session.written += usage.get("output_tokens") or 0
                session.calls += 1
    return [s for s in sessions.values() if s.questions and s.calls]


def _number(value: float) -> str:
    return f"{round(value):,}".replace(",", " ")


def report(sessions: list[Session]) -> str:
    if not sessions:
        return "Aucune session trouvée."
    groups = [
        [s for s in sessions if s.read_memory],
        [s for s in sessions if not s.read_memory],
    ]
    rows = [
        ("Nouveaux tokens envoyés", lambda s: s.new / s.questions),
        ("Tokens relus (cache)", lambda s: s.cached / s.questions),
        ("Tokens écrits par Claude", lambda s: s.written / s.questions),
        ("TOTAL", lambda s: s.total / s.questions),
    ]
    lines = [
        f"{'Médiane par question':<26}{'Avec mémoire':>14}{'Sans mémoire':>14}{'Écart':>9}",
        f"{'Sessions':<26}{len(groups[0]):>14}{len(groups[1]):>14}",
    ]
    gap = 0.0
    for label, value in rows:
        middles = [median(map(value, group)) if group else None for group in groups]
        cells = "".join(f"{'-' if m is None else _number(m):>14}" for m in middles)
        percent = ""
        if None not in middles and middles[1]:
            gap = middles[1] - middles[0]
            percent = f"{-gap / middles[1]:+.0%}".replace("%", " %")
        lines.append(f"{label:<26}{cells}{percent:>9}")

    calls = sum(s.memory_calls for s in sessions)
    tokens = sum(s.memory_chars for s in sessions) / CHARS_PER_TOKEN
    lines += ["", f"Résultats renvoyés par la mémoire : environ {_number(tokens)} tokens en {calls} appel(s)."]

    if min(map(len, groups)) < MIN_SESSIONS:
        lines.append(
            f"Pas encore de conclusion : il faut au moins {MIN_SESSIONS} sessions avec "
            f"et {MIN_SESSIONS} sans mémoire."
        )
    else:
        questions = sum(s.questions for s in groups[0])
        word = "économisés" if gap >= 0 else "dépensés en plus"
        lines += [
            f"Estimation : {_number(abs(gap) * questions)} tokens {word} sur {questions} question(s).",
            "C'est un écart observé, pas une preuve : des tâches différentes coûtent différemment.",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tokens des sessions avec et sans mcp-memory.")
    parser.add_argument("--dossier", default="", help="ne garder que les dossiers contenant ce nom")
    args = parser.parse_args()
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    print(report(load_sessions(config / "projects", args.dossier)))


if __name__ == "__main__":
    main()
