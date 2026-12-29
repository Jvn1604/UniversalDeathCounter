# Glossary

The words this project uses for its own ideas. Code, issues and reviews use
them with these meanings.

**Detection setup**
How one game's deaths are noticed: its detection method, what to watch, its
options and its saved screens. Owned by `DetectionSetup` (`src/detection/setup.py`);
nothing else reads or writes the stored rows.
Every change is announced ("game X's setup changed"); when X is the current
game, the window re-points the watchers, so no caller has to remember to.

**Detection method** (*mode* in the database)
The way auto-detect decides a death happened: a learned death screen
(`template`), the Souls preset (`souls`), the health bar emptying (`health`),
a line in the game's log file (`log`), or `off`.

**Death method**
The player's answer to "How do you know you died?" in the add-game guide and
Detection → No Death Screen?: death screen, health bar, log file, save file,
or a key. Maps onto a detection method (the save file and key choices turn
screen detection off or leave it as it is).

**Readiness**
Whether a game's detection setup can count deaths by itself, or the first thing it
still needs: a detection method, what to watch, a death screen, the health bar, or the
log file and its text (`DetectionSetup.readiness`). Being paused, a PC that can't
capture the screen or a closed game don't change it. The watch config, Check Detection,
the Detection page's next step and Quick Start all go by it.

**What to watch** (*source*)
Where the screen is read from: the game's own window (found from its .exe),
a whole display (games with no .exe), another program's window (console
games through Remote Play or a capture viewer), or an OBS source.

**Saved screen** (*template* in the code)
A small picture the app compares live frames against. Kinds: **death
screen** (counts a death), **boss victory screen** (marks the boss
defeated).

**Teach**
Save a screen of one kind from a frame (`DetectionSetup.teach`), or mark the
health bar (`mark_health_bar`). Teaching a death screen also turns detection on
if it was off, at once, wherever it is taught.

**Detection status**
What auto-detect is doing now (`Status`, `src/detection/status.py`): its kind (off,
waiting, watching, interrupted or failed) and the line shown to the player. *Interrupted*
passes by itself (a minimized game); *failed* means deaths aren't counted until something
is done. The status dot, the bell and Check Detection go by the kind; nothing reads the
line, which holds game names and is translated when shown.

**Moment**
The picture behind one of auto-detect's last decisions (`src/detection/moments.py`): a
counted death, a near miss, or a death added by hand while the screen was watched. The
last ten stay in memory for the current setup; Check Detection shows them.

**Detection report**
One moment the player says was judged wrong, saved as a .zip in `saves/Reports`: its
picture, the detection setup and the details. The app never sends it.

**Watch config**
What the watchers are handed for the current game (`WatchConfig` for the
screen watcher, `LogWatchConfig` for the log watcher), built by
`DetectionSetup.watch()` from the detection setup and the app's state
(paused, capture available, selected boss).

**Screen watch**
What one watch config's screen watching decides, look by look (`ScreenWatch`,
`src/detection/screen_watch.py`). The screen watcher's thread tells it what it
saw and when: a frame (whole, or only the captured areas) or why there was
none (no window yet, not responding, minimized, an OBS error). It answers with
what happened: a death, a boss victory, the score, a near miss, what the game
is doing, the status line, a request to try another capture when the picture
stays black, and how long to wait before looking again. A new one per watch
config. Finding windows, capturing and storing recent frames stay with the thread.

