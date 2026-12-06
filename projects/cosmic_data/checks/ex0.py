"""Cosmic Data — ex0 : SpaceStation (grille : questions 2 et 3)."""

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import MISSING, build, cases, finish, get, load_student, test  # noqa: E402

mod = load_student()

BASE = {
    "station_id": "ISS001",
    "name": "International Space Station",
    "crew_size": 6,
    "power_level": 85.5,
    "oxygen_level": 92.3,
    "last_maintenance": "2024-01-15T10:30:00",
}


def station():
    return get(mod, "SpaceStation")


def inherits():
    from pydantic import BaseModel
    cls = station()
    return [] if isinstance(cls, type) and issubclass(cls, BaseModel) else \
        ["SpaceStation n'hérite pas de pydantic.BaseModel"]


def valid():
    inst, err = build(station(), BASE)
    if inst is None:
        return [f"station de l'exemple refusée : {err}"]
    problems = []
    for k in ("station_id", "name", "crew_size", "power_level", "oxygen_level"):
        if getattr(inst, k, None) != BASE[k]:
            problems.append(f"{k} = {getattr(inst, k, None)!r} au lieu de {BASE[k]!r}")
    return problems


def datetime_field():
    inst, err = build(station(), BASE)
    if inst is None:
        return [f"station refusée : {err}"]
    value = getattr(inst, "last_maintenance", None)
    problems = []
    if not isinstance(value, datetime):
        problems.append(f"last_maintenance=\"2024-01-15T10:30:00\" donne {type(value).__name__} "
                        f"({value!r}), pas un datetime")
    elif value != datetime(2024, 1, 15, 10, 30):
        problems.append(f"last_maintenance mal converti : {value!r}")
    problems += cases(station(), BASE, "last_maintenance",
                      [(datetime(2024, 1, 15), True), ("pas une date", False), (MISSING, False)])
    return problems


def default_operational():
    inst, err = build(station(), BASE)
    if inst is None:
        return [f"station refusée : {err}"]
    v = getattr(inst, "is_operational", MISSING)
    if v is MISSING:
        return ["champ is_operational absent du modèle"]
    return [] if v is True else [f"is_operational vaut {v!r} par défaut (attendu True)"]


test("SpaceStation hérite de BaseModel", inherits, "class SpaceStation(BaseModel)")
test("station valide acceptée (exemple du sujet)", valid,
     "l'instance est créée avec les bonnes valeurs", inp=str(BASE))
test("station_id : 3 à 10 caractères",
     lambda: cases(station(), BASE, "station_id",
                   [("ab", False), ("abc", True), ("A" * 10, True), ("A" * 11, False), (MISSING, False)]),
     "2 et 11 caractères refusés, 3 et 10 acceptés, champ obligatoire",
     rule="Field(min_length=3, max_length=10)")
test("name : 1 à 50 caractères",
     lambda: cases(station(), BASE, "name",
                   [("", False), ("X", True), ("N" * 50, True), ("N" * 51, False), (MISSING, False)]),
     "\"\" et 51 caractères refusés, 1 et 50 acceptés", rule="Field(min_length=1, max_length=50)")
test("crew_size : 1 à 20 personnes",
     lambda: cases(station(), BASE, "crew_size",
                   [(0, False), (1, True), (20, True), (21, False), ("abc", False), (MISSING, False)]),
     "0 et 21 refusés, 1 et 20 acceptés", rule="Field(ge=1, le=20)")
test("power_level : 0.0 à 100.0",
     lambda: cases(station(), BASE, "power_level",
                   [(-0.1, False), (0.0, True), (100.0, True), (100.1, False), (MISSING, False)]),
     "-0.1 et 100.1 refusés, 0.0 et 100.0 acceptés", rule="Field(ge=0.0, le=100.0)")
test("oxygen_level : 0.0 à 100.0",
     lambda: cases(station(), BASE, "oxygen_level",
                   [(-0.1, False), (0.0, True), (100.0, True), (100.1, False), (MISSING, False)]),
     "-0.1 et 100.1 refusés, 0.0 et 100.0 acceptés", rule="Field(ge=0.0, le=100.0)")
test("last_maintenance : datetime (une chaîne ISO est convertie)", datetime_field,
     "\"2024-01-15T10:30:00\" devient datetime(2024, 1, 15, 10, 30), une date invalide est refusée")
test("is_operational : True par défaut", default_operational, "is_operational == True sans le préciser")
test("notes : optionnel, 200 caractères max",
     lambda: cases(station(), BASE, "notes",
                   [(MISSING, True), (None, True), ("ok", True), ("n" * 200, True), ("n" * 201, False)]),
     "absent / None acceptés, 200 acceptés, 201 refusés", rule="Optional[str] = Field(default=None, max_length=200)")

finish()
