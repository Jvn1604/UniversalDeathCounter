"""Every game in a profile of its own, moved without losing anything."""

from __future__ import annotations

import pytest

from src.core.game_profiles import shared_settings, split_all
from src.database.database import Database
from src.utils import save_files
from src.utils.profiles import DEFAULT_PROFILE_NAME, ProfileManager


def _default_with_two_games(tmp_path) -> ProfileManager:
    profiles = ProfileManager(tmp_path)
    db = Database(profiles.db_path(DEFAULT_PROFILE_NAME))
    db.set_setting("hotkey_increment", "f7")  # the player's own key
    for name, deaths in (("Elden Ring", 3), ("Hollow Knight", 2)):
        game = db.create_game(name)
        boss = db.create_boss(game, "First Boss")
        session = db.start_session(game)
        for _ in range(deaths):
            db.add_death_event(game, boss, session, 1)
        db.add_death_template(game, "[0.3, 0.4, 0.4, 0.15]", b"\x01\x00\x01\x00\x80")
        db.set_setting(f"save_deaths_{game}", f'{{"path": "{name}.sl2"}}')
    db.close()
    return profiles


def test_each_game_gets_its_own_profile_with_everything(tmp_path) -> None:
    profiles = _default_with_two_games(tmp_path)
    moved = split_all(profiles)
    assert sorted(moved.values()) == ["Elden Ring", "Hollow Knight"]
    assert profiles.list_profiles() == [DEFAULT_PROFILE_NAME, "Elden Ring", "Hollow Knight"]

    default = Database(profiles.db_path(DEFAULT_PROFILE_NAME))
    assert default.get_games() == []
    backups = list(save_files.saves_folder(default.path).glob("Before one profile per game*"))
    assert len(backups) == 1  # the data as it was, to load back
    default.close()

    for name, deaths in (("Elden Ring", 3), ("Hollow Knight", 2)):
        db = Database(profiles.db_path(name))
        (game,) = db.get_games()
        assert game["name"] == name
        assert db.get_total_deaths(game["id"]) == deaths
        assert [b["name"] for b in db.get_bosses(game["id"])] == ["First Boss"]
        assert len(db.get_death_templates(game["id"])) == 1
        assert db.get_setting(f"save_deaths_{game['id']}", "") == f'{{"path": "{name}.sl2"}}'
        assert db.get_setting("hotkey_increment", "") == "f7"  # the settings came along
        assert db.get_setting("last_game_id", "") == str(game["id"])
        db.close()


def test_running_it_again_changes_nothing(tmp_path) -> None:
    profiles = _default_with_two_games(tmp_path)
    split_all(profiles)
    assert split_all(profiles) == {}
    assert len(profiles.list_profiles()) == 3


def test_a_profile_of_the_same_name_with_another_game_isnt_used(tmp_path) -> None:
    profiles = _default_with_two_games(tmp_path)
    profiles.create_profile("Elden Ring")
    taken = Database(profiles.db_path("Elden Ring"))
    taken.create_game("Something Else")
    taken.close()
    moved = split_all(profiles)
    assert "Elden Ring (2)" in moved.values()


def test_shared_settings_leave_out_each_games_own(tmp_path) -> None:
    db = Database(tmp_path / "d.db")
    db.set_setting("theme", "light")
    db.set_setting("save_deaths_4", "{}")
    db.set_setting("last_game_id", "4")
    assert "theme" in shared_settings(db)
    assert "save_deaths_4" not in shared_settings(db)
    assert "last_game_id" not in shared_settings(db)
    db.close()


def test_the_boss_picked_last_comes_along(tmp_path) -> None:
    profiles = ProfileManager(tmp_path)
    db = Database(profiles.db_path(DEFAULT_PROFILE_NAME))
    db.create_game("Hollow Knight")  # so the moved game's ids change
    game = db.create_game("Elden Ring")
    db.create_boss(game, "Margit")
    godrick = db.create_boss(game, "Godrick")
    db.set_setting("last_game_id", str(game))
    db.set_setting("last_boss_id", str(godrick))
    db.close()
    split_all(profiles)
    elden = Database(profiles.db_path("Elden Ring"))
    boss_id = int(elden.get_setting("last_boss_id", "") or 0)
    assert {b["id"]: b["name"] for b in elden.get_bosses(int(elden.get_games()[0]["id"]))}[
        boss_id] == "Godrick"
    elden.close()
    hollow = Database(profiles.db_path("Hollow Knight"))
    assert hollow.get_setting("last_boss_id", "") == ""  # not another game's boss
    hollow.close()