**Session**
One sitting with a game. Coming back within 16 hours (a restart, a crash, a
night's sleep) carries the same session on; after a longer break a new one
starts. **Reset Session** always starts a new one, and its Undo carries the
old one on. Owned by `SessionManager`.

**Snapshot**
Every count for the current game at one moment: session, boss, all-time
and the save-file count (`CounterSnapshot`, built by
`CounterManager.get_snapshot()`). The window, overlay, mini mode, phone
remote, deaths.txt and the OBS page all show from the same snapshot.

**Waiting death** (*waiting* in the code)
A +1 or -1 that is counted and shown, but not in the data file yet because another
program holds it. `CounterManager` keeps them in order, with the time each happened,
and saves them as soon as the file is free. Only a crash or closing the app loses them.

**Counter source** (*Big number shows*)
Which count the big number shows: session, boss, total (all-time) or
save. `CounterSnapshot.count_for(source)` and `caption_for(source)` turn it
into the number and its caption.

**Save-file count** (Experimental)
The death total a game keeps in its own save file, read by the app: every
death of that character, from before the app was used too. Stored per game by
`SaveCount` (`src/detection/save_watcher.py`): the save's path, the count last
read, where in the file the count sits, and the cycle choice. `SaveWatcher`
notices when the game writes the save, reads it, and stores only the count and
its position. For Black Myth: Wukong the spot is known (`wukong_save.py`), so a
rise counts as deaths and the screen isn't watched for them. For a learned save the
player can choose the same (*Count deaths from this save*), if only one number in it
went up with each death.

**Cycle (NG+)**
A new playthrough of the same character. With *count this cycle only*, the
save-file count shows the deaths since the cycle started (the count then is
the *cycle base*).

**Profile**
One database file with its games, deaths and settings. Every game has its own
profile, named after it (the name follows a renamed game or a loaded save); the
player's settings (keys, look) are carried between them. `GameProfiles` (`src/core/game_profiles.py`) owns which profile
opens at start, giving a new game its own profile, creating and deleting
profiles, opening one's database and services, its artwork folder, and which
other profile owns a running game's .exe. `ProfileManager` is only the list of
names and files.

**Setting**
One choice the player keeps (a key, a colour, a feature switch, where a window
was), with a kind (on/off, number with a range, text, colour, choice) and a
default. Every setting is listed once in the table in `src/core/settings.py`;
`Settings` is the only code that reads or writes the stored text. A setting
that was never saved, or holds something unreadable, is its default; only
what the player saved is stored, so Undo, Reset and copying settings to
another profile work on what's stored.

**Action**
What a key, a controller combo or a phone button does: +1 death, Undo, Next
Boss... `CONTROL_ACTIONS` (`src/utils/constants.py`) lists them with their default
keys; the window runs the same handler whichever one asked.

**Overlay look**
What the overlay shows and how, as plain values: the count and its caption,
game, boss, stats, which parts are shown, colours, font, card, padding, and
the skull or drawn design. `OverlayLook` (`src/overlay/look.py`) is built from
the Settings and a Snapshot. The overlay window shows it, and the stream page
(OBS Browser Source, `StreamOverlay.show`) is sent the same look, so the two
can't drift apart. Two differences are on purpose: Green Screen is see-through on
the page, and the red flash of a counted death is only on the player's screen.

**Overlay design**
A whole drawn look for the count (Kanji Seal, Neon Sign, Tombstone, Death Banner,
HUD Panel), in place of the classic card. Each is one module in
`src/overlay/designs/`, ending with its `Design`: name, canvas and drawing.

**Downloadable extra**
A theme that doesn't ship with the app: the player downloads
it into `saves/` and can remove it again. `src/utils/extras.py` is the only code
that fetches them: from this project's repository, this version's copy first, and
nothing is saved unless every file passes its kind's check. After an app update the
downloaded ones are refreshed quietly.

**Card look**
The part of the overlay look that the overlay and mini window share: the
background (card, green, picture or none), border, colours, font, text edge and
opacity. `CardLook` (`src/overlay/card_look.py`) is the only code that reads those
Settings; a picture that can't be read shows the card instead.

**Overlay state**
Whether the overlay is on, behind the other windows, or off. On: shown in
front, with the player's Always on Top and Click-Through. Behind: still shown,
so OBS keeps capturing it, but under every window, never on top, letting
clicks through, whatever the player chose. Off: hidden. It's saved per
profile. `OverlayState` (`src/overlay/state.py`) owns it and what each state
forces on the window.

**Saved progress**
A profile's save files: the auto-save, the ones the player makes (Save Progress)
and the copies kept before anything is replaced or deleted. `SavedProgress`
(`src/core/saved_progress.py`) owns the rules that keep the data safe: a load
works completely or changes nothing, and nothing is replaced or cleared unless
its copy was written. Loading a save also carries on its session.

**Game launch**
A game's .exe starting or stopping, seen every few seconds. While the current
game runs nothing moves it. Otherwise another profile's game takes the app to
that profile, a game of this profile that just started gets selected and its
session starts or continues, and the current game stopping ends its session.
`decide_launch` (`src/core/game_launch.py`) decides; the window applies it.
