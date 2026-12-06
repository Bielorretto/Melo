"""Tests du projet Call Me Maybe (function calling avec Qwen3-0.6B et décodage contraint).

projects/call_me_maybe/project.yaml (kind: llm) + un jeu de tests à Melo (data/) :
  - rendu / readme / code / qualite : vérifications statiques, rapides (AST, fichiers, flake8) ;
  - sortie / precision / erreurs : lancement réel, comme le correcteur : uv sync, puis
    uv run python -m src --functions_definition ... --input ... --output ...
    (le modèle est chargé à chaque lancement : plusieurs minutes au total).

Comme pour les modules Python de Melo : pas de mypy ni de vérification des type hints.
"""

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core.project import _check, _is_melo, _ko, _ok, _sh, _skip, _tail, load_project
from core.report import GREEN, RED, RESET, YELLOW, counts, print_results
from core.runner import TestResult

_SKIP_DIRS = {".venv", "venv", "env", ".git", "__pycache__", ".mypy_cache", "llm_sdk"}
# Attributs privés de Small_LLM_Model (interdits : « no private methods or attributes »).
_SDK_PRIVATE = {"_model", "_tokenizer", "_device", "_dtype", "_model_name"}
_VOCAB_METHODS = {"get_path_to_vocab_file", "get_path_to_tokenizer_file", "get_path_to_merges_file"}


# --------------------------------------------------------------------------- outils


def _src_files(student_dir: Path) -> Dict[str, Path]:
    src = student_dir / "src"
    if not src.is_dir():
        return {}
    return {p.relative_to(student_dir).as_posix(): p for p in sorted(src.rglob("*.py"))
            if not (set(p.relative_to(student_dir).parts) & _SKIP_DIRS)}


def _parse_all(files: Dict[str, Path]) -> Tuple[Dict[str, ast.Module], List[str]]:
    trees, errors = {}, []
    for rel, path in files.items():
        try:
            trees[rel] = ast.parse(path.read_text(errors="replace"), filename=rel)
        except SyntaxError as e:
            errors.append(f"{rel}:{e.lineno} : {e.msg}")
    return trees, errors


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _load_json(path: Path) -> object:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- rendu


def check_rendu(project: dict, student_dir: Path) -> List[TestResult]:
    """Grille Q1 / Q2 et « Submission » : fichiers demandés, Makefile, pyproject, data/input."""
    results = []
    for rel, what in (("src/__main__.py", "uv run python -m src"),
                      ("pyproject.toml", "dépendances (uv)"), ("uv.lock", "dépendances figées (uv)"),
                      ("README.md", "documentation"), ("Makefile", "règles du sujet"),
                      (".gitignore", "artefacts Python exclus")):
        results.append(_ok(f"{rel} présent") if (student_dir / rel).is_file() else
                       _ko(f"{rel} présent", "absent", f"{rel} à la racine ({what})"))

    sdk = _find_sdk(student_dir)
    if sdk is None:
        results.append(_ko("llm_sdk/ copié à la racine", "aucun llm_sdk/ avec Small_LLM_Model",
                           "le dossier llm_sdk/ fourni, à côté de src/"))
    else:
        digest = hashlib.sha256(sdk.read_bytes()).hexdigest()
        rel = sdk.relative_to(student_dir).as_posix()
        results.append(_ok("llm_sdk/ copié sans modification") if digest == project["llm_sdk_sha256"] else
                       _ko("llm_sdk/ copié sans modification", f"{rel} diffère du llm_sdk fourni",
                           "le llm_sdk du sujet tel quel (n'ajoute pas de méthode publique au SDK)"))

    for name in ("functions_definition.json", "function_calling_tests.json"):
        path = student_dir / "data" / "input" / name
        if not path.is_file():
            results.append(_ko(f"data/input/{name}", "absent", "fichier de démonstration présent"))
            continue
        try:
            _load_json(path)
            results.append(_ok(f"data/input/{name}"))
        except (ValueError, OSError) as e:
            results.append(_ko(f"data/input/{name}", f"JSON invalide : {e}", "un JSON valide"))

    results.append(_check_makefile(project, student_dir))
    results.append(_check_pyproject(student_dir))

    rc, out = _sh(["git", "ls-files", "data/output", "output"], student_dir, timeout=20)
    if rc != 0:
        results.append(_skip("data/output/ absent du dépôt", "pas un dépôt git"))
    else:
        tracked = [x for x in out.splitlines() if x.strip()]
        results.append(_ko("data/output/ absent du dépôt", "\n".join(tracked[:10]),
                           "aucun fichier de sortie commité (il est créé pendant la correction)")
                       if tracked else _ok("data/output/ absent du dépôt"))
    return results


