"""decide_launch: what a game starting or stopping means, without any window."""

from __future__ import annotations

from src.core.game_launch import decide_launch

GAMES = {"er.exe": 1, "ds3.exe": 2, "sekiro.exe": 3}
ELSEWHERE = {"hk.exe": "Hollow Knight", "lop.exe": "Lies of P"}


def _decide(running, current=None, was=()):
    return decide_launch(running, GAMES, ELSEWHERE, current, frozenset(was))


def test_another_profiles_game_switches_profile_first() -> None:
    launch = _decide(["hk.exe", "ds3.exe"], current=1)
    assert launch.switch_to == "Hollow Knight"
    assert launch.select is None and not launch.end_session


def test_nothing_moves_while_the_current_game_runs() -> None:
    launch = _decide(["er.exe", "hk.exe", "ds3.exe"], current=1, was={1})
    assert launch.switch_to is None
    assert launch.select is None  # ds3 started, but Elden Ring is being played
    assert launch.started == {2}


def test_the_current_game_stopping_ends_its_session() -> None:
    launch = _decide([], current=1, was={1})
    assert launch.end_session and launch.running == frozenset()
    assert not _decide(["ds3.exe"], current=1, was={2}).end_session


def test_the_lowest_started_game_is_selected() -> None:
    launch = _decide(["sekiro.exe", "ds3.exe"], current=1)
    assert launch.select == 2
    assert launch.started == {2, 3}  # a session starts once ds3 is the current game


def test_a_game_already_running_is_not_a_launch() -> None:
    launch = _decide(["ds3.exe"], current=1, was={2})
    assert launch.select is None and launch.started == frozenset()


def test_two_other_profiles_pick_the_first_name() -> None:
    for order in (["lop.exe", "hk.exe"], ["hk.exe", "lop.exe"]):
        assert _decide(order).switch_to == "Hollow Knight"
