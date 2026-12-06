"""Garden Guardian — ex3 : ft_custom_errors (grille : question 6)."""

import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import finish, get, handler_names, load_student, source_tree, test  # noqa: E402

mod = load_student()
RULE = "ex3 : GardenError(Exception), PlantError(GardenError), WaterError(GardenError)"


def hierarchy():
    problems = []
    garden = get(mod, "GardenError")
    if not (isinstance(garden, type) and issubclass(garden, Exception)):
        problems.append("GardenError n'hérite pas de Exception")
    for name in ("PlantError", "WaterError"):
        cls = get(mod, name)
        if not (isinstance(cls, type) and isinstance(garden, type) and issubclass(cls, garden)):
            problems.append(f"{name} n'hérite pas de GardenError")
    plant, water = get(mod, "PlantError"), get(mod, "WaterError")
    if isinstance(plant, type) and isinstance(water, type) and (issubclass(plant, water) or issubclass(water, plant)):
        problems.append("PlantError et WaterError ne doivent pas hériter l'une de l'autre")
    return problems


def default_message():
    """Recode de la grille : raise PlantError() sans paramètre affiche le message par défaut."""
    problems = []
    for name in ("GardenError", "PlantError", "WaterError"):
        try:
            e = get(mod, name)()
        except Exception as err:
            problems.append(f"{name}() sans argument plante : {type(err).__name__}: {err}")
            continue
        if not str(e).strip():
            problems.append(f"str({name}()) est vide : aucun message par défaut")
    return problems


def custom_message():
    problems = []
    for name, msg in (("PlantError", "The tomato plant is wilting!"),
                      ("WaterError", "Not enough water in the tank!")):
        try:
            e = get(mod, name)(msg)
        except Exception as err:
            problems.append(f"{name}({msg!r}) plante : {type(err).__name__}: {err}")
            continue
        if msg not in str(e):
            problems.append(f"str({name}({msg!r})) = {str(e)!r}")
    return problems


def demo():
    tree = source_tree()
    raised, caught = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise) and node.exc is not None:
            target = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            raised.add(getattr(target, "id", getattr(target, "attr", "")))
        elif isinstance(node, ast.ExceptHandler):
            caught.update(handler_names(node))
    problems = [f"{n} n'est jamais levée (raise {n}(...))" for n in ("PlantError", "WaterError")
                if n not in raised]
    problems += [f"aucun except {n}" for n in ("PlantError", "WaterError") if n not in caught]
    if "GardenError" not in caught:
        problems.append("aucun except GardenError (montrer qu'il attrape toutes les erreurs du jardin)")
    return problems


test("hiérarchie des exceptions", hierarchy, "GardenError(Exception), PlantError(GardenError), "
     "WaterError(GardenError)", rule=RULE)
test("raise PlantError() : message par défaut", default_message,
     "un message par défaut non vide (ex. « Unknown plant error »)", rule=RULE)
test("PlantError(\"msg\") garde le message donné", custom_message, "str(PlantError(\"msg\")) == \"msg\"",
     rule=RULE)
test("démo : erreurs levées puis attrapées", demo,
     "raise PlantError / WaterError, except PlantError, except WaterError, except GardenError",
     rule=RULE)
finish()