def _find_sdk(student_dir: Path) -> Optional[Path]:
    root = student_dir / "llm_sdk"
    if not root.is_dir():
        return None
    for p in sorted(root.rglob("__init__.py")):
        if ".venv" in p.parts or "venv" in p.parts:
            continue
        if "class Small_LLM_Model" in p.read_text(errors="replace"):
            return p
    return None


def _check_makefile(project: dict, student_dir: Path) -> TestResult:
    name = "Makefile : install run debug clean lint"
    path = student_dir / "Makefile"
    if not path.is_file():
        return _skip(name, "pas de Makefile")
    text = path.read_text(errors="replace")
    problems = [f"règle {r} absente" for r in project["makefile_rules"]
                if not re.search(rf"^{re.escape(r)}\s*:", text, re.M)]
    if "flake8" not in text:
        problems.append("lint ne lance pas flake8")
    if "mypy" not in text:
        problems.append("lint ne lance pas mypy")
    else:
        missing = [f for f in project["lint_flags"] if f not in text]
        if missing:
            problems.append("options mypy du sujet absentes : " + " ".join(missing))
    return _check(name, problems, "make install / run / debug / clean / lint (flake8 + mypy avec les "
                  "options du sujet)")


def _check_pyproject(student_dir: Path) -> TestResult:
    name = "pyproject.toml : pydantic, numpy, Python >= 3.10"
    path = student_dir / "pyproject.toml"
    if not path.is_file():
        return _skip(name, "pas de pyproject.toml")
    text = path.read_text(errors="replace")
    try:
        import tomllib
        data = tomllib.loads(text)
    except ImportError:  # Python < 3.11 : on se contente du texte
        data = None
    except ValueError as e:
        return _ko(name, f"TOML invalide : {e}", "un pyproject.toml valide")
    deps = " ".join((data or {}).get("project", {}).get("dependencies", [])) if data else text
    problems = [f"{d} absent des dépendances" for d in ("pydantic", "numpy") if d not in deps.lower()]
    if data is not None:
        req = data.get("project", {}).get("requires-python", "")
        m = re.search(r">=?\s*3\.(\d+)", req)
        if not req:
            problems.append("requires-python absent")
        elif m and int(m.group(1)) < 10:
            problems.append(f"requires-python = {req!r} (le sujet demande Python 3.10 ou plus)")
    return _check(name, problems, "dependencies = [\"numpy\", \"pydantic\", ...], requires-python >= 3.10")


# --------------------------------------------------------------------------- readme


def check_readme(project: dict, student_dir: Path) -> List[TestResult]:
    """Chapitre VI du sujet."""
    path = student_dir / "README.md"
    if not path.is_file():
        return [_ko("README.md présent", "absent", "README.md à la racine du dépôt")]
    text = path.read_text(errors="replace")
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    results = []

    first = lines[0] if lines else ""
    italic = len(first) > 2 and first[0] in "*_" and first[-1] == first[0]
    good = re.search(r"This (activity|project) has been created as part of the 42 curriculum by \S", first)
    results.append(_ok("1re ligne en italique (42 curriculum)") if italic and good else
                   _ko("1re ligne en italique (42 curriculum)", first or "(vide)",
                       "*This activity has been created as part of the 42 curriculum by <login>.*"))

    headings = [(len(m.group(1)), m.group(2).lower(), m.start())
                for m in re.finditer(r"^(#{1,6})\s*(.+?)\s*#*$", text, re.M)]
    missing = [title for title, words in project["readme_sections"].items()
               if not any(w in h for _, h, _ in headings for w in words)]
    results.append(_check("sections demandées par le sujet", [f"section « {m} » absente" for m in missing],
                          ", ".join(project["readme_sections"])))

    resources = next(((lvl, pos) for lvl, h, pos in headings if "resource" in h), None)
    if resources is None:
        results.append(_skip("Resources : usage de l'IA décrit", "pas de section Resources"))
    else:
        lvl, pos = resources
        end = next((p for lv, _, p in headings if p > pos and lv <= lvl), len(text))
        body = text[pos:end]
        ai = re.search(r"\b(AI|IA)\b|artificial intelligence|ChatGPT|Claude|Copilot|Gemini|LLM", body, re.I)
        results.append(_ok("Resources : usage de l'IA décrit") if ai else
                       _ko("Resources : usage de l'IA décrit", "aucune mention de l'IA dans Resources",
                           "pour quelles tâches et quelles parties l'IA a été utilisée"))

    low = f" {text.lower()} "
    fr = sum(low.count(w) for w in (" le ", " la ", " les ", " des ", " est ", " pour ", " avec ", " une "))
    en = sum(low.count(w) for w in (" the ", " and ", " is ", " to ", " of ", " with ", " for "))
    results.append(_ok("README en anglais") if en >= fr else
                   _ko("README en anglais", f"le texte semble en français ({fr} mots courants "
                       f"français contre {en} anglais)", "Your README must be written in English."))
    return results


