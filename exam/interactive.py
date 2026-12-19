
import random
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml
from rich.console import Console
from rich.panel import Panel

from core.report import print_results
from core.runner import find_exercise, load_manifest, run_exercise
from exam.browser import QUIT as QUIT_BROWSER, browse_exercises

console = Console()

BACK = ("r", "retour", "back")
QUIT = ("q", "quit", "exit")

NORMAL, HARD, BROWSE = "normal", "hard", "browse"


def _ask(prompt: str) -> str:
    """Lit un choix ; q / Ctrl+D / Ctrl+C quittent Melo."""
    try:
        choice = console.input(f"[cyan]>[/] {prompt}").strip()
    except (EOFError, KeyboardInterrupt):
        choice = "q"
    if choice.lower() in QUIT:
        console.print("[yellow]À bientôt ![/]")
        sys.exit(0)
    return choice


def show_help() -> None:
    text = (
        "[bold]📄 test[/]  compile et teste ton code\n"
        "[bold]📄 next[/]  exercice suivant du niveau\n"
        "[bold]📄 sujet[/]  réaffiche le sujet de l'exercice\n"
        "[bold]📄 re[/]    exercice précédent du niveau\n"
        "[bold]📄 help[/]  réaffiche cette aide\n"
        "[bold]🔙 retour[/] revenir au menu de Melo\n"
        "[bold]📄 quit[/]  quitte Melo"
    )
    console.print(Panel(text, title="Commandes", border_style="green",
                         expand=False, padding=(0, 2)))


