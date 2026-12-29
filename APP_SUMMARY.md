# DePhantom Universal Death Counter (DUDC): Full Summary

**Released version:** 3.0.6 (28 December 2026)
**Summary updated:** 29 December 2026
**Repository:** https://github.com/Jvn1604/UniversalDeathCounter
**License:** MIT © Jeeventhiran Sivanantham
**Credit:** DePhantom (https://www.youtube.com/@ImDePhantom)

---

## Where things stand

| | State |
|---|---|
| Released | 3.0.6 for Windows, macOS and Linux, on the [Releases page](https://github.com/Jvn1604/UniversalDeathCounter/releases) |
| Finished, only on this computer | Everything marked **(new)** below: 19 commits on the local branch `release/next-6`, not pushed |
| On hold | Animated overlay designs, kept on the local branch `keep/animated-full-history` |

### What's new since 3.0.6

| Change | What it means |
|---|---|
| **Black Myth: Wukong** | Counts deaths from the game's own save file, because the game has no death screen. Unlocking a new shrine doesn't add a death. |
| **Better health-bar counting** | One-hit kills count. Bars that change color, and menus that hide the bar, no longer add false deaths. |
| **Smarter death-screen matching** | Also compares the outline of the death text, and takes about half the time per look. |
| **Easier to start** | Pick your game from a list of open windows. The Detection page shows one next step. |
| **Clearer detection status** | The status dot, the bell, Quick Start and Check Detection now tell the truth in cases they got wrong (see 3.2). |
| **Safer data** | A death counts at once even while another program holds the data file, a failed save is really tried again, and damaged files no longer stop the app or fail without a message (see 3.9). |
| **Better overlays** | Pick a design from pictures. The designs are easier to read on bright scenes. |
| **Speedrun timer removed** | DUDC is only a death counter now. Deaths, bosses, sessions and settings stay. |

### Still to check before the next release
- The new overlays in real OBS and over a real game.
- The new health-bar counting in real games.
- WUCHANG in the live game.
- The new detection status with real games and real OBS. It was checked in the real app with a small test window, a test log file and a made-up Wukong save.
- A real controller, above all a PlayStation pad.
- The packaged app: the last test installers were built before several of these changes.

---

## 1. What it is

DUDC is a free, lightweight desktop death counter for Soulslike games and any other game. It counts deaths **by itself** by watching the game, and it is built for streaming. It also has:

- a skull that evolves as you die
- statistics
- OBS overlays
- support for console players

It runs on **Windows 10/11, macOS 11+ (Apple Silicon) and 64-bit Linux**, including Steam Deck desktop mode. No Python or other software is needed.

| Download | What it is |
|---|---|
| `UniversalDeathCounterSetup.exe` | Windows installer (recommended), about 30 MB |
| `UniversalDeathCounter-<version>-portable.zip` | Windows portable build; data is stored next to the exe |
| `UniversalDeathCounter-<version>-macOS.dmg` | macOS app |
| `UniversalDeathCounter-<version>-x86_64.AppImage` | Linux / Steam Deck |

---

## 2. How to start

1. Open DUDC and start your game.
2. Click **Add a Game…** and pick the game from your open windows **(new)**, or choose its `.exe`.
3. Die once. Souls games count right away. For other games, press **F8** on the death screen and draw a box around the death text.
4. Streaming? Open **OBS Setup** in the sidebar.

---

## 3. Main features

### 3.1 Counting
- **+1 Death, −1 Death and Undo** from buttons, global keys, a controller, the tray, the overlay's right-click menu, mini mode or a phone.
  - −1 is logged as a death taken off.
  - Undo takes back the last +1 or −1 as if it never happened.
- **Session, boss and all-time counts**, all separate:
  - **Reset Session** starts a new session and leaves the total alone.
  - **Reset Total** sets the total to zero and leaves the session alone.
  - Counts never go below zero.
- **Set Exact Count**, notes on single deaths, and a death log.
- **Sessions:** a new one starts after a break of 16 hours or more. A restart or crash continues the same one, and the **Sessions** button resumes any earlier one.
- **Bosses:**
  - Ready-made lists for Elden Ring, Dark Souls III, Sekiro, Bloodborne, Hollow Knight and Cuphead.
  - **Boss Defeated** marks a kill, and defeated bosses are skipped.
- **Every game has its own profile.** Launching a game switches to it. Keys and look are the same in all of them.

### 3.2 Automatic death detection
DUDC reads only the screen, or a file the game writes. It doesn't read the game's memory or inject anything, so it is safe with anti-cheat.

| Way | Best for | Setup |
|---|---|---|
| Death screen | Any game with a death screen | Press F8 on it and box the death text, or use **Capture Screen…** afterwards |
| Souls preset | Elden Ring, Dark Souls I–III, Sekiro | None |
| Health bar | Games without a death screen | Box the health bar once at full health |
| Save file | Black Myth: Wukong **(new)** | Pick your character's save on the Detection page |
| Game log file | Games that log deaths, such as Minecraft | Pick the log and the text to look for |

**How a death screen is recognized**
1. Compare the shape of the saved area, and check the text's color.
2. If the scene behind it is confusing, look only at the death mark's own pixels and color.
3. Also compare the outline of the text **(new)**.
4. Look a little around the spot, and slightly bigger or smaller.
5. Count it only when several looks in a row agree, and only once per death screen.

**How the health bar works (new)**
- It learns what your full bar and your empty bar look like.
- A death from any health counts, one-hit kills included.
- Pausing, menus, maps, loading screens and other windows don't count.

**More**
- **Watch a whole display** when there is no `.exe`: launchers, emulators, cloud gaming.
- **Setups Library:** ready-made setups for Phantom Blade Zero and WUCHANG: Fallen Feathers.
- **Check Detection** says in plain words why a death wasn't counted, and offers a fix.
- **Live match score** with a sensitivity slider per game.
- **Boss kills:** teach the victory banner once, and later kills are marked by themselves.
- **The game's own death count** from its save (experimental): Elden Ring, Sekiro, Dark Souls II/III and Wukong saves are found by themselves; for other games, pick the save.
- **Exclusive fullscreen on Windows** works: capture switches method by itself if the picture is black.
- **Status dot:** green = watching, yellow = waiting or paused, red = needs attention, grey = off or not set up yet.
  - The game's name no longer changes the color **(new)**.
  - A black picture is noticed in a normal window on Windows 11 too **(new)**.
  - "All set" isn't shown while detection is failing **(new)**.
- **Notification bell:** keeps every detection failure **(new)**: a black picture, an OBS error, a log file that can't be read, or detection stopping. A minimized game isn't noted.
- **Quick Start** ticks its detection step only when deaths can really count by themselves **(new)**.

**Test results for the new matching (on made-up test scenes, not live games)**

| Test | Before | Now |
|---|---|---|
| Half see-through text over a changing scene | 28 of 100 found | 97 of 100 |
| White text over a busy scene | 71 of 100 found | 97 of 100 |
| Health bar: wrong results (not confirmed*) | 106 of 312 | 25 of 312 |
| Time per look (WUCHANG) | 20 ms | 9 ms |

\* The project has no saved test that repeats the health-bar numbers.

### 3.3 Overlay and OBS
- **The overlay** shows, for example, `DEATH - 12` with your skull and a caption.
- **Six looks**, picked from pictures **(new)**: Classic card, Kanji Seal, Neon Sign, Tombstone, Death Banner and HUD Panel. The drawn ones take your own colors and font.
- **Backgrounds for the Classic card:** a card in any color, green screen, transparent, or your own image.
- **Settings:** font, sizes, colors, the death word, skull, spacing, border, roundness, opacity, text edge and which lines show.
- **Window options:** always on top, lock position, click-through, move to another display.
- **Hide From My Screen** puts it behind your game while OBS still sees it.
- **OBS Browser Source (best way):** OBS shows the counter straight from the app, truly transparent. Only this PC can open its link.
- **`deaths.txt`** for OBS Text sources, with your own template.
- **OBS Setup** guides you through every method.

### 3.4 The evolving skull
There are 16 skulls. A new one comes every 10 deaths up to 100, then at 150, 200, 300, 500 and 1000, ending with a golden **God of Death**.

### 3.5 PlayStation and Xbox players
- **Phone remote:** big +1, Undo and boss buttons on your phone, over the same Wi-Fi. Only links with the secret key work.
- **Read a window:** PS Remote Play, the Xbox app, a capture card app or an OBS projector.
- **Read OBS directly:** takes the capture card picture from OBS 28 or newer.

### 3.6 Keys and controllers
| Action | Default key |
|---|---|
| +1 / −1 / Undo | F9 / F10 / F11 |
| Toggle overlay | Ctrl+F12 |
| Teach death screen | F8 |
| Pause auto-detect | Ctrl+F8 |
| Previous / next boss | Ctrl+F9 / Ctrl+F10 |
| Boss defeated | Ctrl+F11 |

- All keys can be changed, and the editor warns about conflicts.
- Controllers work on Windows and Linux: Xbox, PlayStation, Steam Deck and most others. No buttons are set by default, and automatic counting doesn't need any.

### 3.7 Statistics
- **Home:** today, this session, all-time and bosses beaten, this week's deaths and boss progress.
- **Graphs:** per boss, over time and per session.
- Session history, time played, deaths per hour, CSV export, and JSON backup and restore.

### 3.8 Look and comfort
- **Themes:** Phantom Dark and Daylight are built in. Synthwave and Bonfire (about 28 KB each) download only when picked.
- **Language:** English or Tamil.
- **Your own look:** font, colors, background image and optional game artwork, all with live preview.
- **Guide (?):** a checklist to get started, 11 short lessons, and your keys.
- **Mini mode**, a **tray menu**, a **notification bell** and **What's New**.
- **Updates:** one click for the installed Windows app; other builds open the download page. You can also roll back to an older version.
- **Only what you use:** Stats, the Console page and mini mode can be switched off.

### 3.9 Saving and safety
- Every death is saved the moment it happens, unless another program holds the data file (next point). A full save file follows shortly after and on close.
- **Save Progress (Ctrl+S)** and **Load Save…** let you keep and bring back extra copies. A save loads completely or changes nothing.
- **If another program holds the data file (new):** a death still counts, in about 0.4 seconds, and is saved with its original time once the file is free. The bell adds a note after 30 seconds. Undo takes back a waiting death first. Closing the app tries for about 5 seconds, then says how many counts weren't saved.
- If saving a death fails for another reason, it's tried again, and the app tells you if it still fails. In 3.0.6 the second try never ran **(fixed, new)**.
- A damaged data file is kept under another name, and the app still opens. Some kinds of damage used to stop it **(fixed, new)**.
- A file that isn't a save, or is damaged, always gets a message when you load it **(new)**.

| Install | Where your data is |
|---|---|
| Windows installer | `%APPDATA%\UniversalDeathCounter\saves\` |
| Portable | the `saves` folder next to the exe |
| macOS | `~/Library/Application Support/UniversalDeathCounter/saves/` |
| Linux | `~/.local/share/UniversalDeathCounter/saves/` |

### 3.10 When something goes wrong
- **Report a bug:** builds a report with your user name removed. Paste it into the [bug sheet](https://docs.google.com/spreadsheets/d/1pvzlu8mhHzvvKCHb-E5NDlmtqT-gW0ZHRZUMq2xmtaw/edit?usp=sharing) or open it on GitHub.
- **Error Log:** errors in red, warnings in orange, with search.

---

## 4. Privacy and size
- Your data stays in a local file, and nothing is uploaded.
- **The internet is used only for:**
  - the optional update check, and an update you ask for
  - a theme you pick to download
  - the Setups Library's list
  - Steam artwork, if you turn it on
- **Lightweight:** about 30 MB to download and 95 MB installed, with no background services. The game is checked about 5 times a second, and only while it runs.

---

## 5. How it is built

**Technology:** Python 3.12, PySide6 (Qt 6), numpy, mss and psutil. Windows, macOS and Linux features are called directly. Packaged with PyInstaller, Inno Setup and an AppImage script.

```
src/
├── app.py         Starts the app
├── core/          Counting, sessions, settings, statistics
├── database/      SQLite (the only place with SQL)
├── detection/     Finding the window, capture, matching, logs, save files, OBS
├── hotkeys/       Global keys, controllers, conflict checks
├── i18n/          Tamil translation
├── models/        The game record
├── overlay/       The overlay window; designs/ has one file per design
├── themes/        Built-in themes and the theme list
├── ui/            Main window, settings, guide and dialogs
└── utils/         Profiles, saves, updates, phone remote, OBS page
packaging/         Installer, AppImage, icon and screenshot tools
presets/           The Setups Library
themes/            Downloadable themes
tests/             Automatic tests
```

**Data tables:** `games`, `bosses`, `sessions`, `death_events`, `settings`, `game_detection`, `death_templates`. Every +1 and −1 is stored as its own row, so undo, history and graphs stay exact.

**Rules the project follows**
- Keep it lightweight: weigh every feature against size, CPU and memory.
- One place for everything: no duplicate menus.
- Detection must be testable without a game.

---

## 6. Quality and releases
- **Tests:** 762 automatic tests (8 are skipped on Windows). GitHub runs them on Windows, macOS and Linux for every pull request.
- **Latest run (29 December 2026, on this Windows PC):** 754 passed, 8 skipped, none failed. An earlier run had one crash, in a test's helper program as it closed. The helper now closes the way the app does, and 400 runs of it had no crash. The old way didn't crash in 400 runs either, so the crash is rare and the fix isn't fully proven.

**Speed and memory (29 December 2026, run from source on this Windows PC, before the change for a held data file)**

| Measured | Result |
|---|---|
| Start until the window shows | 1.9 s |
| CPU with no game | 0% |
| CPU watching a game window / a whole display | 1.3% / 5–12% of one core |
| Private memory, idle / watching | 66 MB / 94–112 MB |
| +1 death, including redraw | 5 ms |
| Opening Settings the first time | 0.8 s |
| One look for a death screen, 1080p to 4K | 1–15 ms |

**Bad-input tests (same day)**
- Force-closed 10 times while counting: none of 161,097 saved deaths was lost.
- 300 randomly damaged data files: the app's data opened every time (28 failed before the fix).
- 3,000 damaged Wukong saves: none gave a wrong count.
- Another program holding the data file: 3 of 3 deaths counted in about 0.4 seconds each and were saved once it let go. It was up to 11 seconds, and the death was lost.
- Damaged saves, setups and profile lists, wrong phone keys and a silent OBS were all handled without a crash.

**Death screens on made-up scenes**

| Scene behind the text | Deaths found | False alarm: other words | False alarm: same view, text gone |
|---|---|---|---|
| Darkened, as many games do | 120 of 120 | 0 of 480 | 0 of 120 |
| Not darkened | 102 of 120 | 0 of 480 | 49 of 120 |

**Not tested:** real games, real OBS, real controllers, the packaged app, a full disk, a power cut, and running for hours.

- **Releasing:** raise the version number, merge to `main` and push a `v*` tag. GitHub then builds and publishes all four downloads.

| Version | Highlights |
|---|---|
| 2.12.0 | Sessions picker, Save / Load Progress, question before closing |
| 2.13.0 | New layout with a Home dashboard and sidebar |
| 2.14.0 | Transparent overlay, detection without an `.exe` |
| 2.16.0 | Guide, bug report, error log, OBS Browser Source, Hide From My Screen |
| 2.17.0 | Save-file death count, exclusive fullscreen, overlay designs, Setups Library |
| 2.19.0 | Roll back, colored designs, counting in the tray |
| 2.20.0 | One profile per game, notification bell, What's New |
| 3.0.0 | Tamil, step-by-step Add a Game, Synthwave and Bonfire, HUD Panel |
| 3.0.5 | Many detection fixes, faster matching, less memory |
| 3.0.6 | Death screens over any background, WUCHANG setup, Check Detection, crash fixes, less memory |
| Next | Wukong, better health bar and matching, easier start, clearer detection status, better overlays, safer data, timer removed |

---

## 7. Known limits
- A game with no death screen, health bar, log or readable save can't be counted automatically. Use the keys.
- Death text over a scene of nearly the same color can still be missed. In a made-up test, about 4 in 10 were found at a color difference of 20 (out of 255), and all of them at 80 or more.
- The health bar still gets some hard cases wrong (25 of 312 in an earlier test, not confirmed: the project has no saved test that repeats it).
- **Wukong** deaths appear when the game saves, usually as you come back to life, not at the moment you die.
- **Wukong, new shrine:** a real death isn't counted if it is saved together with a new shrine, or within 10 seconds of one.
- **Wukong, catching up:** deaths from before DUDC started watching aren't added, and a jump of more than 10 deaths at once is ignored.
- **Black picture:** exclusive fullscreen is handled only on Windows. On macOS and Linux, and for some protected or very old games, use borderless or windowed mode, or read the game from OBS.
- **Fixed-camera games that don't darken the screen for the death text:** the same view without the text can count as a death (49 of 120 in a made-up test). 3.0.6 does this too.
- **A held data file:** while another program holds it, saving anything else, such as a setting or a boss, can still freeze the window for about 5 seconds. Deaths still waiting are lost if the app crashes, or is closed while the file is still held; the log file lists them. The new messages about this are in English only.
- **Log text:** a repeat inside a repeat, like `(a+)+`, is refused because it could freeze the app. A few rarer slow patterns, like `(a|aa)+`, aren't caught. Plain words are never affected.
- **Long black screens:** a game that stays fully black for 5 seconds, such as on a long loading screen, turns the dot red and adds a bell note. The dot goes green again when the picture returns.
- **Reading from OBS:** the bell also adds a note when OBS isn't open.
- The Souls preset works by color. If it misfires, teach that game's death screen.
- **WUCHANG:** the Steam version's program name is a guess. If the setup isn't suggested, pick it from the library.
- **PlayStation pads on Windows** use an old Windows function that can fail, but only if you set a controller button.
- **macOS:** no controller support yet, needs the Screen Recording permission, and isn't notarized.
- **Linux:** pure Wayland can't see other windows or global keys. Proton and Wine games usually still work, through XWayland.
- **Steam Deck Game Mode** doesn't show the overlay on top of the game. Use Desktop Mode or the phone remote.
- Builds aren't code-signed yet, so Windows and macOS warn on first launch.

## 8. Ideas for later
- Test on more real games, and add ready-made setups (Hollow Knight / Silksong, Lies of P, Cuphead).
- Read PlayStation pads through a newer part of Windows.
- Controller support on macOS.
- Code signing.
- Animated overlay designs (made, on hold).
- An automatic "Was that your death screen?" question, and session recaps.