# --------------------------------------------------------------------------- code


def check_code(project: dict, student_dir: Path) -> List[TestResult]:
    """Grille Q1 / Q6 / Q9 : décodage contraint, pydantic, imports, SDK."""
    files = _src_files(student_dir)
    if not files:
        return [_ko("src/ contient le code", "aucun fichier .py dans src/", "src/__main__.py ...")]
    trees, errors = _parse_all(files)
    results = []
    if errors:
        results.append(_ko("src/ compile", "\n".join(errors), "du Python valide"))

    calls = {_name(n) for t in trees.values() for n in ast.walk(t) if isinstance(n, ast.Call)}
    problems = []
    if "Small_LLM_Model" not in calls:
        problems.append("Small_LLM_Model() n'est jamais créé")
    if "get_logits_from_input_ids" not in calls:
        problems.append("get_logits_from_input_ids() n'est jamais appelé : les logits ne sont pas "
                        "lus, donc aucun token n'est filtré")
    if not calls & _VOCAB_METHODS:
        problems.append("le fichier de vocabulaire n'est jamais lu (get_path_to_vocab_file())")
    results.append(_check("décodage contraint : logits + vocabulaire", problems,
                          "à chaque token : logits = get_logits_from_input_ids(ids), les tokens qui "
                          "cassent le JSON / le schéma à -inf, puis le meilleur token restant"))

    results.append(_check_imports(project, student_dir, trees))
    results.append(_check_private(trees))
    results.append(_check_model(project, trees))
    results.append(_check_pydantic(trees))
    return results


def _local_modules(student_dir: Path) -> set:
    src = student_dir / "src"
    return {p.stem for p in src.glob("*.py")} | {p.name for p in src.iterdir() if p.is_dir()}


def _check_imports(project: dict, student_dir: Path, trees: Dict[str, ast.Module]) -> TestResult:
    allowed = set(project["allowed_imports"]) | set(getattr(sys, "stdlib_module_names", ())) \
        | _local_modules(student_dir)
    bad = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            elif isinstance(node, ast.Call) and _name(node) in ("__import__", "import_module"):
                bad.append(f"{rel}:{node.lineno} : import dynamique ({ast.unparse(node)})")
            for m in mods:
                if m.split(".")[0] not in allowed:
                    bad.append(f"{rel}:{node.lineno} : import {m}")
    return _check("imports autorisés (pas de torch, transformers, outlines...)", bad,
                  "bibliothèque standard, numpy, pydantic, llm_sdk")


def _check_private(trees: Dict[str, ast.Module]) -> TestResult:
    bad = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            where = f"{rel}:{getattr(node, 'lineno', '?')}"
            if isinstance(node, ast.Attribute) and node.attr in _SDK_PRIVATE:
                # self._model dans une classe de l'élève est permis ; llm._tokenizer ne l'est pas.
                if not (isinstance(node.value, ast.Name) and node.value.id in ("self", "cls")):
                    bad.append(f"{where} : {ast.unparse(node)}")
            elif isinstance(node, ast.Call) and _name(node) in ("getattr", "setattr", "hasattr"):
                arg = node.args[1] if len(node.args) > 1 else None
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) \
                        and arg.value.startswith("_") and not arg.value.startswith("__"):
                    bad.append(f"{where} : {ast.unparse(node)}")
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("llm_sdk"):
                bad += [f"{where} : from {node.module} import {a.name}" for a in node.names
                        if a.name.startswith("_")]
    return _check("aucun accès privé au SDK (_tokenizer, _model...)", bad,
                  "seulement les méthodes publiques : encode, decode, get_logits_from_input_ids, "
                  "get_path_to_vocab_file")


def _check_model(project: dict, trees: Dict[str, ast.Module]) -> TestResult:
    bad = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _name(node) == "Small_LLM_Model":
                arg = node.args[0] if node.args else next(
                    (k.value for k in node.keywords if k.arg == "model_name"), None)
                if isinstance(arg, ast.Constant) and arg.value != project["model"]:
                    bad.append(f"{rel}:{node.lineno} : {ast.unparse(node)}")
    return _check(f"modèle {project['model']}", bad,
                  f"Small_LLM_Model() (défaut : {project['model']}) — le projet doit marcher avec lui")