def test_old_profile_saves_join_the_shared_folder(tmp_path) -> None:
    from src.core.game_profiles import gather_saves

    old = tmp_path / "profiles" / "Saved Progress"
    old.mkdir(parents=True)
    (old / "DUDC save 1.json").write_text("{}", encoding="utf-8")
    (old / "same.json").write_text('{"old": 1}', encoding="utf-8")
    shared = tmp_path / "Saved Progress"
    shared.mkdir()
    (shared / "same.json").write_text('{"new": 1}', encoding="utf-8")
    assert gather_saves(tmp_path) == 2
    assert sorted(p.name for p in shared.iterdir()) == [
        "DUDC save 1.json", "same (2).json", "same.json"]
    assert (shared / "same.json").read_text(encoding="utf-8") == '{"new": 1}'  # kept
    assert not old.exists()
    assert gather_saves(tmp_path) == 0


# ---------------------------------------------------------------- GameProfiles
def _game_profiles(tmp_path):
    from src.core.game_profiles import GameProfiles

    return GameProfiles(ProfileManager(tmp_path))


def test_start_opens_the_profile_of_the_game_played_last(tmp_path) -> None:
    profiles = _default_with_two_games(tmp_path)
    db = Database(profiles.db_path(DEFAULT_PROFILE_NAME))
    hollow = next(g["id"] for g in db.get_games() if g["name"] == "Hollow Knight")
    db.set_setting("last_game_id", hollow)
    db.close()
    game_profiles = _game_profiles(tmp_path)
    assert game_profiles.start() == 2
    assert game_profiles.active == "Hollow Knight"
    assert game_profiles.start() == 0  # nothing left to move


def test_a_running_exe_names_the_profile_it_belongs_to(tmp_path) -> None:
    game_profiles = _game_profiles(tmp_path)
    game_profiles.create("Hades")
    db = Database(game_profiles.manager.db_path("Hades"))
    db.set_game_detection(db.create_game("Hades"), r"C:\Games\Hades\Hades.exe", "template")
    db.close()
    assert game_profiles.exes_elsewhere() == {r"C:\Games\Hades\Hades.exe": "Hades"}
    game_profiles.set_active("Hades")
    assert game_profiles.exes_elsewhere() == {}  # its own profile isn't "elsewhere"


def test_deleting_a_profile_forgets_its_exes(tmp_path) -> None:
    game_profiles = _game_profiles(tmp_path)
    game_profiles.create("Hades")
    db = Database(game_profiles.manager.db_path("Hades"))
    db.set_game_detection(db.create_game("Hades"), r"C:\Games\Hades\Hades.exe", "template")
    db.close()
    assert game_profiles.exes_elsewhere()  # read and kept
    game_profiles.delete("Hades")
    # Was kept: a running Hades.exe then tried to switch to a deleted profile.
    assert game_profiles.exes_elsewhere() == {}


def test_a_new_game_gets_its_own_profile(tmp_path) -> None:
    game_profiles = _game_profiles(tmp_path)
    db = Database(game_profiles.manager.db_path(DEFAULT_PROFILE_NAME))
    game = db.create_game("Sekiro")
    moved = game_profiles.give_own_profile(db)
    db.close()
    assert moved == {game: "Sekiro"} and "Sekiro" in game_profiles.names()


