"""Cosmic Data — ex1 : AlienContact (grille : questions 4 et 5)."""

import os
import sys
from datetime import datetime
from enum import Enum

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from py_harness import (MISSING, build, cases, data, expect, finish, get,  # noqa: E402
                        load_student, test, validation_message)

mod = load_student()

BASE = {
    "contact_id": "AC_2024_001",
    "timestamp": "2024-03-10T22:15:00",
    "location": "Area 51, Nevada",
    "contact_type": "radio",
    "signal_strength": 8.5,
    "duration_minutes": 45,
    "witness_count": 5,
    "message_received": "Greetings from Zeta Reticuli",
}
# Contact « neutre » : ne déclenche aucune règle métier.
CALM = data(BASE, signal_strength=5.0, message_received=MISSING)


def contact():
    return get(mod, "AlienContact")


def enum_values():
    ct = get(mod, "ContactType")
    if not (isinstance(ct, type) and issubclass(ct, Enum)):
        return ["ContactType n'est pas une Enum"]
    values = sorted(str(m.value) for m in ct)
    want = sorted(["radio", "visual", "physical", "telepathic"])
    return [] if values == want else [f"valeurs : {values}"]


def enum_used():
    problems = []
    inst, err = build(contact(), BASE)
    if inst is None:
        return [f"contact refusé : {err}"]
    ct = get(mod, "ContactType")
    if not isinstance(inst.contact_type, ct):
        problems.append(f"contact_type=\"radio\" donne {type(inst.contact_type).__name__}, pas un ContactType")
    problems += cases(contact(), CALM, "contact_type", [("laser", False), (MISSING, False)])
    return problems


def valid():
    inst, err = build(contact(), BASE)
    if inst is None:
        return [f"contact de l'exemple refusé : {err}"]
    if not isinstance(inst, contact()):
        return [f"AlienContact(...) renvoie {type(inst).__name__} : le validateur doit faire return self"]
    problems = []
    if not isinstance(getattr(inst, "timestamp", None), datetime):
        problems.append("timestamp=\"2024-03-10T22:15:00\" n'est pas converti en datetime")
    return problems


def default_verified():
    inst, err = build(contact(), CALM)
    if inst is None:
        return [f"contact refusé : {err}"]
    v = getattr(inst, "is_verified", MISSING)
    if v is MISSING:
        return ["champ is_verified absent du modèle"]
    return [] if v is False else [f"is_verified vaut {v!r} par défaut (attendu False)"]


def rule(bad, good):
    """bad doit être refusé avec un message clair, good accepté."""
    def run():
        problems = [expect(contact(), bad, False, "cas interdit"),
                    expect(contact(), good, True, "cas autorisé")]
        if not any(problems):
            msg = validation_message(contact(), bad) or ""
            if len(msg.strip()) < 10:
                problems.append(f"message d'erreur trop vague : {msg!r}")
        return problems
    return run


test("ContactType : Enum radio, visual, physical, telepathic", enum_values,
     "class ContactType(str, Enum) avec exactement ces 4 valeurs")
test("contact_type utilise l'enum", enum_used,
     "\"radio\" devient ContactType.radio, \"laser\" est refusé")
test("contact valide accepté (exemple du sujet)", valid,
     "l'instance est créée, le validateur renvoie self", inp=str(BASE))
test("contact_id : 5 à 15 caractères",
     lambda: cases(contact(), CALM, "contact_id",
                   [("AC12", False), ("AC123", True), ("AC" + "1" * 13, True), ("AC" + "1" * 14, False)]),
     "4 et 16 caractères refusés, 5 et 15 acceptés", rule="Field(min_length=5, max_length=15)")
test("location : 3 à 100 caractères",
     lambda: cases(contact(), CALM, "location",
                   [("AB", False), ("ABC", True), ("L" * 100, True), ("L" * 101, False)]),
     "2 et 101 caractères refusés, 3 et 100 acceptés", rule="Field(min_length=3, max_length=100)")
test("signal_strength : 0.0 à 10.0",
     lambda: cases(contact(), BASE, "signal_strength",
                   [(-0.1, False), (0.0, True), (10.0, True), (10.1, False)]),
     "-0.1 et 10.1 refusés, 0.0 et 10.0 acceptés", rule="Field(ge=0.0, le=10.0)")
test("duration_minutes : 1 à 1440",
     lambda: cases(contact(), CALM, "duration_minutes",
                   [(0, False), (1, True), (1440, True), (1441, False)]),
     "0 et 1441 refusés, 1 et 1440 acceptés", rule="Field(ge=1, le=1440)")
test("witness_count : 1 à 100",
     lambda: cases(contact(), CALM, "witness_count",
                   [(0, False), (1, True), (100, True), (101, False)]),
     "0 et 101 refusés, 1 et 100 acceptés", rule="Field(ge=1, le=100)")
test("timestamp : datetime obligatoire",
     lambda: cases(contact(), CALM, "timestamp", [("hier soir", False), (MISSING, False)]),
     "une date invalide ou absente est refusée")
test("message_received : Optional ET 500 caractères max",
     lambda: cases(contact(), CALM, "message_received",
                   [(MISSING, True), (None, True), ("m" * 500, True), ("m" * 501, False)]),
     "absent / None acceptés, 500 acceptés, 501 refusés",
     rule="Optional[str] = Field(default=None, max_length=500)")
test("is_verified : False par défaut", default_verified, "is_verified == False sans le préciser")

test("règle : contact_id commence par \"AC\"",
     rule(data(CALM, contact_id="XX_2024_001"), data(CALM, contact_id="AC_2024_002")),
     "\"XX_2024_001\" refusé (avec un message clair), \"AC_2024_002\" accepté")
test("règle : un contact physique doit être vérifié",
     rule(data(CALM, contact_type="physical", is_verified=False),
          data(CALM, contact_type="physical", is_verified=True)),
     "physical + is_verified=False refusé, physical + is_verified=True accepté")
test("règle : télépathie = au moins 3 témoins",
     rule(data(CALM, contact_type="telepathic", witness_count=2),
          data(CALM, contact_type="telepathic", witness_count=3)),
     "telepathic avec 2 témoins refusé, avec 3 accepté")
test("règle : signal > 7.0 => message reçu",
     rule(data(CALM, signal_strength=7.5),
          data(CALM, signal_strength=7.5, message_received="Hello")),
     "signal 7.5 sans message refusé, avec message accepté")
test("règle : signal = 7.0 sans message autorisé",
     lambda: [expect(contact(), data(CALM, signal_strength=7.0), True, "signal 7.0 sans message")],
     "7.0 n'est pas > 7.0 : accepté sans message")

finish()