def _check_pydantic(trees: Dict[str, ast.Module]) -> TestResult:
    """Sujet : « All classes must use pydantic » (exceptions et Enum tolérées)."""
    classes = {n.name: n for t in trees.values() for n in ast.walk(t) if isinstance(n, ast.ClassDef)}
    ok_bases = {"BaseModel", "RootModel"}
    exempt = {"Exception", "BaseException", "Enum", "IntEnum", "StrEnum", "Protocol", "TypedDict",
              "NamedTuple", "ValueError", "TypeError", "RuntimeError", "OSError", "KeyError"}
    changed = True
    while changed:  # une classe qui hérite d'une classe pydantic de l'élève l'est aussi
        changed = False
        for name, cls in classes.items():
            bases = {_name(b) for b in cls.bases}
            if name not in ok_bases | exempt and bases & ok_bases:
                ok_bases.add(name)
                changed = True
            elif name not in exempt and bases & exempt:
                exempt.add(name)
                changed = True
    bad = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name not in ok_bases | exempt:
                bases = ", ".join(_name(b) for b in node.bases) or "aucune"
                bad.append(f"{rel}:{node.lineno} : class {node.name} (hérite de : {bases})")
    return _check("toutes les classes utilisent pydantic", bad, "class X(BaseModel): ...")


# --------------------------------------------------------------------------- qualité


def check_qualite(student_dir: Path) -> List[TestResult]:
    """flake8 sur src/ (sans uv run : il lancerait uv sync et installerait torch)."""
    name = "flake8 src/ : aucune erreur"
    has_module = subprocess.run([sys.executable, "-c", "import flake8"], capture_output=True).returncode == 0
    if shutil.which("flake8"):
        cmd = ["flake8"]
    elif has_module:
        cmd = [sys.executable, "-m", "flake8"]
    elif shutil.which("uvx"):
        cmd = ["uvx", "flake8"]
    else:
        return [_skip(name, "flake8 n'est pas installé (pip install flake8)")]
    rc, out = _sh(cmd + ["src"], student_dir, timeout=300)
    if rc is None:
        return [_skip(name, "timeout")]
    return [_ok(name) if rc == 0 else _ko(name, _tail(out, 15), "aucune sortie de flake8", inp="flake8 src")]


# --------------------------------------------------------------------------- lancement réel


@dataclass
class Run:
    rc: Optional[int]
    out: str
    seconds: float
    timed_out: bool

    @property
    def crashed(self) -> bool:
        return "Traceback (most recent call last)" in self.out


def _run_student(student_dir: Path, args: List[str], timeout: int) -> Run:
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    start = time.monotonic()
    try:
        proc = subprocess.run(["uv", "run", "python", "-m", "src", *args], cwd=student_dir,
                              capture_output=True, text=True, timeout=timeout, errors="replace",
                              stdin=subprocess.DEVNULL, env=env)
        return Run(proc.returncode, proc.stdout + proc.stderr, time.monotonic() - start, False)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") + (e.stderr or b"") if isinstance(e.stdout, bytes) else \
            (e.stdout or "") + (e.stderr or "")
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        return Run(None, out, time.monotonic() - start, True)


def _traceback(out: str) -> str:
    """Les lignes du Traceback qui viennent du code de l'élève (pas de la lib standard ni du
    .venv), puis l'erreur finale."""
    lines = out.rstrip().splitlines()
    start = max((i for i, x in enumerate(lines) if x.startswith("Traceback")), default=0)
    lines = lines[start:]
    keep = []
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("File ") and "/src/" in s and "site-packages" not in s:
            keep += [s, "    " + lines[i + 1].strip()] if i + 1 < len(lines) else [s]
    final = next((x for x in reversed(lines) if re.match(r"^[\w.]+(Error|Exception|Interrupt|Exit)\b", x)),
                 lines[-1] if lines else "")
    return "\n".join(keep[-6:] + [final])


def _type_ok(value: object, spec: dict) -> Optional[str]:
    """None si value respecte le type de la définition, sinon le problème."""
    t = spec.get("type")
    ok = {
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
        "null": value is None,
    }.get(str(t), True)
    if not ok:
        return f"{json.dumps(value, ensure_ascii=False)} n'est pas de type {t}"
    if "enum" in spec and value not in spec["enum"]:
        return f"{json.dumps(value, ensure_ascii=False)} hors des valeurs permises {spec['enum']}"
    return None


