"""Tests des modules Python du Common Core (ex. Cosmic Data / Pydantic, Garden Guardian).

Un module = projects/<nom>/project.yaml (kind: python) + un script de test par exercice
(checks/exN.py). Melo :
  - vérifie le rendu (fichiers présents, pas de fichier en trop dans exN/) ;
  - lance chaque exercice comme le correcteur (python3 exN/fichier.py) ;
  - importe le fichier dans le Python de l'élève (son venv) et teste les modèles
    (bornes des champs, valeurs par défaut, règles métier) ;
  - analyse le code (AST) : Field(), @model_validator(mode='after') + return self,
    pas de syntaxe Pydantic v1, démo qui attrape vraiment la ValidationError ;
  - contrôle les imports et lance flake8.

Règles voulues pour les modules Python : pas de vérification des type hints / mypy,
ni du nommage ; seuls les imports sont contrôlés (pas les fonctions built-in).
"""

import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core.project import _is_melo, _ko, _ok, _sh, _skip, _tail, load_project
from core.report import GREEN, RED, RESET, YELLOW, counts, print_results
from core.runner import TestResult

HARNESS = Path(__file__).resolve().parent / "py_harness.py"
_VENV_NAMES = ("venv", ".venv", "env", ".env", "virtualenv")

# Syntaxe Pydantic v1 (sujet : « Avoid deprecated decorators like @validator »).
_V1_DECORATORS = {"validator", "root_validator"}
_V1_METHODS = {"dict", "json", "parse_obj", "parse_raw", "parse_file", "from_orm",
               "update_forward_refs", "schema", "schema_json", "construct"}
_V1_FIELD_KWARGS = {"regex", "min_items", "max_items", "const", "allow_mutation", "unique_items"}


# --------------------------------------------------------------------------- interpréteur


def _python_info(python: str) -> Optional[Dict[str, object]]:
    code = ("import json, sys\n"
            "def has(m):\n"
            "    try:\n        __import__(m)\n        return True\n"
            "    except Exception:\n        return False\n"
            "print(json.dumps({'version': list(sys.version_info[:3]),"
            " 'pydantic': has('pydantic'), 'flake8': has('flake8')}))")
    try:
        out = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=20)
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        return None


def find_python(student_dir: Path) -> Tuple[Optional[str], Optional[Dict[str, object]], List[str]]:
    """Le Python de l'élève : un venv dans son dossier (avec pydantic de préférence), sinon
    celui qui lance Melo. Renvoie (chemin, infos, candidats essayés)."""
    candidates: List[str] = []
    for d in [student_dir / n for n in _VENV_NAMES] + sorted(p.parent for p in student_dir.glob("*/pyvenv.cfg")):
        py = d / "bin" / "python"
        if py.exists() and not _is_melo(d) and str(py) not in candidates:
            candidates.append(str(py))
    candidates.append(sys.executable)
    first: Tuple[Optional[str], Optional[Dict[str, object]]] = (None, None)
    for py in candidates:
        info = _python_info(py)
        if info is None:
            continue
        if info["pydantic"]:
            return py, info, candidates
        if first[0] is None:
            first = (py, info)
    return first[0], first[1], candidates


# --------------------------------------------------------------------------- AST


def _parse(path: Path) -> Tuple[Optional[ast.Module], Optional[str]]:
    try:
        return ast.parse(path.read_text(errors="replace"), filename=str(path)), None
    except SyntaxError as e:
        return None, f"ligne {e.lineno} : {e.msg}"


def _name(node: ast.AST) -> str:
    """Nom « simple » d'une expression : Field, pydantic.Field -> Field."""
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _classes(tree: ast.Module) -> Dict[str, ast.ClassDef]:
    return {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}


def _fields(cls: ast.ClassDef) -> Dict[str, ast.AnnAssign]:
    return {n.target.id: n for n in cls.body
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}


def _is_optional(ann: ast.AST) -> bool:
    text = ast.unparse(ann)
    return "Optional" in text or "None" in text


