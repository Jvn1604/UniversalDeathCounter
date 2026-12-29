"""The tests must never open the player's own saves."""

from __future__ import annotations

from src.database.database import Database
from src.ui.main_window import ProfileManager
from src.utils import backgrounds, constants, logger, profiles


def test_no_part_of_the_app_points_at_the_real_saves() -> None:
    real = constants.PROJECT_ROOT / "saves"
    paths = [constants.SAVES_DIR, constants.LOG_FILE, constants.BACKGROUNDS_DIR,
             profiles.DATABASE_PATH, ProfileManager().db_path("Default"),
             *backgrounds.import_background.__defaults__,
             *(d for d in Database.__init__.__defaults__ or () if d is not None)]
    assert not [path for path in paths if path.is_relative_to(real)]
    assert not getattr(logger, "LOG_FILE", constants.LOG_FILE).is_relative_to(real)
