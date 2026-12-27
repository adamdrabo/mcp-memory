import json

from stats import load_sessions, report


def question(uuid, text="bonjour", **extra):
    return {"type": "user", "uuid": uuid, "message": {"content": text}, **extra}


def answer(uuid, message_id, tokens=(10, 20, 300, 5), tool=None):
    new, created, cached, written = tokens
    content = [{"type": "tool_use", "id": "t1", "name": tool}] if tool else [{"type": "text", "text": "ok"}]
    usage = {
        "input_tokens": new,
        "cache_creation_input_tokens": created,
        "cache_read_input_tokens": cached,
        "output_tokens": written,
    }
    return {"type": "assistant", "uuid": uuid, "message": {"id": message_id, "content": content, "usage": usage}}


def write(root, name, *entries):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\nligne abîmée\n", encoding="utf-8")


def test_repeated_usage_is_counted_once(tmp_path):
    write(tmp_path, "p/s.jsonl", question("u1"), answer("a1", "m1"), answer("a2", "m1"))
    [session] = load_sessions(tmp_path)
    assert (session.new, session.cached, session.written, session.calls) == (30, 300, 5, 1)


def test_only_human_messages_are_questions(tmp_path):
    result = [{"type": "tool_result", "tool_use_id": "x", "content": "r"}]
    write(
        tmp_path, "p/s.jsonl",
        question("u1"),
        question("u2", isMeta=True),
        question("u3", "<command-name>/clear</command-name>"),
        question("u4", origin={"kind": "task-notification"}),
        question("u5", result),
        answer("a1", "m1"),
    )
    assert load_sessions(tmp_path)[0].questions == 1


def test_memory_use_is_detected_and_measured(tmp_path):
    result = [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "x" * 35}]}]
    write(
        tmp_path, "p/s.jsonl",
        question("u1"), answer("a1", "m1", tool="mcp__mcp-memory__search_memory"), question("u2", result),
    )
    write(tmp_path, "p/save.jsonl", question("u3"), answer("a3", "m3", tool="mcp__mcp-memory__save_fact"))
    read, save = sorted(load_sessions(tmp_path), key=lambda s: s.memory_chars, reverse=True)
    assert read.read_memory and read.memory_chars == 35
    assert not save.read_memory and save.memory_calls == 1


def test_subagent_tokens_go_to_the_parent(tmp_path):
    write(tmp_path, "p/s.jsonl", question("u1"), answer("a1", "m1"))
    write(tmp_path, "p/s/subagents/agent-1.jsonl", question("u2"), answer("a2", "m2"))
    [session] = load_sessions(tmp_path)
    assert (session.questions, session.calls) == (1, 2)


def test_folder_filter(tmp_path):
    write(tmp_path, "-Users-moi-wakto/a.jsonl", question("u1"), answer("a1", "m1"))
    write(tmp_path, "-Users-moi-autre/b.jsonl", question("u2"), answer("a2", "m2"))
    assert len(load_sessions(tmp_path, "Wakto")) == 1


def fill(root, count, memory_tokens, plain_tokens):
    for i in range(count):
        write(root, f"p/m{i}.jsonl", question(f"mu{i}"),
              answer(f"ma{i}", f"mm{i}", (memory_tokens, 0, 0, 0), "mcp__mcp-memory__search_memory"))
        write(root, f"p/s{i}.jsonl", question(f"su{i}"), answer(f"sa{i}", f"sm{i}", (plain_tokens, 0, 0, 0)))


def test_report_waits_for_enough_sessions(tmp_path):
    fill(tmp_path, 4, 600, 1000)
    text = report(load_sessions(tmp_path))
    assert "Pas encore de conclusion" in text and "Estimation" not in text


def test_report_shows_savings(tmp_path):
    fill(tmp_path, 5, 600, 1000)
    text = report(load_sessions(tmp_path))
    assert "-40 %" in text and "2 000 tokens économisés sur 5 question(s)" in text


def test_report_shows_losses(tmp_path):
    fill(tmp_path, 5, 1500, 1000)
    text = report(load_sessions(tmp_path))
    assert "+50 %" in text and "2 500 tokens dépensés en plus" in text


def test_report_without_sessions(tmp_path):
    assert report(load_sessions(tmp_path)) == "Aucune session trouvée."
