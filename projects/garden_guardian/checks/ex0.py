"""Garden Guardian — ex0 : ft_first_exception (grille : question 3)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (Spy, capture, describe, finish, func, function_node,  # noqa: E402
                        handler_names, load_student, source_tree, test, tries)

mod = load_student()
RULE = "ex0 : input_temperature(temp_str) convertit en int ; test_temperature() attrape l'erreur"


def returns_int():
    fn = func(mod, "input_temperature")
    problems = []
    for text, want in (("25", 25), ("0", 0), ("-5", -5), ("100", 100)):
        value, err, _ = capture(fn, text)
        if err is not None:
            problems.append(f"input_temperature({text!r}) lève {describe(err)}")
        elif value != want or not isinstance(value, int) or isinstance(value, bool):
            problems.append(f"input_temperature({text!r}) renvoie {value!r} au lieu de {want!r} (int)")
    return problems


def raises_on_bad_input():
    fn = func(mod, "input_temperature")
    problems = []
    for text in ("abc", "", "2.5x"):
        value, err, _ = capture(fn, text)
        if err is None:
            problems.append(f"input_temperature({text!r}) renvoie {value!r} sans lever d'exception "
                            "(c'est test_temperature() qui doit l'attraper)")
        elif not isinstance(err, Exception):
            problems.append(f"input_temperature({text!r}) : {describe(err)}")
    return problems


def try_except():
    node = function_node(source_tree(), "test_temperature")
    for t in tries(node):
        for h in t.handlers:
            names = handler_names(h)
            if not names or "ValueError" in names or "Exception" in names:
                return []
    return ["aucun try / except ValueError (ou Exception) dans test_temperature()"]


def test_function():
    spy = Spy(mod, "input_temperature")
    err, out = spy.run("test_temperature")
    problems = []
    if err is not None:
        return [f"test_temperature() plante : {describe(err)}"]
    ok = [c for c in spy.calls if c["error"] is None]
    ko = [c for c in spy.calls if c["error"] is not None]
    if not ok:
        problems.append("test_temperature() ne teste aucune entrée valide (ex. \"25\")")
    if not ko:
        problems.append("test_temperature() ne teste aucune entrée invalide (ex. \"abc\")")
    elif len(out) <= ko[0]["end"]:
        problems.append("rien n'est affiché après l'erreur : le message d'erreur et la suite "
                        "du programme manquent")
    if not out.strip():
        problems.append("test_temperature() n'affiche rien")
    if problems:
        problems.append("--- sortie ---\n" + out.strip()[-500:])
    return problems


test("input_temperature(\"25\") renvoie 25", returns_int, "un int, pour toute chaîne de nombre entier",
     rule=RULE)
test("input_temperature(\"abc\") lève une exception", raises_on_bad_input,
     "ValueError (int() échoue), attrapée plus tard par test_temperature()", rule=RULE)
test("test_temperature() : try / except ValueError ou Exception", try_except,
     "try:\n    input_temperature(...)\nexcept ValueError as e:\n    print(...)", rule=RULE)
test("test_temperature() : cas valide + cas invalide, sans planter", test_function,
     "teste \"25\" et \"abc\", affiche l'erreur et continue", rule=RULE)
finish()