def check_fields(tree: ast.Module, models: Dict[str, dict]) -> List[TestResult]:
    """Grille Q2 / Q9 : les champs contraints passent par Field(...) ; les optionnels sont Optional."""
    classes = _classes(tree)
    results = []
    for model, cfg in models.items():
        cls = classes.get(model)
        if cls is None:
            results.append(_ko(f"{model} : champs avec Field()", f"classe {model} introuvable",
                               f"class {model}(BaseModel)"))
            continue
        fields = _fields(cls)
        problems = []
        for f in cfg.get("field_calls", []):
            node = fields.get(f)
            if node is None:
                problems.append(f"champ {f} absent")
            elif not (isinstance(node.value, ast.Call) and _name(node.value) == "Field"):
                problems.append(f"{f} n'utilise pas Field(...) : {ast.unparse(node)}")
            elif not [k for k in node.value.keywords if k.arg not in ("default", "description", "title")]:
                problems.append(f"{f} : Field(...) sans contrainte : {ast.unparse(node)}")
        for f in cfg.get("optional", []):
            node = fields.get(f)
            if node is not None and not _is_optional(node.annotation):
                problems.append(f"{f} n'est pas typé Optional : {ast.unparse(node.annotation)}")
        results.append(_ko(f"{model} : contraintes avec Field()", "\n".join(problems),
                           "chaque champ contraint s'écrit nom: type = Field(..., ge=/le=/min_length=/max_length=)")
                       if problems else _ok(f"{model} : contraintes avec Field()"))
    return results


def check_demo_code(tree: ast.Module, models: List[str]) -> List[TestResult]:
    """Grille Q2 : une fonction main(), et l'erreur vient d'un vrai modèle invalide attrapé
    dans un try / except (pas une sortie codée en dur)."""
    results = []
    has_main = any(isinstance(n, ast.FunctionDef) and n.name == "main" for n in tree.body)
    results.append(_ok("fonction main() présente") if has_main else
                   _ko("fonction main() présente", "aucune fonction main au niveau du module",
                       "def main() -> None: ... (démonstration demandée par le sujet)"))

    caught = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        builds = any(isinstance(c, ast.Call) and _name(c) in set(models) | {"model_validate"}
                     for stmt in node.body for c in ast.walk(stmt))
        handled = any(h.type is None or any(_name(t) in ("ValidationError", "ValueError", "Exception")
                                            for t in ([h.type] if not isinstance(h.type, ast.Tuple)
                                                      else h.type.elts))
                      for h in node.handlers)
        if builds and handled:
            caught.append(node.lineno)
    results.append(_ok("erreur de validation réellement levée et attrapée") if caught else
                   _ko("erreur de validation réellement levée et attrapée",
                       f"aucun try: {models[0]}(...) except ValidationError",
                       f"try:\n    {models[0]}(<données invalides>)\nexcept ValidationError as e:\n"
                       "    print(e.errors()[0][\"msg\"])  (pas de message codé en dur)"))
    return results


def check_validators(tree: ast.Module, models: List[str]) -> List[TestResult]:
    """Grille Q4 / Q5 / Q9 : @model_validator(mode='after') qui renvoie self."""
    classes = _classes(tree)
    results = []
    for model in models:
        name = f"{model} : @model_validator(mode='after') + return self"
        cls = classes.get(model)
        if cls is None:
            results.append(_ko(name, f"classe {model} introuvable", f"class {model}(BaseModel)"))
            continue
        found, problems = False, []
        for fn in cls.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            for dec in fn.decorator_list:
                if _name(dec) != "model_validator":
                    continue
                found = True
                mode = next((k.value for k in getattr(dec, "keywords", []) if k.arg == "mode"), None)
                if not (isinstance(mode, ast.Constant) and mode.value == "after"):
                    problems.append(f"{fn.name} : mode={ast.unparse(mode) if mode else 'absent'} "
                                    "(le sujet demande mode='after')")
                returns = [r for r in ast.walk(fn) if isinstance(r, ast.Return)]
                if not any(isinstance(r.value, ast.Name) and r.value.id == "self" for r in returns):
                    problems.append(f"{fn.name} ne fait pas return self")
        if not found:
            problems.append(f"aucune méthode décorée par @model_validator dans {model}")
        results.append(_ko(name, "\n".join(problems), "@model_validator(mode='after')\n"
                                                       "def check(self) -> \"Model\": ... return self")
                       if problems else _ok(name))
    return results


