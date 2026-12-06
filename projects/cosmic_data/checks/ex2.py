"""Cosmic Data — ex2 : CrewMember / SpaceMission (grille : questions 6 et 7)."""

import os
import sys
from datetime import datetime
from enum import Enum

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (MISSING, build, cases, data, expect, finish, get,  # noqa: E402
                        load_student, test, validation_message)

mod = load_student()


def member(mid, rank, years=10, active=True, name="Sarah Connor"):
    return {"member_id": mid, "name": name, "rank": rank, "age": 40,
            "specialization": "Navigation", "years_experience": years, "is_active": active}


CREW_BASE = member("SC001", "commander")
# Mission courte : la règle d'expérience ne s'applique pas.
BASE = {
    "mission_id": "M2024_MARS",
    "mission_name": "Mars Colony Establishment",
    "destination": "Mars",
    "launch_date": "2024-07-01T09:00:00",
    "duration_days": 200,
    "crew": [member("SC001", "commander"), member("JS002", "lieutenant", name="John Smith"),
             member("AJ003", "officer", name="Alice Johnson")],
    "budget_millions": 2500.0,
}


def crew_cls():
    return get(mod, "CrewMember")


def mission():
    return get(mod, "SpaceMission")


def with_crew(*members, **over):
    return data(BASE, crew=list(members), **over)


def enum_values():
    rank = get(mod, "Rank")
    if not (isinstance(rank, type) and issubclass(rank, Enum)):
        return ["Rank n'est pas une Enum"]
    values = sorted(str(m.value) for m in rank)
    want = sorted(["cadet", "officer", "lieutenant", "captain", "commander"])
    return [] if values == want else [f"valeurs : {values}"]


def crew_alone():
    inst, err = build(crew_cls(), CREW_BASE)
    if inst is None:
        return [f"CrewMember valide refusé : {err}"]
    problems = []
    if not isinstance(inst.rank, get(mod, "Rank")):
        problems.append("rank=\"commander\" n'est pas converti en Rank")
    if getattr(inst, "is_active", MISSING) is not True:
        problems.append(f"is_active vaut {getattr(inst, 'is_active', 'absent')!r} par défaut (attendu True)")
    inst2, _ = build(crew_cls(), data(CREW_BASE, is_active=MISSING))
    if inst2 is not None and inst2.is_active is not True:
        problems.append("is_active n'est pas True par défaut")
    problems += cases(crew_cls(), CREW_BASE, "rank", [("general", False), (MISSING, False)])
    return problems


def valid():
    inst, err = build(mission(), BASE)
    if inst is None:
        return [f"mission de l'exemple refusée : {err}"]
    if not isinstance(inst, mission()):
        return [f"SpaceMission(...) renvoie {type(inst).__name__} : le validateur doit faire return self"]
    problems = []
    if not all(isinstance(c, crew_cls()) for c in inst.crew):
        problems.append("les membres de crew ne sont pas convertis en CrewMember")
    if not isinstance(inst.launch_date, datetime):
        problems.append("launch_date n'est pas converti en datetime")
    return problems


def nested():
    problems = []
    objs = []
    for m in BASE["crew"]:
        inst, err = build(crew_cls(), m)
        if inst is None:
            return [f"CrewMember refusé : {err}"]
        objs.append(inst)
    problems.append(expect(mission(), data(BASE, crew=objs), True, "crew = liste d'objets CrewMember"))
    bad = member("X", "commander")  # member_id trop court
    problems.append(expect(mission(), with_crew(bad, member("JS002", "officer")), False,
                           "un CrewMember invalide dans crew"))
    problems.append(expect(mission(), data(BASE, crew="Sarah"), False, "crew qui n'est pas une liste"))
    return problems


def default_status():
    inst, err = build(mission(), BASE)
    if inst is None:
        return [f"mission refusée : {err}"]
    v = getattr(inst, "mission_status", MISSING)
    return [] if v == "planned" else [f"mission_status vaut {v!r} par défaut (attendu \"planned\")"]


def rule(bad, good, bad_label="cas interdit", good_label="cas autorisé"):
    def run():
        problems = [expect(mission(), bad, False, bad_label), expect(mission(), good, True, good_label)]
        if not any(problems):
            msg = validation_message(mission(), bad) or ""
            if len(msg.strip()) < 10:
                problems.append(f"message d'erreur trop vague : {msg!r}")
        return problems
    return run


cmd = member("SC001", "commander")
cap = member("CP001", "captain")
lt = member("JS002", "lieutenant")
off = member("AJ003", "officer")
cadet = member("CD004", "cadet")

test("Rank : Enum des 5 grades", enum_values,
     "cadet, officer, lieutenant, captain, commander")
test("CrewMember créable seul", crew_alone,
     "CrewMember(...) valide, rank converti en Rank, is_active True par défaut", inp=str(CREW_BASE))
test("member_id : 3 à 10 caractères",
     lambda: cases(crew_cls(), CREW_BASE, "member_id",
                   [("AB", False), ("ABC", True), ("A" * 10, True), ("A" * 11, False)]),
     "2 et 11 refusés, 3 et 10 acceptés", rule="Field(min_length=3, max_length=10)")
test("name : 2 à 50 caractères",
     lambda: cases(crew_cls(), CREW_BASE, "name",
                   [("A", False), ("Al", True), ("N" * 50, True), ("N" * 51, False)]),
     "1 et 51 refusés, 2 et 50 acceptés", rule="Field(min_length=2, max_length=50)")
