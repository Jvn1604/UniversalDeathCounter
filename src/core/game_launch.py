"""
What a game starting or stopping means: switch profile, end a session, select a game.

The window polls which game .exes are running and asks :func:`decide_launch`;
it then applies the :class:`Launch` (profile switch, combo box, session, tray).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Launch:
    """What to do about the games running now."""

    switch_to: str | None = None  # another profile's game started: go to that profile
    running: frozenset[int] = frozenset()  # this profile's games running now (remember them)
    end_session: bool = False  # the current game stopped
    select: int | None = None  # a game started while the current one isn't running
    started: frozenset[int] = frozenset()  # games that just started (a session for the selected)


def decide_launch(
    running_paths: Iterable[str],
    games: Mapping[str, int],
    elsewhere: Mapping[str, str],
    current: int | None,
    was_running: frozenset[int],
) -> Launch:
    """
    ``running_paths``: game .exes running now. ``games``: this profile's
    ``{exe: game id}``; ``elsewhere``: other profiles' ``{exe: profile}``.

    While the current game runs nothing moves it. Otherwise another profile's
    game takes the app to that profile first (the first name, A to Z, if
    several); then a game of this profile that just started gets selected
    (the lowest id). The current game stopping ends its session.
    """
    paths = set(running_paths)
    running = frozenset(games[path] for path in paths if path in games)
    if current not in running:
        profiles = sorted(elsewhere[path] for path in paths if path in elsewhere)
        if profiles:
            return Launch(switch_to=profiles[0], running=was_running)
    started = running - was_running
    return Launch(
        running=running,
        end_session=current in was_running - running,
        select=min(started) if started and current not in running else None,
        started=started,
    )
