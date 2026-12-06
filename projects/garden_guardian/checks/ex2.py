"""Garden Guardian — ex2 : ft_different_errors (grille : question 5)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (Spy, capture, describe, finish, func, function_node,  # noqa: E402
                        handler_names, load_student, source_tree, test, tries)

mod = load_student()
RULE = "ex2 : garden_operations(0..3) lève ValueError, ZeroDivisionError, FileNotFoundError, TypeError"
WANTED = ["ValueError", "ZeroDivisionError", "FileNotFoundError", "TypeError"]


def operations():
    fn = func(mod, "garden_operations")
    problems, seen = [], []
    for n in range(4):
        _, err, _ = capture(fn, n)
        name = type(err).__name__ if err is not None else None
        if name not in WANTED:
            problems.append(f"garden_operations({n}) : {describe(err)} (attendu : une des 4 erreurs)")
        elif name in seen:
            problems.append(f"garden_operations({n}) lève encore {name}")
        seen.append(name)
    missing = [w for w in WANTED if w not in seen]
    if missing:
        problems.append("jamais levée(s) : " + ", ".join(missing))
    return problems


def no_error_otherwise():
    fn = func(mod, "garden_operations")
    problems = []
    for n in (4, 5, -1, 42):
        _, err, _ = capture(fn, n)
        if err is not None:
            problems.append(f"garden_operations({n}) lève {describe(err)}")
    return problems


def single_try():
    node = function_node(source_tree(), "test_error_types")
    best = set()
    for t in tries(node):
        names = {n for h in t.handlers for n in handler_names(h)}
        if all(w in names for w in WANTED):
            return []
        best = max(best, names & set(WANTED), key=len)
    return ["aucun try: dont les except attrapent les 4 erreurs"
            + (f" (au mieux : {', '.join(sorted(best))})" if best else "")]


def test_function():
    spy = Spy(mod, "garden_operations")
    err, out = spy.run("test_error_types")
    if err is not None:
        return [f"test_error_types() plante : {describe(err)}"]
    raised = {type(c["error"]).__name__ for c in spy.calls if c["error"] is not None}
    problems = [f"{w} n'est jamais déclenchée par test_error_types()" for w in WANTED if w not in raised]
    if not any(c["error"] is None for c in spy.calls):
        problems.append("aucune opération sans erreur testée (ex. garden_operations(4))")
    if not out.strip():
        problems.append("test_error_types() n'affiche rien")
    if problems:
        problems.append("--- sortie ---\n" + out.strip()[-500:])
    return problems


test("garden_operations(0..3) : 4 erreurs différentes", operations,
     "0 ValueError, 1 ZeroDivisionError, 2 FileNotFoundError, 3 TypeError", rule=RULE)
test("garden_operations(autre) : aucune erreur", no_error_otherwise, "la fonction se termine normalement",
     rule=RULE)
test("test_error_types() : un try:, un except par type d'erreur", single_try,
     "try:\n    garden_operations(n)\nexcept ValueError ...\nexcept ZeroDivisionError ...\n"
     "except FileNotFoundError ...\nexcept TypeError ...", rule=RULE)
test("test_error_types() : chaque erreur attrapée, le programme continue", test_function,
     "les 4 erreurs déclenchées puis attrapées, puis une opération réussie", rule=RULE)
finish()