def _load_exams(exams_root: Path) -> Dict[str, dict]:
    exams = {}
    if not exams_root.exists():
        return exams
    for path in sorted(exams_root.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data.setdefault("title", path.stem)
        data.setdefault("icon", "🚵")
        data.setdefault("track", "piscine")
        exams[path.stem] = data
    return exams


def _track_label(track: str) -> str:
    return track.replace("_", " ").title()


def _choose_exam(exams: Dict[str, dict], track: str) -> Optional[dict]:
    ordered = [data for data in exams.values() if data["track"] == track]
    while True:
        lines = "\n".join(
            f"[cyan]{i}[/]. {data['icon']} {data['title']}"
            for i, data in enumerate(ordered, start=1)
        )
        console.print(Panel(lines, title=f"🏔️🏔️{_track_label(track)} — exams🏔️🏔️",
                             border_style="blue", expand=False, padding=(0, 2)))
        choice = _ask("choix (numéro, r pour revenir, q pour quitter) : ").lower()

        if choice in BACK:
            return None

        if not choice.isdigit() or not (1 <= int(choice) <= len(ordered)):
            console.print("[red]Choix invalide.[/]")
            continue

        return ordered[int(choice) - 1]


def _choose_action(exam: dict) -> Optional[int]:
    """Après le choix de l'exam : NORMAL, HARD, BROWSE, ou None pour revenir."""
    while True:
        text = ("[cyan]1[/]. 🚀 Passer l'exam\n"
                "[cyan]2[/]. 🔥 Mode hard — tous les exercices, niveau par niveau\n"
                "[cyan]3[/]. 📚 Voir les exercices")
        console.print(Panel(text, title=f"{exam['icon']} {exam['title']}",
                             border_style="blue", expand=False, padding=(0, 2)))
        choice = _ask("choix (numéro, r pour revenir, q pour quitter) : ").lower()

        if choice in BACK:
            return None
        if choice in ("1", "2", "3"):
            return (NORMAL, HARD, BROWSE)[int(choice) - 1]
        console.print("[red]Choix invalide.[/]")


def _choose_starting_level(exam: dict) -> Optional[int]:
    levels = sorted(exam["levels"].keys())
    while True:
        text = f"niveaux : [green]{', '.join(str(l) for l in levels)}[/]"
        console.print(Panel(text, title=exam["title"], border_style="blue",
                             expand=False, padding=(0, 2)))
        choice = _ask("niveau de départ (r pour revenir, q pour quitter) : ").lower()

        if choice in BACK:
            return None

        if not choice.lstrip("-").isdigit() or int(choice) not in exam["levels"]:
            console.print("[red]Niveau invalide.[/]")
            continue

        return int(choice)


def _ensure_student_files(exercise_name: str, exercises_exam_root: Path,
                           rendu_root: Path) -> Path:
    """Crée rendu/<nom_court>/<source>.c si absent."""
    exo_dir = find_exercise(exercises_exam_root, exercise_name)
    manifest = load_manifest(exo_dir)

    folder_name = Path(exercise_name).name
    student_dir = rendu_root / folder_name
    student_dir.mkdir(parents=True, exist_ok=True)

    for source in manifest["sources"]:
        file_path = student_dir / source
        if not file_path.exists():
            file_path.write_text(
                f"/* {exercise_name} — écris ton code ici.\n"
                f" * Sujet : exercises_exam/{exercise_name}\n"
                f" */\n\n",
                encoding="utf-8",
            )

    # Headers fournis par le sujet (includes/*.h.melo) : déposés chez l'élève pour qu'il puisse les inclure.
    for header in (exo_dir / "includes").glob("*.h.melo"):
        target = student_dir / header.name[:-len(".melo")]
        if not target.exists():
            shutil.copy(header, target)

    return student_dir


def _show_readme(exercise_name: str, exercises_exam_root: Path) -> None:
    """Affiche le README.md de l'exercice (dans exercises_exam/) s'il existe,
    dans un panel dédié.
    """
    exo_dir = find_exercise(exercises_exam_root, exercise_name)
    readme_path = exo_dir / "README.md"

    if not readme_path.exists():
        return

    content = readme_path.read_text(encoding="utf-8").strip()
    if not content:
        return

    console.print(Panel(content, title=f"🚵📖 Sujet — {exercise_name}",
                         border_style="cyan", expand=False, padding=(1, 2)))


def _print_current(level: int, exo_name: str, student_dir: Path,
                    exercises_exam_root: Path) -> None:
    text = (
        f"niveau [green]{level}[/]  exercice [cyan]{exo_name}[/]\n"
        f"[dim]{student_dir}/[/]"
    )
    console.print(Panel(text, border_style="green", expand=False, padding=(0, 2)))
    _show_readme(exo_name, exercises_exam_root)


# --------------------------------------------------------------------------- mode hard


def show_hard_help() -> None:
    text = (
        "[bold]📄 test[/]   compile et teste ton code\n"
        "[bold]⏭️  skip[/]   passe à l'exercice suivant (compté comme sauté)\n"
        "[bold]📄 sujet[/]  réaffiche le sujet de l'exercice\n"
        "[bold]📄 help[/]   réaffiche cette aide\n"
        "[bold]🔙 retour[/] arrête l'exam (avec le récap)\n"
        "[bold]📄 quit[/]   quitte Melo"
    )
    console.print(Panel(text, title="🔥 Mode hard — commandes", border_style="red",
                         expand=False, padding=(0, 2)))


def _hard_sequence(exam: dict, start_level: int) -> List[Tuple[int, str]]:
    """Tous les exercices à partir de start_level, niveau par niveau, mélangés
    dans chaque niveau. Un exercice présent à plusieurs niveaux n'est passé qu'une fois."""
    seen = set()
    sequence = []
    for level in sorted(lv for lv in exam["levels"] if lv >= start_level):
        names = [n for n in dict.fromkeys(exam["levels"][level]) if n not in seen]
        random.shuffle(names)
        seen.update(names)
        sequence.extend((level, name) for name in names)
    return sequence


def _print_hard_recap(exam: dict, sequence: List[Tuple[int, str]], status: Dict[str, str]) -> None:
    passed = [n for _, n in sequence if status.get(n) == "ok"]
    skipped = [n for _, n in sequence if status.get(n) == "skip"]
    remaining = [n for _, n in sequence if n not in status]
    lines = [f"[bold]{exam['title']} — mode hard[/]",
             f"score : [bold green]{len(passed)}[/] / {len(sequence)} réussis", ""]
    if passed:
        lines.append("[green]✅ réussis :[/] " + ", ".join(passed))
    if skipped:
        lines.append("[yellow]⏭️  sautés :[/] " + ", ".join(skipped))
    if remaining:
        lines.append("[dim]⏸️  pas faits :[/] " + ", ".join(remaining))
    border = "green" if len(passed) == len(sequence) else "yellow"
    console.print(Panel("\n".join(lines), title="🔥 Récap", border_style=border,
                         expand=False, padding=(0, 2)))


def _run_hard_exam(exam: dict, start_level: int, exercises_exam_root: Path,
                   rendu_root: Path) -> None:
    sequence = _hard_sequence(exam, start_level)
    status: Dict[str, str] = {}  # nom -> "ok" ou "skip"
    position = 0

    def show_current() -> Path:
        level, name = sequence[position]
        in_level = [n for lv, n in sequence if lv == level]
        student_dir = _ensure_student_files(name, exercises_exam_root, rendu_root)
        text = (
            f"🔥 niveau [green]{level}[/] · exo {in_level.index(name) + 1}/{len(in_level)}"
            f" · [cyan]{position + 1}/{len(sequence)}[/] au total\n"
            f"exercice [cyan]{name}[/]\n[dim]{student_dir}/[/]"
        )
        console.print(Panel(text, border_style="red", expand=False, padding=(0, 2)))
        _show_readme(name, exercises_exam_root)
        return student_dir

    show_hard_help()
    student_dir = show_current()

    while True:
        try:
            cmd = console.input("\n[cyan]>[/] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            cmd = "q"

        if cmd in QUIT:
            _print_hard_recap(exam, sequence, status)
            console.print("[yellow]À bientôt ![/]")
            sys.exit(0)
        if cmd in BACK:
            _print_hard_recap(exam, sequence, status)
            return
        if cmd == "help":
            show_hard_help()
            continue
        if cmd == "sujet":
            _show_readme(sequence[position][1], exercises_exam_root)
            continue

        name = sequence[position][1]
        if cmd == "skip":
            status[name] = "skip"
            console.print(f"[yellow]⏭️  {name} sauté.[/]")
        elif cmd == "test":
            results = run_exercise(name, student_dir, exercises_exam_root)
            if not print_results(name, results):
                console.print(Panel("[bold red] ❌😥 Certains tests ont échoué.[/] "
                                    "(skip pour passer)",
                                    border_style="red", expand=False, padding=(0, 2)))
                continue
            status[name] = "ok"
            console.print(Panel("[bold green] 🎉 Exercice réussi ![/]",
                                 border_style="green", expand=False, padding=(0, 2)))
        else:
            console.print(f"[red]Commande inconnue :[/] '{cmd}' — tape 'help'")
            continue

        position += 1
        if position == len(sequence):
            console.print(Panel(f"[bold green]Mode hard '{exam['title']}' terminé ![/]",
                                 border_style="green", expand=False, padding=(0, 2)))
            _print_hard_recap(exam, sequence, status)
            return
        if sequence[position][0] != sequence[position - 1][0]:
            console.print(f"[bold green]⬆ niveau {sequence[position][0]}[/]")
        student_dir = show_current()


def run_interactive_exam(exams_root: Path, exercises_exam_root: Path,
                          rendu_root: Path, track: str) -> None:
    """Le parcours (piscine / common_core) est choisi dans le menu de Melo.
    « retour » revient au menu précédent, « quit » quitte Melo."""
    exams = _load_exams(exams_root)
    if not any(data["track"] == track for data in exams.values()):
        console.print(f"[red]Aucun exam {_track_label(track)} dans {exams_root} (*.yaml attendus).[/]")
        return

    level = None
    while level is None:
        exam = _choose_exam(exams, track)
        if exam is None:
            return
        while True:
            action = _choose_action(exam)
            if action is None:
                break
            if action == BROWSE:
                if browse_exercises(exam, exercises_exam_root) == QUIT_BROWSER:
                    console.print("[yellow]À bientôt ![/]")
                    sys.exit(0)
                continue
            level = _choose_starting_level(exam)
            if level is not None:
                break

    if action == HARD:
        _run_hard_exam(exam, level, exercises_exam_root, rendu_root)
        return

    pool = exam["levels"][level]
    index = random.randrange(len(pool))
    exo_name = pool[index]
    student_dir = _ensure_student_files(exo_name, exercises_exam_root, rendu_root)

    show_help()
    _print_current(level, exo_name, student_dir, exercises_exam_root)

    while True:
        try:
            cmd = console.input("\n[cyan]>[/] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[yellow]À bientôt ![/]")
            sys.exit(0)

        if cmd in QUIT:
            console.print("[yellow]À bientôt ![/]")
            sys.exit(0)

        if cmd in BACK:
            return

        if cmd == "help":
            show_help()
            continue

        if cmd == "next":
            index = (index + 1) % len(pool)
            exo_name = pool[index]
            student_dir = _ensure_student_files(exo_name, exercises_exam_root, rendu_root)
            _print_current(level, exo_name, student_dir, exercises_exam_root)
            continue

        if cmd == "re":
            index = (index - 1) % len(pool)
            exo_name = pool[index]
            student_dir = _ensure_student_files(exo_name, exercises_exam_root, rendu_root)
            _print_current(level, exo_name, student_dir, exercises_exam_root)
            continue
        if cmd == "sujet":
            _show_readme(exo_name, exercises_exam_root)
            continue
        
        if cmd == "test":
            results = run_exercise(exo_name, student_dir, exercises_exam_root)
            passed = print_results(exo_name, results)

            if not passed:
                console.print(Panel("[bold red] ❌😥 Certains tests ont échoué.[/]",
                                     border_style="red", expand=False, padding=(0, 2)))
                continue

            console.print(Panel("[bold green] 🎉🎉🎉 Exercice réussi 🎉🎉🎉 ![/]",
                                 border_style="green", expand=False, padding=(0, 2)))
            next_level = level + 1

            if next_level not in exam["levels"]:
                console.print(Panel(
                    f"[bold green]Exam '{exam['title']}' terminé, bravo ![/]",
                    border_style="green", expand=False, padding=(0, 2),
                ))
                return

            level = next_level
            pool = exam["levels"][level]
            index = random.randrange(len(pool))
            exo_name = pool[index]
            student_dir = _ensure_student_files(exo_name, exercises_exam_root, rendu_root)
            console.print(f"[bold green]⬆ niveau supérieur débloqué : {level}[/]")
            _print_current(level, exo_name, student_dir, exercises_exam_root)
            continue

        console.print(f"[red]Commande inconnue :[/] '{cmd}' — tape 'help'")