def check_v1(files: Dict[str, Path]) -> TestResult:
    """Grille Q1 / Q9 : aucune fonctionnalité dépréciée de Pydantic v1."""
    problems = []
    for rel, path in files.items():
        tree, _ = _parse(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            where = f"{rel}:{getattr(node, 'lineno', '?')}"
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("pydantic"):
                if node.module.startswith("pydantic.v1"):
                    problems.append(f"{where} : import de pydantic.v1")
                for a in node.names:
                    if a.name in _V1_DECORATORS:
                        problems.append(f"{where} : from pydantic import {a.name} (v1)")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if _name(dec) in _V1_DECORATORS:
                        problems.append(f"{where} : @{_name(dec)} (v1, utiliser @model_validator)")
            elif isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, ast.ClassDef) and sub.name == "Config":
                        problems.append(f"{rel}:{sub.lineno} : class Config (v1, utiliser model_config)")
            elif isinstance(node, ast.Call):
                if _name(node) == "Field":
                    for k in node.keywords:
                        if k.arg in _V1_FIELD_KWARGS:
                            problems.append(f"{where} : Field({k.arg}=...) (v1)")
                elif isinstance(node.func, ast.Attribute) and node.func.attr in _V1_METHODS:
                    problems.append(f"{where} : .{node.func.attr}() (v1, utiliser model_dump / "
                                    "model_validate...)")
            elif isinstance(node, ast.Attribute) and node.attr == "__fields__":
                problems.append(f"{where} : __fields__ (v1, utiliser model_fields)")
    return (_ko("aucune syntaxe Pydantic v1", "\n".join(problems),
                "@model_validator, model_dump(), model_config, Field(pattern=...)")
            if problems else _ok("aucune syntaxe Pydantic v1"))


def check_imports(files: Dict[str, Path], allowed: List[str]) -> List[TestResult]:
    results = []
    for rel, path in files.items():
        tree, _ = _parse(path)
        if tree is None:
            results.append(_skip(f"{rel} : imports autorisés", "le fichier ne compile pas"))
            continue
        bad = []
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module]
            elif isinstance(node, ast.Call) and _name(node) in ("__import__", "import_module"):
                bad.append(f"ligne {node.lineno} : import dynamique ({ast.unparse(node)})")
            for m in mods:
                if m.split(".")[0] not in allowed:
                    bad.append(f"ligne {node.lineno} : import {m}")
        results.append(_ko(f"{rel} : imports autorisés", "\n".join(bad),
                           ", ".join(allowed) or "aucun import (le sujet n'en autorise pas)")
                       if bad else _ok(f"{rel} : imports autorisés"))
    return results


# --------------------------------------------------------------------------- exécution


def _short_traceback(stderr: str, rel: str) -> str:
    """Garde les lignes du fichier de l'élève et le message d'erreur final."""
    lines = stderr.rstrip().splitlines()
    keep = []
    for i, line in enumerate(lines):
        if line.strip().startswith("File ") and Path(rel).name in line:
            keep.append(line.strip())
            if i + 1 < len(lines):
                keep.append("    " + lines[i + 1].strip())
    err = next((x for x in lines if re.match(r"^[\w.]+(Error|Exception|Exit)\b", x)), lines[-1] if lines else "")
    return "\n".join(keep[-4:] + [err])


