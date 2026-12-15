"""Annuaire des exercices d'un exam : liste par niveau, sujet sur Entrée.

Plein écran (prompt_toolkit) : flèches / molette pour naviguer, Entrée ou clic
pour ouvrir le sujet, Échap (ou r) pour revenir en arrière, q pour quitter Melo.
"""

import io
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from core.runner import find_exercise

QUIT = "quit"

STYLE = {
    "bar": "reverse",
    "level": "bold ansigreen",
    "selected": "reverse bold ansicyan",
    "hint": "ansibrightblack",
}


def _read_subject(name: str, exercises_exam_root: Path) -> str:
    try:
        text = (find_exercise(exercises_exam_root, name) / "README.md").read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        text = ""
    return text.strip() or "Pas de sujet pour cet exercice."


def _render_subject(name: str, exercises_exam_root: Path, width: int) -> List[str]:
    """Le README tel qu'il est écrit (titres en gras), coupé à la largeur du terminal."""
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=True, color_system="256", width=max(20, width))
    for line in _read_subject(name, exercises_exam_root).split("\n"):
        console.print(Text(line, style="bold cyan" if line.startswith("#") else ""))
    return buffer.getvalue().rstrip("\n").split("\n")


class _Browser:
    def __init__(self, exam: dict, exercises_exam_root: Path):
        self.exam = exam
        self.root = exercises_exam_root
        # (niveau, None) = titre de niveau ; (niveau, nom) = exercice
        self.rows: List[Tuple[int, Optional[str]]] = []
        for level in sorted(exam["levels"]):
            self.rows.append((level, None))
            self.rows.extend((level, name) for name in exam["levels"][level])
        self.selectable = [i for i, (_, name) in enumerate(self.rows) if name]
        self.pos = 0  # index dans self.selectable
        self.top = 0  # première ligne visible de la liste

        self.subject: Optional[Tuple[int, str]] = None  # sujet ouvert
        self.subject_lines: List[str] = []
        self.subject_top = 0
        self.subject_width: Optional[int] = None

    # ------------------------------------------------------------------ état

    def _size(self) -> Tuple[int, int]:
        from prompt_toolkit.application import get_app
        size = get_app().output.get_size()
        return size.columns, max(1, size.rows - 2)  # barre du haut + barre du bas

    def move(self, delta: int) -> None:
        if self.subject:
            self.subject_top += delta
        else:
            self.pos = min(max(0, self.pos + delta), len(self.selectable) - 1)

    def page(self, direction: int) -> None:
        self.move(direction * max(1, self._size()[1] - 1))

    def open(self) -> None:
        if self.subject is None and self.selectable:
            level, name = self.rows[self.selectable[self.pos]]
            self.subject = (level, name)
            self.subject_top = 0
            self.subject_width = None

    def back(self, app) -> None:
        if self.subject:
            self.subject = None
        else:
            app.exit()

    # ------------------------------------------------------------------ rendu

    def title(self):
        if self.subject:
            level, name = self.subject
            return [("class:bar", f" 📖 {name} — niveau {level} ")]
        count = len(self.selectable)
        return [("class:bar", f" {self.exam['icon']} {self.exam['title']} — {count} exercices ")]

    def footer(self):
        if self.subject:
            total = len(self.subject_lines)
            _, height = self._size()
            end = min(total, self.subject_top + height)
            where = f"lignes {self.subject_top + 1}-{end}/{total}" if total > height else ""
            text = " ↑↓ molette PgUp PgDn : défiler   Échap : retour à la liste   q : quitter"
            return [("class:hint", text), ("class:hint", f"   {where}")]
        return [("class:hint", " ↑↓ molette : naviguer   Entrée clic : sujet   Échap : retour   q : quitter")]

    def body(self):
        return self._subject_fragments() if self.subject else self._list_fragments()

    def _list_fragments(self):
        _, height = self._size()
        selected = self.selectable[self.pos]
        # garde l'exercice sélectionné visible, avec son titre de niveau si possible
        if selected - 1 < self.top:
            self.top = max(0, selected - 1)
        if selected >= self.top + height:
            self.top = selected - height + 1

        fragments = []
        for i in range(self.top, min(len(self.rows), self.top + height)):
            level, name = self.rows[i]
            if name is None:
                fragments.append(("class:level", f" Niveau {level}"))
            elif i == selected:
                fragments.append(("class:selected", f"  ▸ {name} "))
            else:
                fragments.append(("", f"    {name}"))
            fragments.append(("", "\n"))
        return fragments

    def _subject_fragments(self):
        from prompt_toolkit.formatted_text import ANSI, to_formatted_text
        width, height = self._size()
        if self.subject_width != width:  # (re)rendu au premier affichage ou si le terminal change
            self.subject_lines = _render_subject(self.subject[1], self.root, width - 2)
            self.subject_width = width
        self.subject_top = min(max(0, self.subject_top), max(0, len(self.subject_lines) - height))
        visible = self.subject_lines[self.subject_top:self.subject_top + height]
        return to_formatted_text(ANSI("\n".join(visible)))

    # ------------------------------------------------------------------ souris

    def on_mouse(self, event):
        from prompt_toolkit.mouse_events import MouseEventType
        if event.event_type == MouseEventType.SCROLL_UP:
            self.move(-3 if self.subject else -1)
        elif event.event_type == MouseEventType.SCROLL_DOWN:
            self.move(3 if self.subject else 1)
        elif event.event_type == MouseEventType.MOUSE_UP and not self.subject:
            row = self.top + event.position.y
            if row in self.selectable:
                self.pos = self.selectable.index(row)
                self.open()
        return None