def schema_problems(entries: object, prompts: List[str], defs: List[dict]) -> Dict[str, List[str]]:
    """Grille Q4 : problèmes rangés par règle (clé = nom du test)."""
    out: Dict[str, List[str]] = {"list": [], "keys": [], "names": [], "params": [], "types": []}
    if not isinstance(entries, list):
        out["list"].append(f"la racine est un {type(entries).__name__}, pas une liste")
        return out
    if len(entries) != len(prompts):
        out["list"].append(f"{len(entries)} objet(s) pour {len(prompts)} prompt(s)")
    by_name = {d["name"]: d for d in defs}
    for i, e in enumerate(entries):
        tag = f"[{i}]"
        if not isinstance(e, dict):
            out["keys"].append(f"{tag} n'est pas un objet : {json.dumps(e, ensure_ascii=False)[:60]}")
            continue
        if set(e) != {"prompt", "name", "parameters"}:
            out["keys"].append(f"{tag} clés {sorted(e)} au lieu de ['name', 'parameters', 'prompt']")
        if i < len(prompts) and e.get("prompt") != prompts[i]:
            out["list"].append(f"{tag} prompt {json.dumps(e.get('prompt'), ensure_ascii=False)[:60]} "
                               f"au lieu de {json.dumps(prompts[i], ensure_ascii=False)[:60]}")
        d = by_name.get(e.get("name"))  # type: ignore[arg-type]
        if d is None:
            out["names"].append(f"{tag} fonction {e.get('name')!r} absente des définitions")
            continue
        params = e.get("parameters")
        if not isinstance(params, dict):
            out["params"].append(f"{tag} parameters n'est pas un objet")
            continue
        want = d.get("parameters", {})
        if set(params) != set(want):
            miss, extra = sorted(set(want) - set(params)), sorted(set(params) - set(want))
            out["params"].append(f"{tag} {e['name']} : " + ", ".join(
                ([f"manquant(s) {miss}"] if miss else []) + ([f"en trop {extra}"] if extra else [])))
        for k, spec in want.items():
            if k in params:
                p = _type_ok(params[k], spec)
                if p:
                    out["types"].append(f"{tag} {e['name']}.{k} : {p}")
    return out


def _same(got: object, want: object) -> bool:
    if want == "*":
        return True
    if isinstance(want, list):
        return any(_same(got, w) for w in want)
    if isinstance(want, bool) or isinstance(got, bool):
        return got is want
    if isinstance(want, (int, float)):
        return isinstance(got, (int, float)) and abs(float(got) - float(want)) <= 1e-6 * max(1.0, abs(want))
    if isinstance(want, str) and isinstance(got, str):
        return got.strip().strip("'\"").lower() == want.lower()
    return got == want


def accuracy(entries: List[dict], expected: List[dict]) -> Tuple[List[str], List[str]]:
    """(erreurs de fonction, erreurs d'arguments) — une ligne par prompt raté."""
    fn_ko, arg_ko = [], []
    for i, want in enumerate(expected):
        got = entries[i] if i < len(entries) and isinstance(entries[i], dict) else {}
        p = json.dumps(want["prompt"], ensure_ascii=False)
        if got.get("name") != want["name"]:
            fn_ko.append(f"{p} -> {got.get('name')!r} au lieu de {want['name']}")
            arg_ko.append(f"{p} -> mauvaise fonction")
            continue
        params = got.get("parameters") if isinstance(got.get("parameters"), dict) else {}
        wrong = [f"{k}={json.dumps(params.get(k), ensure_ascii=False)} (attendu "
                 f"{json.dumps(v, ensure_ascii=False)})" for k, v in want["parameters"].items()
                 if not _same(params.get(k), v)]
        if wrong:
            arg_ko.append(f"{p} -> " + ", ".join(wrong))
    return fn_ko, arg_ko