test("age : 18 à 80 ans",
     lambda: cases(crew_cls(), CREW_BASE, "age", [(17, False), (18, True), (80, True), (81, False)]),
     "17 et 81 refusés, 18 et 80 acceptés", rule="Field(ge=18, le=80)")
test("specialization : 3 à 30 caractères",
     lambda: cases(crew_cls(), CREW_BASE, "specialization",
                   [("AB", False), ("ABC", True), ("S" * 30, True), ("S" * 31, False)]),
     "2 et 31 refusés, 3 et 30 acceptés", rule="Field(min_length=3, max_length=30)")
test("years_experience : 0 à 50 ans",
     lambda: cases(crew_cls(), CREW_BASE, "years_experience",
                   [(-1, False), (0, True), (50, True), (51, False)]),
     "-1 et 51 refusés, 0 et 50 acceptés", rule="Field(ge=0, le=50)")

test("mission valide acceptée (exemple du sujet)", valid,
     "l'instance est créée, crew devient une liste de CrewMember", inp="Mars Colony Establishment, 3 membres")
test("crew : modèles imbriqués", nested,
     "objets CrewMember acceptés, un membre invalide fait échouer la mission")
test("mission_id : 5 à 15 caractères",
     lambda: cases(mission(), BASE, "mission_id",
                   [("M123", False), ("M1234", True), ("M" * 15, True), ("M" * 16, False)]),
     "4 et 16 refusés, 5 et 15 acceptés", rule="Field(min_length=5, max_length=15)")
test("mission_name : 3 à 100 caractères",
     lambda: cases(mission(), BASE, "mission_name",
                   [("AB", False), ("ABC", True), ("N" * 100, True), ("N" * 101, False)]),
     "2 et 101 refusés, 3 et 100 acceptés", rule="Field(min_length=3, max_length=100)")
test("destination : 3 à 50 caractères",
     lambda: cases(mission(), BASE, "destination",
                   [("AB", False), ("ABC", True), ("D" * 50, True), ("D" * 51, False)]),
     "2 et 51 refusés, 3 et 50 acceptés", rule="Field(min_length=3, max_length=50)")
test("duration_days : 1 à 3650",
     lambda: cases(mission(), BASE, "duration_days",
                   [(0, False), (1, True), (3650, True), (3651, False)]),
     "0 et 3651 refusés, 1 et 3650 acceptés", rule="Field(ge=1, le=3650)")
test("crew : 1 à 12 membres",
     lambda: [expect(mission(), with_crew(), False, "crew vide"),
              expect(mission(), with_crew(*[member(f"SC{i:03}", "commander") for i in range(12)]),
                     True, "12 membres"),
              expect(mission(), with_crew(*[member(f"SC{i:03}", "commander") for i in range(13)]),
                     False, "13 membres")],
     "0 et 13 membres refusés, 1 et 12 acceptés", rule="Field(min_length=1, max_length=12)")
test("budget_millions : 1.0 à 10000.0",
     lambda: cases(mission(), BASE, "budget_millions",
                   [(0.99, False), (1.0, True), (10000.0, True), (10000.1, False)]),
     "0.99 et 10000.1 (hors budget) refusés, 1.0 et 10000.0 acceptés", rule="Field(ge=1.0, le=10000.0)")
test("mission_status : \"planned\" par défaut", default_status, "mission_status == \"planned\"")

test("règle : mission_id commence par \"M\"",
     rule(data(BASE, mission_id="X2024_MARS"), data(BASE, mission_id="M2024_MOON")),
     "\"X2024_MARS\" refusé, \"M2024_MOON\" accepté")
test("règle : au moins un Commander ou un Captain",
     lambda: [*rule(with_crew(lt, off, cadet), with_crew(cmd, off), "sans commander ni captain",
                    "avec un commander")(),
              expect(mission(), with_crew(cap, off), True, "avec seulement un captain")],
     "équipage sans commander/captain refusé, un commander OU un captain suffit")
test("règle : mission > 365 jours => 50% d'expérimentés (5+ ans)",
     lambda: [*rule(with_crew(cmd, member("JS002", "officer", 4), member("AJ003", "officer", 2),
                              duration_days=366),
                    with_crew(cmd, member("JS002", "officer", 4), duration_days=366),
                    "366 jours, 1 expérimenté sur 3", "366 jours, 1 expérimenté sur 2 (50%)")(),
              expect(mission(), with_crew(cmd, member("JS002", "officer", 4), member("AJ003", "officer", 5),
                                          duration_days=366), True, "366 jours, 2 expérimentés sur 3"),
              expect(mission(), with_crew(member("SC001", "commander", 0), member("JS002", "officer", 0),
                                          duration_days=365), True, "365 jours sans expérimentés"),
              expect(mission(), with_crew(cmd, member("JS002", "officer", 4), member("AJ003", "officer", 4),
                                          duration_days=900), False, "900 jours, 1 expérimenté sur 3")],
     "> 365 jours : au moins la moitié avec years_experience >= 5 ; 365 jours : pas de contrainte")
test("règle : tout l'équipage est actif",
     rule(with_crew(cmd, member("JS002", "officer", active=False)), with_crew(cmd, off),
          "un officer inactif", "tous actifs"),
     "un membre inactif fait refuser la mission")
test("règle : Commander actif + Captain inactif refusé",
     lambda: [expect(mission(), with_crew(cmd, member("CP001", "captain", active=False)), False,
                     "commander actif + captain inactif")],
     "refusé : le commander suffit pour le grade, mais le captain inactif est interdit")

finish()
