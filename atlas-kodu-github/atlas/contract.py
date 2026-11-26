"""Deterministic validation of snapshots and analysis descriptions (analysis-v1)."""
import json
from pathlib import Path

from .sources import lines, source_hash

ROOT = Path(__file__).parent
SCHEMA = json.loads((ROOT / "contracts/analysis-v1.json").read_text(encoding="utf8"))
SECTIONS = ("areas", "entries", "cards", "hypotheses")

def check(node, rule, at):
    if "$ref" in rule:
        return check(node, SCHEMA["$defs"][rule["$ref"].split("/")[-1]], at)
    kind = {"object": dict, "array": list, "string": str, "integer": int}[rule["type"]]
    if type(node) is not kind or ("const" in rule and node != rule["const"]):
        raise ValueError(f"{at}: nieprawidłowy typ lub wersja")
    if kind is dict:
        if set(node) != set(rule["required"]):
            raise ValueError(f"{at}: wymagane dokładnie pola {', '.join(rule['required'])}")
        for key, value in node.items():
            check(value, rule["properties"][key], f"{at}.{key}")
    elif kind is list:
        if not rule.get("minItems", 0) <= len(node) <= rule["maxItems"]:
            raise ValueError(f"{at}: nieprawidłowa liczba elementów")
        for index, value in enumerate(node):
            check(value, rule["items"], f"{at}[{index}]")
    elif kind is str:
        if not node.strip() or not rule["minLength"] <= len(node) <= rule.get("maxLength", float("inf")):
            raise ValueError(f"{at}: pusta lub zbyt długa wartość")
    elif node < rule.get("minimum", node):
        raise ValueError(f"{at}: numer linii musi być dodatni")

def validate_snapshot(snap):
    if not isinstance(snap, dict) or snap.get("version") != 1 or not isinstance(snap.get("files"), dict):
        raise ValueError("Niepoprawny plik migawki.")
    if not all(isinstance(snap.get(k), str) for k in ("name", "hash", "origin")) or not isinstance(snap.get("omitted"), dict):
        raise ValueError("Brak metadanych migawki.")
    if not snap["files"] or not all(isinstance(p, str) and isinstance(t, str) for p, t in snap["files"].items()):
        raise ValueError("Niepoprawne źródła migawki.")
    if source_hash(snap["files"]) != snap["hash"]:
        raise ValueError("Treść migawki nie zgadza się z jej skrótem.")

def validate(analysis, snap, seen=None):
    check(analysis, SCHEMA, "analysis")
    if analysis["snapshot"] != snap["hash"]:
        raise ValueError("Opis pochodzi z innej wersji źródeł.")
    counts = {p: len(lines(t)) for p, t in snap["files"].items()}
    for item in [analysis["overview"], *(i for k in SECTIONS for i in analysis[k])]:
        for ev in item["evidence"]:
            path, start, end = ev["path"], ev["start"], ev["end"]
            if path not in counts or not start <= end <= counts[path]:
                raise ValueError(f"{path} L{start}–{end}: nieistniejący fragment")
            if seen is not None and not all((path, n) in seen for n in range(start, end + 1)):
                raise ValueError(f"{path} L{start}–{end}: przeczytaj pełny cytowany zakres przez read")
    return analysis