def _print_plain(exam: dict) -> None:
    """Sans terminal interactif : simple liste par niveau."""
    lines = []
    for level in sorted(exam["levels"]):
        lines.append(f"[green]Niveau {level}[/]")
        lines.extend(f"    {name}" for name in exam["levels"][level])
    Console().print(Panel("\n".join(lines), title=f"{exam['icon']} {exam['title']} — exercices",
                          border_style="blue", expand=False, padding=(0, 2)))


def browse_exercises(exam: dict, exercises_exam_root: Path) -> Optional[str]:
    """Ouvre l'annuaire. Renvoie QUIT si l'utilisateur veut quitter Melo."""
    if not any(exam["levels"].values()):
        Console().print("[red]Aucun exercice dans cet exam.[/]")
        return None
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        _print_plain(exam)
        return None
    try:
        from prompt_toolkit.application import Application
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.layout import HSplit, Layout, Window
        from prompt_toolkit.layout.controls import FormattedTextControl
        from prompt_toolkit.styles import Style
    except ImportError:
        Console().print("[red]prompt_toolkit manquant :[/] pip install -r requirements.txt")
        _print_plain(exam)
        return None

    browser = _Browser(exam, exercises_exam_root)

    class _Body(FormattedTextControl):
        def mouse_handler(self, mouse_event):
            return browser.on_mouse(mouse_event)

    kb = KeyBindings()
    kb.add("up")(lambda e: browser.move(-1))
    kb.add("down")(lambda e: browser.move(1))
    kb.add("pageup")(lambda e: browser.page(-1))
    kb.add("pagedown")(lambda e: browser.page(1))
    kb.add("home")(lambda e: browser.move(-10 ** 6))
    kb.add("end")(lambda e: browser.move(10 ** 6))
    kb.add("enter")(lambda e: browser.open())
    kb.add("escape", eager=True)(lambda e: browser.back(e.app))
    kb.add("r")(lambda e: browser.back(e.app))
    kb.add("left")(lambda e: browser.back(e.app))
    kb.add("q")(lambda e: e.app.exit(result=QUIT))
    kb.add("c-c")(lambda e: e.app.exit(result=QUIT))
    kb.add("c-d")(lambda e: e.app.exit(result=QUIT))

    layout = Layout(HSplit([
        Window(FormattedTextControl(browser.title), height=1, style="class:bar"),
        Window(_Body(browser.body, focusable=True, show_cursor=False), wrap_lines=False),
        Window(FormattedTextControl(browser.footer), height=1),
    ]))
    app = Application(layout=layout, key_bindings=kb, style=Style.from_dict(STYLE),
                      full_screen=True, mouse_support=True)
    app.ttimeoutlen = 0.05  # Échap réagit tout de suite
    return app.run()
