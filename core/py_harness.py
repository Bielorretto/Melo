"""Outils des scripts de test des modules Python (lancés avec le Python de l'élève).

Ce fichier est copié à côté d'un script de test (projects/<module>/checks/exN.py) puis
exécuté par l'interpréteur de l'élève (son venv, avec pydantic) : il ne doit utiliser
que la bibliothèque standard. Les résultats sont écrits en JSON dans le fichier donné
en 2e argument, pour ne pas se mélanger avec ce que le code de l'élève affiche.

Usage dans un script de test :
    from py_harness import *
    mod = load_student()
    test("nom du test", lambda: [problèmes...], "ce qui est attendu", rule="...")
    finish()
"""

import contextlib
import importlib.util
import io
import json
import sys
import traceback

RESULTS = []
MISSING = object()  # valeur spéciale : retire le champ des données


def load_student():
    """Importe le fichier de l'élève (argv[1]) sans lancer son main() (__name__ != __main__)."""
    path = sys.argv[1]
    spec = importlib.util.spec_from_file_location("student_module", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["student_module"] = mod
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            spec.loader.exec_module(mod)
    except BaseException as e:  # SystemExit compris : un exit() hors du main
        RESULTS.append({"name": "import du fichier", "passed": False, "message": "KO",
                        "got": _last_line(e), "expected": "le fichier s'importe sans erreur",
                        "input": f"import {path}"})
        finish()
    return mod


def _last_line(e):
    """« TypeError: message » (1re ligne : pydantic ajoute un lien « For further information »)."""
    text = "".join(traceback.format_exception_only(type(e), e)).strip()
    return text.splitlines()[0] if text else type(e).__name__


def get(mod, name):
    """La classe demandée par le sujet ; KeyError lisible si absente."""
    obj = getattr(mod, name, None)
    if obj is None:
        raise LookupError(f"{name} introuvable dans le fichier (nom exigé par le sujet)")
    return obj


def data(base, **over):
    """Copie de base avec des champs remplacés (MISSING = champ retiré)."""
    d = dict(base)
    for k, v in over.items():
        if v is MISSING:
            d.pop(k, None)
        else:
            d[k] = v
    return d


def build(cls, d):
    """(instance, None) si accepté, (None, message d'erreur) si refusé par la validation."""
    from pydantic import ValidationError
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            return cls(**d), None
    except ValidationError as e:
        errs = e.errors()
        return None, (errs[0].get("msg", str(e)) if errs else str(e))


def short(d, limit=70):
    s = ", ".join(f"{k}={v!r}" for k, v in d.items())
    return s if len(s) <= limit else s[:limit - 3] + "..."


def expect(cls, d, ok, label):
    """Un problème (str) si le modèle n'a pas le comportement attendu, sinon None."""
    try:
        inst, err = build(cls, d)
    except Exception as e:  # autre chose qu'une ValidationError : un vrai crash
        return f"{label} : exception {_last_line(e)} (au lieu d'une ValidationError)"
    if ok and inst is None:
        return f"{label} : refusé à tort ({err})"
    if not ok and inst is not None:
        return f"{label} : accepté alors qu'il doit être refusé"
    return None


def cases(cls, base, field, values):
    """values = [(valeur, doit_passer), ...] sur un champ ; renvoie la liste des problèmes."""
    problems = []
    for value, ok in values:
        label = f"{field} absent" if value is MISSING else f"{field}={value!r}"
        if isinstance(value, str) and len(value) > 20:
            label = f"{field}=<{len(value)} caractères>"
        p = expect(cls, data(base, **{field: value}), ok, label)
        if p:
            problems.append(p)
    return problems


def test(name, fn, expected, rule=None, inp=None):
    """fn() renvoie une liste de problèmes (vide = OK). Un crash de fn = KO."""
    try:
        problems = [p for p in fn() if p]
    except Exception as e:
        problems = [_last_line(e)]
    r = {"name": name, "passed": not problems, "message": "OK" if not problems else "KO",
         "expected": expected, "rule": rule, "input": inp}
    if problems:
        r["got"] = "\n".join(problems[:12]) + (f"\n... et {len(problems) - 12} autre(s)"
                                                if len(problems) > 12 else "")
    RESULTS.append(r)


def validation_message(cls, d):
    """Message de la ValidationError (sans le préfixe « Value error, »), ou None si accepté."""
    inst, err = build(cls, d)
    if inst is not None:
        return None
    return err[len("Value error, "):] if err.startswith("Value error, ") else err


# --------------------------------------------------------------------------- fonctions (sans pydantic)


def func(mod, name):
    """La fonction demandée par le sujet ; LookupError lisible si absente."""
    obj = getattr(mod, name, None)
    if not callable(obj):
        raise LookupError(f"fonction {name}() introuvable dans le fichier (nom exigé par le sujet)")
    return obj


def capture(fn, *args):
    """Appelle fn(*args) en capturant ce qu'elle affiche : (valeur, exception ou None, sortie)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            return fn(*args), None, buf.getvalue()
    except BaseException as e:  # SystemExit / KeyboardInterrupt compris : c'est un crash
        return None, e, buf.getvalue()


def describe(e):
    """« ValueError: message » (ou « aucune exception »)."""
    return "aucune exception" if e is None else _last_line(e)


class Spy:
    """Remplace mod.<name> par un espion : chaque appel est noté (arguments, exception levée
    ou valeur renvoyée, position dans la sortie). Les autres fonctions du module qui
    appellent <name> passent par l'espion (elles cherchent le nom dans le module)."""

    def __init__(self, mod, name):
        self.mod, self.name = mod, name
        self.real = func(mod, name)
        self.calls = []  # dicts : args, error, value, start, end (positions dans la sortie)
        self.buf = io.StringIO()

    def __call__(self, *args, **kwargs):
        call = {"args": args, "error": None, "value": None, "start": len(self.buf.getvalue())}
        self.calls.append(call)
        try:
            call["value"] = self.real(*args, **kwargs)
            return call["value"]
        except BaseException as e:
            call["error"] = e
            raise
        finally:
            call["end"] = len(self.buf.getvalue())

    def run(self, fn_name, *args):
        """Lance mod.<fn_name>(*args) avec l'espion en place : (exception ou None, sortie)."""
        fn = func(self.mod, fn_name)
        setattr(self.mod, self.name, self)
        try:
            with contextlib.redirect_stdout(self.buf), contextlib.redirect_stderr(self.buf):
                fn(*args)
            return None, self.buf.getvalue()
        except BaseException as e:
            return e, self.buf.getvalue()
        finally:
            setattr(self.mod, self.name, self.real)


def source_tree():
    """AST du fichier de l'élève (argv[1])."""
    import ast
    with open(sys.argv[1], encoding="utf-8", errors="replace") as f:
        return ast.parse(f.read())


def function_node(tree, name):
    import ast
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise LookupError(f"fonction {name}() introuvable dans le fichier")


def handler_names(handler):
    """Noms des exceptions d'une clause except (« except (A, B) » -> [A, B], « except: » -> [])."""
    import ast
    if handler.type is None:
        return []
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return [t.attr if isinstance(t, ast.Attribute) else getattr(t, "id", "") for t in types]


def tries(node):
    import ast
    return [n for n in ast.walk(node) if isinstance(n, ast.Try)]


def finish():
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(RESULTS, f)
    sys.exit(0)