class LiveTests:
    """Les sections sortie / precision / erreurs : uv sync une fois, le lancement principal
    une fois (partagé par sortie et precision), puis un lancement par cas d'erreur."""

    def __init__(self, project: dict, project_dir: Path, student_dir: Path, tmp: Path) -> None:
        self.project, self.student_dir, self.tmp = project, student_dir.resolve(), tmp.resolve()
        self.data = project_dir.resolve() / "data"
        self.defs: List[dict] = _load_json(self.data / "functions_definition.json")  # type: ignore[assignment]
        self.expected: List[dict] = _load_json(self.data / "expected.json")  # type: ignore[assignment]
        self.prompts = [c["prompt"] for c in _load_json(self.data / "function_calling_tests.json")]  # type: ignore
        self._sync: Optional[TestResult] = None
        self._main: Optional[Tuple[Run, Path]] = None

    # -- prérequis
    def sync(self) -> TestResult:
        if self._sync is None:
            if not shutil.which("uv"):
                self._sync = _ko("uv sync", "uv n'est pas installé",
                                 "curl -LsSf https://astral.sh/uv/install.sh | sh")
            elif not (self.student_dir / "pyproject.toml").is_file():
                self._sync = _ko("uv sync", "pas de pyproject.toml", "pyproject.toml + uv.lock")
            else:
                print(f"{YELLOW}uv sync dans {self.student_dir} (la 1re fois : torch + transformers, "
                      f"plusieurs minutes)...{RESET}", flush=True)
                rc, out = _sh(["uv", "sync"], self.student_dir, timeout=1800)
                self._sync = _ok("uv sync") if rc == 0 else _ko(
                    "uv sync", "timeout (30 min)" if rc is None else _tail(out, 12), "uv sync réussit")
        return self._sync

    def main_run(self) -> Tuple[Run, Path]:
        if self._main is None:
            out = self.tmp / "dossier_cree_par_le_programme" / "function_calls.json"
            print(f"{YELLOW}Lancement sur le jeu de tests de Melo ({len(self.prompts)} prompts, "
                  f"modèle chargé au démarrage)...{RESET}", flush=True)
            run = _run_student(self.student_dir, [
                "--functions_definition", str(self.data / "functions_definition.json"),
                "--input", str(self.data / "function_calling_tests.json"),
                "--output", str(out)], self.project["run_timeout"])
            self._main = (run, out)
        return self._main

    def _blocked(self, name: str) -> Optional[List[TestResult]]:
        s = self.sync()
        if not s.passed:
            why = (s.got or "").strip().splitlines()
            return [s, _skip(name, "uv sync a échoué" + (f" ({why[-1][:80]})" if why else ""))]
        return None

    # -- sections
    def sortie(self) -> List[TestResult]:
        blocked = self._blocked("lancement du programme")
        if blocked:
            return blocked
        results = [self.sync()]
        run, out = self.main_run()
        cmd = "uv run python -m src --functions_definition ... --input ... --output ..."
        if run.timed_out:
            results.append(_ko("le programme se termine", f"timeout après {run.seconds:.0f}s\n"
                               + _tail(run.out, 6), "moins de 5 minutes", inp=cmd))
            return results
        if run.crashed or run.rc != 0:
            results.append(_ko("le programme se termine sans erreur", _traceback(run.out) if run.crashed
                               else f"code de retour {run.rc}\n{_tail(run.out, 8)}", "code 0, aucun Traceback",
                               inp=cmd))
        else:
            results.append(_ok("le programme se termine sans erreur"))
        limit = self.project["time_limit"]
        results.append(_ok(f"temps < {limit // 60} min ({run.seconds:.0f}s)") if run.seconds < limit else
                       _ko(f"temps < {limit // 60} min", f"{run.seconds:.0f}s pour {len(self.prompts)} prompts",
                           f"moins de {limit}s"))
        if not out.is_file():
            results.append(_ko("fichier de sortie créé (dossier compris)", f"{out} n'existe pas",
                               "--output crée le fichier et ses dossiers parents"))
            return results
        results.append(_ok("fichier de sortie créé (dossier compris)"))
        try:
            entries = _load_json(out)
        except ValueError as e:
            results.append(_ko("JSON 100 % valide", f"{e}\n--- début du fichier ---\n"
                               + out.read_text(errors="replace")[:300], "json.load() réussit"))
            return results
        results.append(_ok("JSON 100 % valide"))
        probs = schema_problems(entries, self.prompts, self.defs)
        labels = {"list": ("un objet par prompt, dans l'ordre", "une liste : un objet par prompt du fichier"),
                  "keys": ("exactement prompt, name, parameters", "{\"prompt\": ..., \"name\": ..., "
                           "\"parameters\": {...}} sans autre clé"),
                  "names": ("fonctions existantes", "name = une fonction de functions_definition.json"),
                  "params": ("tous les arguments, aucun en trop", "les paramètres exacts de la définition"),
                  "types": ("types des arguments", "number = int ou float, string, boolean... comme "
                            "dans la définition")}
        for key, (name, expected) in labels.items():
            results.append(_check(name, probs[key], expected))
        return results

    def precision(self) -> List[TestResult]:
        blocked = self._blocked("précision")
        if blocked:
            return blocked
        run, out = self.main_run()
        try:
            entries = _load_json(out)
        except (OSError, ValueError):
            return [_ko("précision mesurable", "pas de sortie JSON exploitable (voir la section sortie)",
                        "un fichier de sortie valide")]
        if not isinstance(entries, list):
            return [_ko("précision mesurable", "la sortie n'est pas une liste", "une liste d'objets")]
        fn_ko, arg_ko = accuracy(entries, self.expected)
        n, need = len(self.expected), self.project["accuracy"]
        results = []
        for label, ko in (("choix de la fonction", fn_ko), ("arguments extraits", arg_ko)):
            rate = (n - len(ko)) / n
            name = f"{label} : {rate:.0%} (>= {need:.0%})"
            results.append(_ok(name) if rate >= need else
                           _ko(name, "\n".join(ko[:12]), f"au moins {need:.0%} de bonnes réponses"))
        if fn_ko or arg_ko:
            print(f"{YELLOW}Réponses fausses de la précision (même au-dessus de 90 %) :{RESET}")
            for line in sorted(set(fn_ko + arg_ko)):
                print(f"  - {line}")
        return results

    def erreurs(self) -> List[TestResult]:
        blocked = self._blocked("cas d'erreur")
        if blocked:
            return blocked
        bad_json = self.tmp / "invalide.json"
        bad_json.write_text('[{"prompt": "What is the sum of 2 and 3?"},', encoding="utf-8")
        empty_defs = self.tmp / "definitions_vides.json"
        empty_defs.write_text("[]", encoding="utf-8")
        wrong_shape = self.tmp / "definitions_mauvaise_forme.json"
        wrong_shape.write_text('{"fn_add_numbers": "a + b"}', encoding="utf-8")
        defs, tests = str(self.data / "functions_definition.json"), str(self.data / "function_calling_tests.json")
        missing = str(self.tmp / "nexiste_pas.json")
        cases = [
            ("--input absent", ["--functions_definition", defs, "--input", missing]),
            ("--functions_definition absent", ["--functions_definition", missing, "--input", tests]),
            ("--input : JSON invalide", ["--functions_definition", defs, "--input", str(bad_json)]),
            ("--functions_definition : JSON invalide", ["--functions_definition", str(bad_json),
                                                        "--input", tests]),
            ("aucune fonction définie ([])", ["--functions_definition", str(empty_defs), "--input", tests]),
            ("définitions au mauvais format", ["--functions_definition", str(wrong_shape), "--input", tests]),
        ]
        results = []
        for i, (label, args) in enumerate(cases):
            out = self.tmp / f"erreur_{i}" / "out.json"
            print(f"{YELLOW}  cas d'erreur {i + 1}/{len(cases) + 1} : {label}...{RESET}", flush=True)
            run = _run_student(self.student_dir, args + ["--output", str(out)], self.project["error_timeout"])
            results.append(self._error_result(label, args, run, out))

        edge_file = self.data / "edge_cases.json"
        out = self.tmp / "limites" / "out.json"
        print(f"{YELLOW}  cas d'erreur {len(cases) + 1}/{len(cases) + 1} : prompts limites...{RESET}", flush=True)
        run = _run_student(self.student_dir, ["--functions_definition", defs, "--input", str(edge_file),
                                              "--output", str(out)], self.project["error_timeout"])
        edge = [c["prompt"] for c in _load_json(edge_file)]  # type: ignore[union-attr]
        name = "prompts limites (vide, hors sujet, unicode, grands nombres)"
        inp = "\n".join(json.dumps(p, ensure_ascii=False) for p in edge)
        if run.timed_out or run.crashed:
            results.append(_ko(name, "timeout" if run.timed_out else _traceback(run.out),
                               "aucun crash : une réponse valide ou un message clair", inp=inp))
        elif out.is_file():
            try:
                probs = schema_problems(_load_json(out), edge, self.defs)
                flat = [p for v in probs.values() for p in v]
                results.append(_check(name, flat, "une sortie qui respecte le schéma", inp=inp))
            except ValueError as e:
                results.append(_ko(name, f"sortie JSON invalide : {e}", "JSON valide", inp=inp))
        elif run.out.strip():
            results.append(_ok(name + " — refusés avec un message"))
        else:
            results.append(_ko(name, "ni sortie ni message", "une réponse valide ou un message clair", inp=inp))
        return results

    @staticmethod
    def _error_result(label: str, args: List[str], run: Run, out: Path) -> TestResult:
        name = f"{label} : message clair, pas de crash"
        inp = "uv run python -m src " + " ".join(Path(a).name if "/" in a else a for a in args)
        if run.timed_out:
            return _ko(name, f"timeout après {run.seconds:.0f}s", "le programme s'arrête avec un message", inp=inp)
        if run.crashed:
            return _ko(name, _traceback(run.out), "un message d'erreur, sans Traceback", inp=inp)
        if out.is_file():
            try:
                _load_json(out)
            except ValueError:
                return _ko(name, "fichier de sortie écrit mais JSON invalide", "pas de sortie invalide", inp=inp)
        if not run.out.strip():
            return _ko(name, f"rien n'est affiché (code {run.rc})", "un message d'erreur clair", inp=inp)
        return _ok(name)


