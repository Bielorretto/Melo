"""Garden Guardian — ex1 : ft_raise_exception (grille : question 4)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (Spy, capture, describe, finish, func, function_node,  # noqa: E402
                        handler_names, load_student, source_tree, test, tries)

mod = load_student()
RULE = "ex1 : input_temperature() lève une exception hors de 0..40 °C (bornes incluses)"


def valid_range():
    fn = func(mod, "input_temperature")
    problems = []
    for text, want in (("25", 25), ("0", 0), ("40", 40), ("1", 1), ("39", 39)):
        value, err, _ = capture(fn, text)
        if err is not None:
            problems.append(f"input_temperature({text!r}) lève {describe(err)} (doit renvoyer {want})")
        elif value != want or not isinstance(value, int) or isinstance(value, bool):
            problems.append(f"input_temperature({text!r}) renvoie {value!r} au lieu de {want!r}")
    return problems


def out_of_range():
    fn = func(mod, "input_temperature")
    problems = []
    for text in ("100", "41", "-50", "-1"):
        value, err, _ = capture(fn, text)
        if err is None:
            problems.append(f"input_temperature({text!r}) renvoie {value!r} sans lever d'exception")
        elif not isinstance(err, Exception):
            problems.append(f"input_temperature({text!r}) : {describe(err)}")
    return problems


def messages():
    """Le message dit si c'est trop chaud ou trop froid (exemple du sujet)."""
    fn = func(mod, "input_temperature")
    problems = []
    _, hot, _ = capture(fn, "100")
    _, cold, _ = capture(fn, "-50")
    if hot is not None and cold is not None and str(hot) == str(cold):
        problems.append(f"même message pour 100 et -50 : {str(hot)!r}")
    for e, text in ((hot, "100"), (cold, "-50")):
        if e is not None and not str(e).strip():
            problems.append(f"input_temperature({text!r}) lève {type(e).__name__} sans message")
    return problems


def still_rejects_text():
    _, err, _ = capture(func(mod, "input_temperature"), "abc")
    return [] if isinstance(err, Exception) else ["input_temperature('abc') ne lève plus d'exception"]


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
    if err is not None:
        return [f"test_temperature() plante : {describe(err)}"]
    problems = []
    tried = []
    for c in spy.calls:
        try:
            tried.append(int(c["args"][0]))
        except (ValueError, TypeError, IndexError):
            tried.append(None)
    if not any(c["error"] is None for c in spy.calls):
        problems.append("aucune entrée valide testée (ex. \"25\")")
    if None not in tried:
        problems.append("aucune entrée non numérique testée (ex. \"abc\")")
    if not any(t is not None and t > 40 for t in tried):
        problems.append("aucune valeur trop chaude testée (ex. \"100\")")
    if not any(t is not None and t < 0 for t in tried):
        problems.append("aucune valeur trop froide testée (ex. \"-50\")")
    ko = [c for c in spy.calls if c["error"] is not None]
    if ko and len(out) <= ko[0]["end"]:
        problems.append("rien n'est affiché après la première erreur")
    if problems:
        problems.append("--- sortie ---\n" + out.strip()[-500:])
    return problems


test("valeurs de 0 à 40 renvoyées", valid_range, "25, 0, 40 (bornes incluses) renvoyés en int", rule=RULE)
test("trop chaud / trop froid : exception", out_of_range, "\"100\", \"41\", \"-50\", \"-1\" lèvent une exception",
     rule=RULE)
test("messages d'erreur trop chaud / trop froid", messages,
     "« 100°C is too hot for plants (max 40°C) » / « -50°C is too cold ... »", rule=RULE)
test("input_temperature(\"abc\") lève toujours une exception", still_rejects_text, "ValueError", rule=RULE)
test("test_temperature() : try / except ValueError ou Exception", try_except,
     "try:\n    input_temperature(...)\nexcept ValueError as e:\n    print(...)", rule=RULE)
test("test_temperature() : valide, \"abc\", trop chaud, trop froid", test_function,
     "teste \"25\", \"abc\", \"100\", \"-50\" sans planter", rule=RULE)
finish()
