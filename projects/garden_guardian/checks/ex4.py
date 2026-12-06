"""Garden Guardian — ex4 : ft_finally_block (grille : question 7)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (Spy, capture, describe, finish, func, function_node,  # noqa: E402
                        get, load_student, source_tree, test, tries)

mod = load_student()
RULE = "ex4 : water_plant() lève PlantError si plant_name.capitalize() != plant_name ; finally toujours exécuté"
OPEN_WORDS = ("open", "ouvr", "start", "démarr")
CLOSE_WORDS = ("clos", "ferm", "clean", "stop", "shut")


def plant_error():
    cls = get(mod, "PlantError")
    return [] if isinstance(cls, type) and issubclass(cls, Exception) else \
        ["PlantError n'est pas une exception"]


def capitalized_ok():
    fn = func(mod, "water_plant")
    problems = []
    for name in ("Tomato", "Lettuce", "Carrots", "Basil"):
        _, err, out = capture(fn, name)
        if err is not None:
            problems.append(f"water_plant({name!r}) lève {describe(err)}")
        elif not out.strip():
            problems.append(f"water_plant({name!r}) n'affiche aucun message de réussite")
    return problems


def not_capitalized():
    fn = func(mod, "water_plant")
    cls = get(mod, "PlantError")
    problems = []
    for name in ("lettuce", "tOMATO", "TOMATO", "carrots"):
        _, err, _ = capture(fn, name)
        if err is None:
            problems.append(f"water_plant({name!r}) ne lève rien")
        elif not isinstance(err, cls):
            problems.append(f"water_plant({name!r}) lève {describe(err)} au lieu de PlantError")
    return problems


def structure():
    node = function_node(source_tree(), "test_watering_system")
    for t in tries(node):
        if t.handlers and t.finalbody:
            return []
    return ["aucun try / except / finally dans test_watering_system()"]


def watering_test():
    spy = Spy(mod, "water_plant")
    err, out = spy.run("test_watering_system")
    if err is not None:
        return [f"test_watering_system() plante : {describe(err)}"]
    low = out.lower()
    problems = []
    if not any(c["error"] is None for c in spy.calls):
        problems.append("aucun arrosage réussi testé (noms valides)")
    ko = [c for c in spy.calls if c["error"] is not None]
    if not ko:
        problems.append("aucun nom invalide testé (ex. \"lettuce\")")
    else:
        first = spy.calls.index(ko[0])
        if len(spy.calls) > first + 1:
            problems.append("des plantes sont encore arrosées après l'erreur (il faut arrêter le test "
                            "et revenir au main)")
        after = low[ko[0]["end"]:]
        if not any(w in after for w in CLOSE_WORDS):
            problems.append("aucun message de fermeture après l'erreur (le finally doit s'exécuter)")
    if spy.calls:
        before = low[:spy.calls[0]["start"]]
        if not any(w in before for w in OPEN_WORDS):
            problems.append("aucun message d'ouverture avant le premier arrosage")
    if problems:
        problems.append("--- sortie ---\n" + out.strip()[-600:])
    return problems


test("PlantError définie", plant_error, "class PlantError(...) (reprise de l'ex3)", rule=RULE)
test("water_plant(\"Tomato\") réussit et affiche un message", capitalized_ok,
     "« Watering Tomato: [OK] »", rule=RULE)
test("water_plant(\"lettuce\") lève PlantError", not_capitalized,
     "PlantError quand plant_name.capitalize() != plant_name", rule=RULE)
test("test_watering_system() : try / except / finally", structure,
     "try:\n    water_plant(...)\nexcept PlantError:\n    return\nfinally:\n    print(\"Closing ...\")",
     rule=RULE)
test("test_watering_system() : ouverture, arrêt sur erreur, fermeture", watering_test,
     "Opening..., plantes valides, erreur -> arrêt, Closing... toujours affiché", rule=RULE)
finish()