# --------------------------------------------------------------------------- orchestration


def run_call_me_maybe(project_dir: Path, student_dir: Path, only: Optional[str] = None) -> bool:
    project = load_project(project_dir)
    pname = project["name"]
    sections = [str(s) for s in project["sections"]]
    key = only.strip("/").lower() if only else None
    if key in ("flake8", "norme"):
        key = "qualite"
    if key and key not in sections:
        print(f"{RED}'{only}' introuvable dans {pname}.{RESET} Sections : {', '.join(sections)}")
        return False
    wanted = [key] if key else sections

    if not (student_dir / "src").is_dir() and not (student_dir / "pyproject.toml").is_file():
        print(f"{RED}Aucun projet Call Me Maybe dans {student_dir}{RESET} (ni src/ ni pyproject.toml).")
        print("  clone Melo dans le dossier du projet : Melo teste son dossier parent.")
        return False
    if _is_melo(student_dir):
        print(f"{RED}{student_dir} est Melo lui-même.{RESET}")
        return False

    print(f"Test de {pname} dans {student_dir}")
    live = {"sortie", "precision", "erreurs"} & set(wanted)
    if live:
        print(f"{YELLOW}Les sections {', '.join(s for s in sections if s in live)} lancent vraiment le "
              f"programme (uv sync + modèle Qwen3-0.6B) : comptez plusieurs minutes.{RESET}")
        free = shutil.disk_usage(student_dir).free / 1e9
        if free < 6:
            print(f"{YELLOW}Attention : {free:.1f} Go libres ici. torch + le modèle demandent ~5 Go "
                  f"(à 42 : mets le projet et HF_HOME dans le goinfre).{RESET}")
    print()

    with tempfile.TemporaryDirectory(prefix="melo_cmm_") as tmp:
        tests = LiveTests(project, project_dir, student_dir, Path(tmp))
        runners: Dict[str, Callable[[], List[TestResult]]] = {
            "rendu": lambda: check_rendu(project, student_dir),
            "readme": lambda: check_readme(project, student_dir),
            "code": lambda: check_code(project, student_dir),
            "qualite": lambda: check_qualite(student_dir),
            "sortie": tests.sortie,
            "precision": tests.precision,
            "erreurs": tests.erreurs,
        }
        all_ok = True
        totals = [0, 0, 0]
        failed: List[Tuple[str, List[TestResult]]] = []
        compact = len(wanted) > 1
        for s in wanted:
            try:
                results = runners[s]()
            except Exception as e:  # un bug du testeur ne doit pas cacher les autres sections
                results = [TestResult("exécution de la section", False, f"erreur interne de Melo : {e!r}")]
            ok = print_results(f"{pname}/{s}", results, compact=compact)
            sys.stdout.flush()
            all_ok = all_ok and ok
            if not ok:
                failed.append((s, results))
            p, t, sk = counts(results)
            totals[0] += p
            totals[1] += t
            totals[2] += sk

    if len(wanted) > 1:
        color = GREEN if all_ok else RED
        print(f"\n{color}=== {pname} : {totals[0]}/{totals[1]} tests réussis sur {len(wanted)} section(s) ==={RESET}")
        if totals[2]:
            print(f"{YELLOW}{totals[2]} test(s) non exécuté(s){RESET}")
        if failed:
            print(f"\n{RED}Résumé : {len(failed)} section(s) en échec{RESET}")
            width = max(len(s) for s, _ in failed)
            for s, results in failed:
                p, t, _ = counts(results)
                first = next((r for r in results if not r.passed and not r.skipped), results[0])
                print(f"  {RED}{s:<{width}}{RESET}  {t - p} KO  ({first.name})")
                print(f"  {'':<{width}}  → test {s}")
        print(f"\n{YELLOW}Non testé par Melo : la moulinette de l'évaluation (question 10), la "
              f"stabilité sur plusieurs lancements, et mypy.{RESET}")
    return all_ok