def test_opening_a_profile_builds_its_counter_on_its_own_database(tmp_path) -> None:
    game_profiles = _game_profiles(tmp_path)
    opened = game_profiles.open(run_deaths=lambda _game: 4)
    try:
        game = opened.database.create_game("Lies of P")
        opened.counter.set_current_game(game, "Lies of P")
        snapshot = opened.counter.increment()
        assert snapshot.total_deaths == 1 and snapshot.run_deaths == 4
        assert opened.sessions.current_session_id is not None
        assert opened.database.path == game_profiles.manager.active_db_path()
    finally:
        opened.database.close()


def test_the_session_is_found_again_after_its_game_moves(tmp_path) -> None:
    from src.core.game_profiles import GameProfiles

    game_profiles = _game_profiles(tmp_path)
    db = Database(game_profiles.manager.db_path(DEFAULT_PROFILE_NAME))
    game = db.create_game("Sekiro")
    session = db.start_session(game)
    db.add_death_event(game, None, session, 1)
    started = GameProfiles.session_start(db, game, session)
    game_profiles.give_own_profile(db)
    db.close()
    moved = Database(game_profiles.manager.db_path("Sekiro"))
    new_game = moved.get_games()[0]["id"]
    found = GameProfiles.session_started_at(moved, new_game, started)
    assert found is not None and moved.get_session_death_count(found) == 1
    moved.close()


def test_each_profile_has_its_own_artwork_folder(tmp_path) -> None:
    game_profiles = _game_profiles(tmp_path)
    game_profiles.create("Hades")
    default = game_profiles.artwork_folder()
    game_profiles.set_active("Hades")
    assert game_profiles.artwork_folder() != default
    assert game_profiles.artwork_folder().name == "hades"


def _open_with(tmp_path, profile: str, game: str):
    game_profiles = _game_profiles(tmp_path)
    game_profiles.create(profile)
    game_profiles.set_active(profile)
    db = Database(game_profiles.manager.active_db_path())
    return game_profiles, db, db.create_game(game)


def test_a_profile_follows_its_games_new_name(tmp_path) -> None:
    game_profiles, db, game = _open_with(tmp_path, "Hades", "Hades")
    db.rename_game(game, "Hades II")
    assert game_profiles.follow_game(db, {"Hades"}, game)
    db.close()
    again = _game_profiles(tmp_path)  # as read back from disk
    assert again.names() == [DEFAULT_PROFILE_NAME, "Hades II"] and again.active == "Hades II"
    db = Database(again.manager.active_db_path())
    assert [g["name"] for g in db.get_games()] == ["Hades II"]  # the same file
    db.close()


def test_a_profile_never_takes_a_name_in_use(tmp_path) -> None:
    game_profiles, db, game = _open_with(tmp_path, "Hades", "Hades")
    game_profiles.create("Celeste")
    db.rename_game(game, "Celeste")
    assert game_profiles.follow_game(db, {"Hades"}, game)
    assert game_profiles.active == "Celeste (2)" and "Celeste" in game_profiles.names()
    assert not game_profiles.follow_game(db, {"Celeste"}, game)  # and it stays that
    db.close()


def test_a_profile_the_player_named_keeps_its_name(tmp_path) -> None:
    game_profiles, db, game = _open_with(tmp_path, "Co-op Nights", "Hades")
    db.rename_game(game, "Hades II")
    assert not game_profiles.follow_game(db, {"Hades"}, game)
    assert game_profiles.active == "Co-op Nights"
    db.close()


@pytest.mark.parametrize("content", [
    b"\0" * 126, b"\xff\xfe{[", b'{"active": 5, "profiles": "x"}', b'{"active": "x"}'])
def test_a_damaged_profile_list_is_made_again_from_the_databases(tmp_path, content) -> None:
    manager = ProfileManager(tmp_path)
    for name in ("Lies of P", "Wuchang"):
        manager.create_profile(name)
        database = Database(manager.db_path(name))
        database.create_game(name)
        database.close()
    (tmp_path / "profiles.json").write_bytes(content)
    ProfileManager(tmp_path)
    manager = ProfileManager(tmp_path)  # and at the next start
    assert manager.list_profiles() == ["Default", "Lies of P", "Wuchang"]
    assert manager.db_path("Wuchang").name == "wuchang.db"
    assert (tmp_path / "profiles.json.damaged").read_bytes() == content