def run_demo(python: str, student_dir: Path, rel: str, pydantic: bool = True) -> List[TestResult]:
    """Grille : « Run the command: python3 exN/fichier.py ». pydantic=False : seulement
    « ne plante pas et affiche quelque chose » (le comportement est testé par checks/exN.py)."""
    cmd = f"python3 {rel}"
    try:
        proc = subprocess.run([python, rel], cwd=student_dir, capture_output=True, text=True,
                              timeout=20, errors="replace", stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return [_ko(f"{cmd} s'exécute sans erreur", "timeout après 20s", "le programme se termine")]
    out = proc.stdout + proc.stderr
    if proc.returncode != 0 or "Traceback" in proc.stderr:
        return [_ko(f"{cmd} s'exécute sans erreur", _short_traceback(proc.stderr, rel) or _tail(out, 8),
                    "code de retour 0, aucun Traceback")]
    results = [_ok(f"{cmd} s'exécute sans erreur")]
    if not pydantic:
        results.append(_ok(f"{cmd} affiche quelque chose") if proc.stdout.strip() else
                       _ko(f"{cmd} affiche quelque chose", "rien n'est affiché",
                           "la démonstration du sujet"))
        return results
    low = proc.stdout.lower()
    problems = []
    if not proc.stdout.strip():
        problems.append("rien n'est affiché")
    else:
        if not any(w in low for w in ("valid", "created", "créé")):
            problems.append("aucun cas valide affiché (« Valid ... created »)")
        if not any(w in low for w in ("error", "erreur", "invalid")):
            problems.append("aucune erreur de validation affichée")
    results.append(_ko("la démo affiche un cas valide et une erreur", "\n".join(problems) + "\n--- sortie ---\n"
                       + _tail(proc.stdout, 10), "un cas valide puis « Expected validation error: ... »")
                   if problems else _ok("la démo affiche un cas valide et une erreur"))
    return results


def run_checks(python: str, project_dir: Path, student_file: Path, check: str) -> List[TestResult]:
    """Lance checks/exN.py dans le Python de l'élève et relit ses résultats (JSON)."""
    with tempfile.TemporaryDirectory(prefix="melo_py_") as tmp:
        tmpd = Path(tmp)
        shutil.copy(HARNESS, tmpd / "py_harness.py")
        script = tmpd / Path(check).name
        shutil.copy(project_dir / check, script)
        out_json = tmpd / "results.json"
        try:
            proc = subprocess.run([python, str(script), str(student_file), str(out_json)],
                                  cwd=tmpd, capture_output=True, text=True, timeout=60,
                                  errors="replace", stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return [_ko("tests du comportement", "timeout après 60s (boucle infinie ? input() ?)",
                        "les tests se terminent")]
        if not out_json.exists():
            return [TestResult("tests du comportement", False, "erreur interne de Melo",
                               got=_tail(proc.stdout + proc.stderr, 8), expected="résultats JSON")]
        raw = json.loads(out_json.read_text())
    results = []
    for r in raw:
        results.append(TestResult(r["name"], r["passed"], r.get("message", ""), input=r.get("input"),
                                  got=r.get("got"), expected=r.get("expected"), rule=r.get("rule")))
    return results


def run_flake8(python: str, info: Dict[str, object], student_dir: Path, files: List[str]) -> TestResult:
    """Grille Q8 : flake8 sans aucune erreur."""
    name = "flake8 : aucune erreur"
    if info.get("flake8"):
        cmd = [python, "-m", "flake8"]
    elif _python_info(sys.executable) and _python_info(sys.executable).get("flake8"):
        cmd = [sys.executable, "-m", "flake8"]
    elif shutil.which("flake8"):
        cmd = ["flake8"]
    else:
        return _skip(name, "flake8 n'est pas installé (pip install flake8 dans ton venv)")
    rc, out = _sh(cmd + files, student_dir, timeout=60)
    if rc == 0:
        return _ok(name)
    return _ko(name, _tail(out, 15), "aucune sortie de flake8", inp="flake8 " + " ".join(files))


# --------------------------------------------------------------------------- orchestration


def run_python_module(project_dir: Path, student_dir: Path, only: Optional[str] = None) -> bool:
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

    exercises: Dict[str, dict] = project["exercises"]
    files = {cfg["file"]: student_dir / cfg["file"] for cfg in exercises.values()}
    present = {rel: p for rel, p in files.items() if p.is_file()}
    if not present:
        print(f"{RED}Aucun fichier du sujet trouvé dans {student_dir}{RESET} "
              f"({', '.join(files)}).")
        print("  clone Melo dans le dossier de ton module : Melo teste son dossier parent.")
        return False

    python, info, tried = find_python(student_dir)
    if python is None or info is None:
        print(f"{RED}Aucun interpréteur Python utilisable.{RESET}")
        return False
    # Module sans dépendance (ex. Garden Guardian) : pas besoin de pydantic pour lancer les tests.
    uses_pydantic = "pydantic" in str(project.get("requires") or "")
    ready = bool(info["pydantic"]) or not uses_pydantic
    version = ".".join(str(v) for v in info["version"])
    print(f"Test de {pname} dans {student_dir}")
    print(f"Python utilisé : {python} ({version})")
    if not ready:
        print(f"{YELLOW}pydantic introuvable (essayé : {', '.join(tried)}).{RESET}")
        print(f"  crée un venv dans ton dossier : python3 -m venv venv && venv/bin/pip install "
              f"{project.get('requires', 'pydantic')}")
    print()

    def rendu() -> List[TestResult]:
        results = []
        for rel, path in files.items():
            results.append(_ok(f"{rel} présent") if path.is_file() else
                           _ko(f"{rel} présent", "fichier absent", rel))
        extra = []
        for rel in files:
            folder = (student_dir / rel).parent
            if folder.is_dir():
                for p in folder.rglob("*"):
                    if p.is_file() and "__pycache__" not in p.parts and p != student_dir / rel:
                        extra.append(p.relative_to(student_dir).as_posix())
        results.append(_ko("aucun fichier en trop dans exN/", "\n".join(extra),
                           "seulement les fichiers demandés par le sujet") if extra else
                       _ok("aucun fichier en trop dans exN/"))
        return results

    def exercise(ex: str) -> Callable[[], List[TestResult]]:
        def run() -> List[TestResult]:
            cfg = exercises[ex]
            rel, path = cfg["file"], student_dir / cfg["file"]
            if not path.is_file():
                return [_ko(f"{rel} présent", "fichier absent", rel)]
            tree, err = _parse(path)
            if tree is None:
                return [_ko(f"{rel} compile", err or "", "un fichier Python valide")]
            results: List[TestResult] = []
            if ready:
                results += run_demo(python, student_dir, rel, pydantic=uses_pydantic)
            else:
                results.append(_skip(f"python3 {rel}", "pydantic n'est pas installé"))
            if cfg.get("try_models"):
                results += check_demo_code(tree, cfg["try_models"])
            if cfg.get("models"):
                results += check_fields(tree, cfg["models"])
            if cfg.get("model_validator"):
                results += check_validators(tree, cfg["model_validator"])
            if ready:
                results += run_checks(python, project_dir, path, cfg["check"])
            else:
                results.append(_skip("tests du comportement", "pydantic n'est pas installé"))
            return results
        return run

    def pydantic_usage() -> List[TestResult]:
        return [check_v1(present)]

    def qualite() -> List[TestResult]:
        v = tuple(info["version"])
        results = [_ok("Python 3.10 ou plus") if v >= (3, 10) else
                   _ko("Python 3.10 ou plus", version, ">= 3.10")]
        results.append(run_flake8(python, info, student_dir, list(present)))
        return results

    runners: Dict[str, Callable[[], List[TestResult]]] = {
        "rendu": rendu,
        "pydantic": pydantic_usage,
        "imports": lambda: check_imports(present, project["allowed_imports"]),
        "qualite": qualite,
        **{ex: exercise(ex) for ex in exercises},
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
                first = next(r for r in results if not r.passed and not r.skipped)
                print(f"  {RED}{s:<{width}}{RESET}  {t - p} KO  ({first.name})")
                print(f"  {'':<{width}}  → test {s}")
    return all_ok
