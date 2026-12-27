"""Persistent memory for Red Octopus AI.

Everything is stored in memory.json next to the code:
  - user profile (name, language)
  - facts the user teaches it
  - learned Q&A pairs (from /teach)
  - notes
  - conversation history (last 100 turns)

Memory survives restarts: it is loaded on start and saved after
every change.
"""

import json
import os

MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory.json")
MAX_HISTORY = 100

DEFAULT_DATA = {
    "user": {"name": None, "lang": "en"},
    "facts": {},
    "learned": {},
    "notes": [],
    "todos": [],
    "lessons": [],
    "history": [],
}


def _question_key(question):
    key = question.strip().lower()
    return key.rstrip("?").strip() or key


class Memory:
    """JSON-backed memory store."""

    def __init__(self, path=MEMORY_FILE):
        self.path = path
        self.data = self.load()

    @staticmethod
    def _normalize(data):
        if not isinstance(data, dict):
            raise TypeError("memory data must be a JSON object")
        merged = json.loads(json.dumps(DEFAULT_DATA))
        merged.update(data)
        merged["user"] = {**DEFAULT_DATA["user"], **(data.get("user") if isinstance(data.get("user"), dict) else {})}
        # Octo is English only — migrate any old Burmese setting.
        if merged["user"].get("lang") != "en":
            merged["user"]["lang"] = "en"
        name = merged["user"].get("name")
        merged["user"]["name"] = name.strip() if isinstance(name, str) and name.strip() else None
        merged["facts"] = data["facts"] if isinstance(data.get("facts"), dict) else {}
        merged["learned"] = {_question_key(q): a for q, a in data["learned"].items() if isinstance(a, str)} if isinstance(data.get("learned"), dict) else {}
        merged["notes"] = [n for n in data["notes"] if isinstance(n, str)] if isinstance(data.get("notes"), list) else []
        merged["todos"] = (
            [t for t in data["todos"] if isinstance(t, dict) and isinstance(t.get("text"), str) and t["text"].strip()]
            if isinstance(data.get("todos"), list) else []
        )
        merged["lessons"] = [x for x in data["lessons"] if isinstance(x, str)] if isinstance(data.get("lessons"), list) else []
        merged["history"] = (
            [t for t in data["history"] if isinstance(t, dict) and isinstance(t.get("role"), str) and isinstance(t.get("text"), str)][-MAX_HISTORY:]
            if isinstance(data.get("history"), list) else []
        )
        return merged

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return self._normalize(json.load(f))
        except (OSError, ValueError, TypeError, AttributeError):
            return json.loads(json.dumps(DEFAULT_DATA))

    def save(self):
        tmp_path = self.path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, self.path)
        self.write_memory_md()

    def write_memory_md(self):
        """Also keep a human-readable MEMORY.md next to memory.json.

        The user can read it (and edit it) like a notebook; the bot
        reads the JSON, but the Markdown file is the readable twin.
        """
        d = self.data
        lines = ["# Octo Memory", ""]
        lines.append("## About you")
        lines.append("- Name: %s" % (d["user"].get("name") or "(unknown)"))
        lines.append("- Language: %s" % d["user"].get("lang", "en"))
        lines.append("")
        lines.append("## Facts")
        if d["facts"]:
            for k, v in d["facts"].items():
                lines.append("- %s: %s" % (k, v))
        else:
            lines.append("- (none yet)")
        lines.append("")
        lines.append("## Learned answers")
        if d["learned"]:
            for q, a in d["learned"].items():
                lines.append("- Q: %s" % q)
                lines.append("  A: %s" % a)
        else:
            lines.append("- (none yet)")
        lines.append("")
        lines.append("## Notes")
        if d["notes"]:
            for n in d["notes"]:
                lines.append("- %s" % n)
        else:
            lines.append("- (none yet)")
        lines.append("")
        lines.append("## Todos")
        if d.get("todos"):
            for t in d["todos"]:
                mark = "x" if t.get("done") else " "
                lines.append("- [%s] %s" % (mark, t["text"]))
        else:
            lines.append("- (none yet)")
        lines.append("")
        lines.append("## Lessons")
        if d.get("lessons"):
            for lesson in d["lessons"]:
                lines.append("- %s" % lesson)
        else:
            lines.append("- (none yet)")
        lines.append("")
        path = os.path.join(os.path.dirname(os.path.abspath(self.path)), "MEMORY.md")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except OSError:
            pass

    # ------------------------------------------------------------------
    # user profile
    # ------------------------------------------------------------------
    def set_name(self, name):
        self.data["user"]["name"] = name.strip()
        self.save()

    def get_name(self):
        return self.data["user"].get("name")

    def set_lang(self, lang):
        if lang == "en":
            self.data["user"]["lang"] = lang
            self.save()
            return True
        return False

    def get_lang(self):
        return self.data["user"].get("lang", "en")

    # ------------------------------------------------------------------
    # facts
    # ------------------------------------------------------------------
    def remember_fact(self, key, value):
        key = key.strip()
        for old in [k for k in self.data["facts"] if k.lower() == key.lower()]:
            del self.data["facts"][old]
        self.data["facts"][key] = value.strip()
        self.save()

    def recall_fact(self, key):
        return self.data["facts"].get(key)

    def search_facts(self, keyword):
        kw = keyword.lower()
        return {k: v for k, v in self.data["facts"].items()
                if kw in k.lower() or kw in str(v).lower()}

    def forget_fact(self, keyword):
        kw = keyword.lower()
        removed = [k for k in self.data["facts"]
                   if kw in k.lower() or kw in str(self.data["facts"][k]).lower()]
        for k in removed:
            del self.data["facts"][k]
        if removed:
            self.save()
        return removed

    # ------------------------------------------------------------------
    # learned Q&A (from /teach)
    # ------------------------------------------------------------------
    def teach(self, question, answer):
        self.data["learned"][_question_key(question)] = answer.strip()
        self.save()

    def learned_answer(self, question):
        return self.data["learned"].get(_question_key(question))

    def forget_learned(self, keyword):
        kw = keyword.lower()
        removed = [q for q, a in self.data["learned"].items() if kw in q.lower() or kw in str(a).lower()]
        for q in removed:
            del self.data["learned"][q]
        if removed:
            self.save()
        return removed

    # ------------------------------------------------------------------
    # notes
    # ------------------------------------------------------------------
    def add_note(self, text):
        self.data["notes"].append(text.strip())
        self.save()
        return len(self.data["notes"])

    def list_notes(self):
        return list(self.data["notes"])

    # ------------------------------------------------------------------
    # conversation history
    # ------------------------------------------------------------------
    def add_turn(self, role, text):
        self.data["history"].append({"role": role, "text": text})
        self.data["history"] = self.data["history"][-MAX_HISTORY:]
        self.save()

    def recent_history(self, n=10):
        return self.data["history"][-n:] if n > 0 else []

    # ------------------------------------------------------------------
    # todos (persistent todo memory)
    # ------------------------------------------------------------------
    def add_todo(self, text):
        self.data.setdefault("todos", []).append({"text": text.strip(), "done": False})
        self.save()
        return len(self.data["todos"])

    def list_todos(self):
        return list(self.data.get("todos", []))

    def complete_todo(self, index):
        todos = self.data.get("todos", [])
        if 1 <= index <= len(todos):
            todos[index - 1]["done"] = True
            self.save()
            return todos[index - 1]["text"]
        return None

    def pending_todos(self):
        return [t for t in self.data.get("todos", []) if not t.get("done")]

    # ------------------------------------------------------------------
    # lessons (self-improvement notes from /improve)
    # ------------------------------------------------------------------
    def add_lesson(self, text):
        lessons = self.data.setdefault("lessons", [])
        if text not in lessons:
            lessons.append(text)
            self.save()
            return True
        return False

    def list_lessons(self):
        return list(self.data.get("lessons", []))

    # ------------------------------------------------------------------
    # checkpoints (save / rewind a session)
    # ------------------------------------------------------------------
    def checkpoint_dir(self):
        d = os.path.join(os.path.dirname(os.path.abspath(self.path)), "checkpoints")
        os.makedirs(d, exist_ok=True)
        return d

    def save_checkpoint(self, name):
        safe = "".join(c for c in name if c.isalnum() or c in ("-", "_")).strip().encode("utf-8")[:250].decode("utf-8", "ignore")
        safe = safe or "checkpoint"
        path = os.path.join(self.checkpoint_dir(), safe + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        return safe

    def list_checkpoints(self):
        d = self.checkpoint_dir()
        return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))

    def restore_checkpoint(self, name):
        safe = "".join(c for c in name if c.isalnum() or c in ("-", "_")).strip().encode("utf-8")[:250].decode("utf-8", "ignore") or "checkpoint"
        path = os.path.join(self.checkpoint_dir(), safe + ".json")
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                restored = self._normalize(json.load(f))
        except (OSError, ValueError, TypeError, AttributeError):
            return False
        self.data = restored
        self.save()
        return True

    def summary(self):
        return {
            "name": self.get_name(),
            "lang": self.get_lang(),
            "facts": len(self.data["facts"]),
            "learned": len(self.data["learned"]),
            "notes": len(self.data["notes"]),
            "todos": len(self.pending_todos()),
            "lessons": len(self.data.get("lessons", [])),
            "history_turns": len(self.data["history"]),
        }
