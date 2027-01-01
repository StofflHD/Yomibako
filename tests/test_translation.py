import ast
import json
from pathlib import Path

from yomibako.anilist import GENRES, STATUS
from yomibako.tags import LABELS

ROOT = Path(__file__).parent.parent
# Nur auf der Kommandozeile oder im Protokoll zu sehen
INTERNAL = {"cli.py", "config.py", "db.py"}


def text_of(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(p.value if isinstance(p, ast.Constant) else "{0}" for p in node.values)
    return None


def messages():
    for file in (ROOT / "yomibako").glob("*.py"):
        if file.name in INTERNAL:
            continue
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", ""))
                if name.endswith(("Error", "Exception")):
                    for text in filter(None, map(text_of, node.args)):
                        yield f"{file.name}: {text}", text
            elif isinstance(node, ast.FunctionDef) and node.name == "explain":
                for part in ast.walk(node):
                    if isinstance(part, ast.Return) and (text := text_of(part.value)):
                        yield f"{file.name}: {text}", text
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values, strict=True):
                    # Auch Tabellen „Fehlernummer: Meldung“
                    listed = isinstance(getattr(key, "value", None), int) or isinstance(
                        key, ast.Name
                    )
                    if (listed or text_of(key) == "detail") and (text := text_of(value)):
                        yield f"{file.name}: {text}", text


def test_every_message_has_an_english_version():
    english = json.loads((ROOT / "frontend/src/lib/en-server.json").read_text())
    found = list(messages())
    assert len(found) > 80
    assert [where for where, text in found if text not in english] == []
    assert [text for text in [*GENRES.values(), *STATUS.values()] if text not in english] == []
    labels = {"Der Name", "Der Ordnername", *LABELS.values(), *GENRES.values(), *STATUS.values()}
    assert set(english) - {text for _, text in found} - labels == set()
