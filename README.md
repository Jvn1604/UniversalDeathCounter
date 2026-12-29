<p align="center">
  <img src="assets/icons/readme_banner.png" alt="DePhantom Universal Death Counter (DUDC)" width="760">
</p>

<p align="center">
  <b>A free, lightweight death counter for Soulslike games and any other game: it counts your deaths <i>automatically</i>, grows a skull that evolves as you die, and it's built for streaming. Windows, Mac and Linux, and console games too.</b>
</p>

<p align="center">
  <a href="https://github.com/Jvn1604/UniversalDeathCounter/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Jvn1604/UniversalDeathCounter?color=ff4d4d&label=download"></a>
  <a href="https://github.com/Jvn1604/UniversalDeathCounter/actions/workflows/build-windows.yml"><img alt="Windows build" src="https://img.shields.io/github/actions/workflow/status/Jvn1604/UniversalDeathCounter/build-windows.yml?branch=main&label=windows"></a>
  <a href="https://github.com/Jvn1604/UniversalDeathCounter/actions/workflows/build-mac-linux.yml"><img alt="Mac and Linux build" src="https://img.shields.io/github/actions/workflow/status/Jvn1604/UniversalDeathCounter/build-mac-linux.yml?branch=main&label=mac%20%2B%20linux"></a>
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-b56cff">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-43b581"></a>
</p>

---

## Download

**[⬇ Download the latest release](https://github.com/Jvn1604/UniversalDeathCounter/releases/latest)** · [What's new (changelog)](CHANGELOG.md)

| File | What it is |
|---|---|
| `UniversalDeathCounterSetup.exe` | **Installer (recommended).** Start Menu and desktop shortcuts, plus an uninstaller. |
| `UniversalDeathCounter-<version>-portable.zip` | **Portable.** Unzip anywhere and run `UniversalDeathCounter.exe`. Data is stored next to it. |
| `UniversalDeathCounter-<version>-macOS.dmg` | **Mac** (Apple Silicon, macOS 11+). Drag the app into Applications. |
| `UniversalDeathCounter-<version>-x86_64.AppImage` | **Linux** (and Steam Deck desktop mode). Make it executable (`chmod +x`), then run it. |

> **"Windows protected your PC"?** The app isn't code-signed yet, so Windows SmartScreen warns about unknown publishers. Click **More info → Run anyway**. The full source is here and every release is built by GitHub Actions from this repository.

No Python or anything else needed. Windows 10 or 11, macOS 11 or newer, or a 64-bit Linux desktop.

<details>
<summary><b>Mac and Linux notes</b></summary>

**Mac**
- The app isn't notarized by Apple yet. The first time, **right-click the app → Open → Open**.
- For auto-detect, allow **Screen Recording** when macOS asks (or later in System Settings → Privacy & Security → Screen Recording), then reopen the app.
- Hotkeys need no permission. F-keys control brightness and volume unless you hold **fn**, or turn on *Use F1, F2, etc. keys as standard function keys* in System Settings → Keyboard. In the app, Ctrl means ⌘.
- Controller combos aren't available on Mac yet; use the keys or the phone remote.

**Linux / Steam Deck**
- Works on X11 desktops, and on Wayland through XWayland: Proton and Wine games are X11 windows, so hotkeys and auto-detect work while they have focus.
- Pick the game's `.exe` inside the Proton prefix or `steamapps/common`, as on Windows; the app finds it even though it runs inside Wine.
- On a pure Wayland session (no XWayland) apps can't see other windows or hear keys, so use a controller combo, the phone remote, or read the game from OBS (Console page).
- Controllers are read from `/dev/input/js*`: Xbox, PlayStation, Steam Deck and most others work.
- Steam Deck Game Mode doesn't show other apps on top of the game; use Desktop Mode or the phone remote.

</details>

## Coming in the next version

These are finished and described below, but not in the 3.0.6 download yet. The pictures show them too.

- **Black Myth: Wukong** counts deaths by itself, from the game's own save.
- **Fewer missed and false deaths:** death screens are recognized better, above all over changing scenes, in fixed-camera games and through OBS, and the health bar works in many more games.
- **Report a wrong or missed death with its picture** from Check Detection.
- **Clearer skulls:** each of the 16 steps now looks different, also at the overlay's size.
- **Overlay designs you can make your own:** your own pictures, a background image, and every line of text in every design.
- **Easier to start:** pick your game from a list of open windows, and an overlay design from pictures.
- **Safer data:** a death still counts while another program holds the data file, and a damaged file no longer stops the app.
- **The speedrun timer is gone:** DUDC is a death counter only. Your deaths, bosses and sessions stay.

The full list is in the [changelog](CHANGELOG.md).

## Screenshots

<p align="center">
  <img src="docs/screenshots/main-window.png" alt="Home: the game you're playing, today's and this session's deaths, this week's chart and bosses defeated" width="760">
</p>
<p align="center">
  <img src="docs/screenshots/death-counter.png" alt="Death Counter page: the big number with its evolving skull, +1, -1, Undo and Sessions" width="760">
</p>
<p align="center">
  <img src="docs/screenshots/dashboard-stats.png" alt="Stats page" width="420">
  &nbsp;
  <img src="docs/screenshots/overlay-dark.png" alt="Stream overlay" width="320">
</p>

| Auto death detection | Keyboard & controller bindings |
|---|---|
| <img src="docs/screenshots/auto-detect.png" alt="Auto death detection setup" width="420"> | <img src="docs/screenshots/controls.png" alt="Controls editor" width="420"> |
| **Statistics & graphs** | **Built-in OBS guide** |
| <img src="docs/screenshots/statistics.png" alt="Statistics" width="420"> | <img src="docs/screenshots/obs-guide.png" alt="OBS setup guide" width="420"> |

<sub>The deaths in these pictures are made-up examples.</sub>

## Features

### 💀 Automatic death detection
- **Add a game in two clicks.** Start it and pick it from the list of open windows, or choose its `.exe` (or its `.app` on a Mac; Proton and Wine games on Linux work too). The app watches that game's window and counts a death whenever the death screen appears.
- **No `.exe`? Watch a whole display instead.** If the game's `.exe` isn't found (a launcher, an emulator, cloud gaming), choose **Emulator, cloud gaming or a console stream** when you add it (or **More Options → What to watch → A whole display** on the Detection page), capture your death screen once (F8 on it, or Capture Screen afterwards), and the same screen on that display counts a death.
- **Works with any game.** Teach it the death screen once, either by pressing `F8` on the death screen or afterwards with **📷 Capture Screen…**, which lets you pick the frame from the last few seconds.
- **Zero setup for Souls games.** The built-in preset recognizes Elden Ring, Dark Souls I–III and Sekiro.
- **No death screen? Use the health bar.** Mark your health bar once at full health, and a death counts when it empties.
- **Black Myth: Wukong, with no death screen at all.** The game counts your deaths in its own save, so DUDC reads them there: on the Detection page, under *In-game death count (save file)*, pick your character's save. Each new death counts when the game saves, usually as you come back to life. Nothing on screen is watched, so pausing or switching windows can't add a death.
- **Or the game's log file.** For games that log deaths, such as Minecraft, it counts every new line that matches your text. This mode doesn't capture the screen at all.
- **Setups Library:** ready-made auto-detect setups shared by other players (Detection → **Setups Library**). Pick your game and deaths count with no calibrating; when you add a game from its `.exe` and the library has it, the app offers it. **Share My Setup…** saves yours as a small file to give a friend or add to the library (`presets/` in this repository; see its README). Setups hold only the captured screens and detection settings, nothing personal.
- **Missed a death?** Add another death screen in two clicks. Any saved one counts.
- **Counted wrong? Report it with the picture.** Check Detection shows the last ten decisions: counted deaths, near misses and deaths you added yourself. Pick a wrong one, look at the picture, and DUDC saves a small report file for you to attach on GitHub. The pictures stay in memory until you save a report, and the app never sends anything itself.

  <img src="docs/screenshots/check-detection.png" alt="Check Detection: how alike the screen was in the last 10 minutes, and pictures of the last decisions, each with a button to report it" width="560">

- **The game's own death count, from your save file (experimental)** (Detection page): every death the game has recorded for that character, including deaths from before you installed DUDC and from earlier NG+ cycles, with an optional *this cycle only* count. Elden Ring, Sekiro, Dark Souls II/III and Black Myth: Wukong saves are found by themselves; for other games, pick the save. It learns where the count is from your next two deaths (counted as usual), then shows it as the big number if you like (*In-Game (Save File, Experimental)*). Works with any save that isn't encrypted (Dark Souls II/III's are decrypted on Windows). Once the count is found, tick **Count deaths from this save** and new deaths count by themselves when the game saves, instead of from the screen. Only the file is read.
- **Switches to the right game** when you launch it. A new session starts after a break of 16 hours or more; a restart, crash or update in between continues the same session, and the **Sessions** button next to Undo brings back any earlier one.
- **Works in exclusive fullscreen on Windows:** if the normal capture comes out black, the app switches by itself to Desktop Duplication (what OBS's Display Capture uses), which sees fullscreen games too.
- **Screen capture only:** no memory reading and no injection, so it's safe with anti-cheat.

### 🎮 Controls, your way
- Global hotkeys work while the game is focused (defaults below), on Windows, Mac and Linux.
- **Xbox, PlayStation (DualShock 4 / DualSense), Steam Deck and most other controllers** on Windows and Linux. Bind a button combo such as *View/Share + D-pad Up*. One binding works on both kinds of pad.
- **Keybind editor with live conflict detection.** It flags duplicates, keys that would block typing, keys another program already took, and overlapping combos.

### 💀 A skull that evolves as you die
Every 10 deaths your skull earns something new: a crack, horns, blood, fangs, a third eye, burning eyes, flames, tusks, an aura and a red crown. Past 100 its horns, crown and flames change colour, with floating shards, icicles or a ring, up to a golden **God of Death** at 1000. It sits next to the counter on the Death Counter page (with how many deaths until the next one) and on the stream overlay.

<p align="center">
  <img src="docs/screenshots/skull-tiers.png" alt="The 16 skull tiers, from Fresh Spawn at 0 deaths to God of Death at 1000" width="760">
</p>

### 📺 Made for streaming
- **The overlay reads `DEATH - 12`** with your skull beside it and its name underneath (`THIS SESSION · BRUISED`). Turn the skull off from the overlay's right-click menu or its settings.
- **OBS-ready overlay, styled your way:** a card in any color, your own picture as the background, or green-screen mode for OBS's Chroma Key. Choose the font, number and text colors, size, corner roundness, opacity, a solid black outline (or a soft shadow) that keeps text readable on bright scenes, and which lines show.
- **`deaths.txt`** for OBS Text sources, with your own template, e.g. `{game} - {boss}: {deaths}`.
- **OBS Setup** (sidebar) walks you through every method, with one-click setup buttons. Best: the **Browser Source**. OBS shows the counter straight from the app, truly transparent (no green screen), and the number pops on every death. Only this PC can open its link.
- **Right-click the overlay** to count from it, switch what the big number shows, change the background or number size, lock it in place, keep it on top, make it click-through, or move it to another display. **Hide From My Screen** moves it behind your other windows (your game covers it) and lets clicks through, while it keeps counting live for OBS (Window Capture or the Browser Source); the overlay key, the sidebar or *Bring Back* puts it in front again. **Turn Overlay Off** turns it off everywhere. It comes back the way you left it next time you start the app. Double-click it for all its settings.
- **Overlay designs:** besides the classic card, five complete looks drawn by the app: **Kanji Seal** (a red 死 seal), **Neon Sign** (glowing neon tubes and a neon skull), **Tombstone** (an R.I.P. gravestone with candles, a pumpkin and a ghost), **Death Banner** (a gothic title with ornate swirls) and **HUD Panel** (an angular black-and-white game HUD). Pick one in Settings → Overlay or the overlay's right-click menu; it shows the same in the OBS Browser Source. No image files: they stay sharp at any size.
- **Make a design your own** (Settings → Overlay): accent, number, word and panel colours, font, skull size, and your own text on the seal or the gravestone. **Use your own pictures** for the skull, the seal, the neon frame, the gravestone, candles, pumpkin, ghost, swirls or stripes, or hide the parts you don't want. Put **your own image, a card or a green screen behind it**, and choose which lines show: game, boss, what it counts, session and all-time. Each design remembers its own settings.
- **Drag and resize every part** of a design in the Settings preview, and give each line of text its own colour, size and place. Add a line of your own, such as `{game} - try {deaths}`.
- **Save your looks**, share them with a friend as one file, and let each game use its own.
- **Move to a new PC with one file:** every profile, death, setting, look and picture.
- **An effect when you die:** pop, shake, glow or a splash of blood, on the overlay and in OBS.

  <img src="docs/screenshots/overlay-designs.png" alt="The five drawn overlay designs: Kanji Seal, Neon Sign, Tombstone, Death Banner and HUD Panel" width="760">

- **Backgrounds:** card, green screen (for OBS Chroma Key), **transparent** (just the text floating over your game) or your own image.
- **Overlay settings** (Settings → Overlay): font, number size and colour, the **death word** (DEATH, TRIES, or none) with its **own colour and size**, before or after the number, what goes between them (-, :, ×, ·, | or nothing), bold, letter spacing, skull size, space inside the card, alignment, card border and roundness, which lines show, always on top, lock position, and click-through (turn it off from the tray menu).
- **Multi-monitor:** move the overlay to any display. The overlay remembers its place and size as soon as you move it; if its monitor isn't on yet when the app starts, it goes back once it is. Watching a whole display, F8 on a death screen switches to the monitor the game is on.

### 📊 Tracking & stats
- **The big number shows the game's all-time deaths** by default. Click the caption under it (or right-click the overlay) to show this session's or this boss's deaths instead; the counter, the overlay and mini mode follow.
- **Continue a past session:** the **Sessions** button next to Undo lists every session of the game (when, how long, how many deaths). Pick one and keep counting in it.
- Session, boss and all-time counts, all at once, and they're independent: **Reset Session** starts a fresh session without touching the all-time total, and **Reset Total** zeroes the total without touching the session. Counts never go below zero.
- Switch bosses with the ◀ ▶ buttons or `Ctrl+F9` / `Ctrl+F10` from in-game. Defeated bosses are skipped.
- **Boss kills are detected too.** After your first boss of a game, use **Capture Screen** (Detection page) to teach it that game's victory banner (e.g. *GREAT ENEMY FELLED*). Every later kill of the selected boss then marks it **Defeated ✓**, keeps your "deaths until victory", and selects the next boss. There's also a **Boss Defeated** key (`Ctrl+F11`) for doing it by hand.
- Notes on individual deaths, session history, and graphs: per boss, over time, and per session.
- Ready-made boss lists for Elden Ring, Dark Souls III, Sekiro, Bloodborne, Hollow Knight and Cuphead.
- **Every game has its own profile** (pick it from the box at the top): adding a game makes one, and launching a game switches to it. Your keys and look are the same in all of them. JSON backup and restore (loading a save of a game you have combines it, never doubles it), auto-saves, and CSV export.
- **Make the main window yours** in **Settings → Appearance**: any installed font (each shown in its own style), text and death-number colors, a background image with adjustable dimming, and **game artwork**: a faded banner of the selected game behind the counter cards (off by default; found on Steam, or right-click the game → *Choose Artwork…*). **Changes preview live** as you edit, on the main window and the overlay; Discard Changes puts everything back.

### 🎮 PlayStation & Xbox
The **Console** page (sidebar) makes DUDC work when the game runs on a console:
- **Phone remote:** switch it on and open the link on your phone (same Wi-Fi). Big **+1**, Undo, boss buttons, the live count, and no app to install. Only links with the secret key work, and **New Link** cuts off old ones. Windows may ask to allow network access the first time: allow private networks.
- **Auto-detect from a window:** pick the window the game shows in on this PC: **PS Remote Play**, the **Xbox app**, your capture card's app (e.g. Elgato 4K Capture Utility), or an **OBS Windowed Projector** of your capture card source. Death screens, the Souls preset, health bars and boss kills then read that window. Keep it visible: a minimized or covered window can't be read.
- **Read the capture card from OBS (best with a capture card):** in OBS turn on *Tools → WebSocket Server Settings → Enable WebSocket server*, then on the Console page enter the port and password (*Show Connect Info*), click **Connect** and pick your capture card source. DUDC asks OBS for a still of that source 5 times a second: nothing has to stay visible, and OBS keeps the card. Needs OBS 28 or newer (the WebSocket server is built in). No extra software is installed.

### 🎨 Themes
- **Phantom Dark** and **Daylight** are built in.
- **Synthwave** (hot pink and cyan neon over a deep purple night) and **Bonfire** (charred panels and ember gold over a warm glow) are **downloaded only when you pick them** in Settings → Appearance (about 28 KB each, from this repository) and can be **uninstalled** again, so the install stays small. They're built from the built-in themes (`packaging/make_themes.py`), so every screen looks right in them.
- Every button has a clear icon ([Lucide](https://lucide.dev), ISC licence).

### ✨ Comfort
- **English or Tamil** (Settings → General → Language). A few of the newest messages are still in English only.
- **Home dashboard** in a bento layout (cards of different sizes fitted together; two columns on a narrow window): a friendly greeting, **Now playing** (the game, its count and whether auto-detect is hooked, one click from counting), today / this session / all-time / bosses beaten, this week's deaths per day (and versus last week), and boss progress with the bosses that killed you most.
- **Death Counter page:** everything for counting in one place: game and boss, the big number with your skull, +1 / −1 / Undo / Sessions (all one height), auto-detect status, Set Exact Count and resets. Hover −1 and Undo to see the difference: −1 is logged as a death taken off, Undo takes back the last +1 or −1 as if it never happened.
- **Auto-detect status at a glance:** a coloured dot: green = watching the game, yellow = waiting (for the game to start, or paused), red = needs attention, grey = off.
- **Fits any window size:** rows rearrange when the window is narrow, so nothing is cut off. The button at the top of the sidebar collapses it to icons only (remembered).
- **Guide (the ? at the top):** a Get Started checklist that ticks itself off as you go, a **Learn** tab that explains every major feature step by step (counting, sessions and saving, bosses, auto-detect with and without the `.exe`, other detection methods, overlay and OBS, mini mode / phone / controller, consoles, looks, and what to do when something doesn't work), each with a button that takes you there, and your keys.
- **Report a bug** (the bug icon at the top): write what happened and it opens a pre-filled issue on GitHub with your app version, system and the last errors (your user name removed). You review it there before sending. The icon turns red when an error was logged.
- **Error log** (⋮ → Error Log): a summary (errors and warnings since the app started), errors in red and warnings in orange, a search box, only-problems filter, Clear, Copy, Open log file. **Report a problem** shows the full report before anything leaves: copy it, or open it on GitHub.
- **Settings save with Undo:** after Save, a message says your settings are saved with an **Undo** button for 5 seconds. Closing the app with unsaved settings asks first. Scrolling the page never changes a drop-down or number box by accident.
- **You always see what happened:** adding, renaming or deleting games and bosses, resets, exact counts, saves, detection changes and more each show a short message in the window.
- **Saving is automatic:** every death is saved the moment it happens, and a full save file follows shortly after any change and when you close (*✓ Auto-saved* at the top shows when). **Save Progress** only makes an extra copy. If another program holds the data file, a death still counts at once and is saved as soon as the file is free. A damaged data file is kept under another name, and the app still opens.
- **Found a bug?** The bug icon writes a report you can paste into the **[bug sheet](https://docs.google.com/spreadsheets/d/1pvzlu8mhHzvvKCHb-E5NDlmtqT-gW0ZHRZUMq2xmtaw/edit?usp=sharing)** (⋮ → Bug Sheet), or open it on GitHub.
- **Only what you use:** switch off Stats, the Console page or mini mode in **Settings → General → Features**. They disappear from the sidebar, menus and tray, and their background work stops. Your data stays, and switching one back on brings it all back.
- **Mini mode:** a tiny always-on-top window with the count, +1 and Undo, for one-monitor setups. Sidebar or tray.
- **Right-click the Game or Boss box** to rename it or mark the boss defeated, without opening Games & Bosses.
- **Tray menu** has +1, Undo, Boss Defeated, pause detection, mini mode and the overlay.
- **One place for everything:** pages and tools in the sidebar (Settings is a page too, not a separate window), profiles and saves at the top right. No duplicated menus.
- **Keeps counting in the background:** closing asks whether to keep counting in the tray, so F9 / F10, the overlay and auto-detect keep working. Settings → Controls shows a key check: press a key anywhere (even in a game) and it shows when the app gets it.
- **Death screens from screenshots match anyway:** a death screen taught from an uploaded screenshot framed a little differently from the game (whole monitor, title bar, another resolution) is still found. The Detection page names the next setup step.
- **Microsoft Store / Game Pass games:** start the game, then *Add game → A running game…* (or *Pick a Running Game…* on the Detection page) takes its .exe from its window, since the Store's folder can't be browsed.
- **Know it counted:** a sound and a red flash around the overlay when auto-detect counts a death; the Detection page shows the live match score with a per-game sensitivity slider. Stats shows time played and deaths per hour.
- **Notification bell:** the bell at the top keeps the messages that matter (an update, a key another program took, auto-detect pausing, a failed save), even if you were in the game when they came; a red badge counts the new ones and each has a button to fix it.
- **What's New:** the changelog inside the app (⋮ → *What's New*, or About). It opens once after an update with what changed.
- **Roll back:** ⋮ → *Roll Back to an Earlier Version…* installs an older release if an update gave you trouble (your data stays).
- **One-click updates:** the card at the bottom of the sidebar shows whether you are up to date (checked at startup, every 6 hours, or with its refresh button). When a new version is out, click **Update**: the installed app downloads it, updates itself and reopens. (Portable copies, Mac and Linux open the download page.)
- Deleting a game tells you exactly what goes with it (deaths, bosses, sessions).

### 🪶 Lightweight
- A 30 MB installer (about 95 MB installed), and **no** background services.
- Detection checks the game window 5 times a second and stops when the game isn't running.
- Controller polling only runs while a pad is connected.
- Your data is a local SQLite file, and nothing is uploaded. The only network requests are an optional update check against GitHub Releases, if you pick a downloadable theme (Synthwave, Bonfire) that theme's download, if you turn on game artwork, one look-up on Steam per game (its Steam folder or its name; the picture is then kept), and the Setups Library's list when you open it or add a game (only with update checks on).

## Quick start

1. Install and open **DUDC**. The **Quick Start** checklist opens and ticks itself off as you go.
2. Launch your game.
3. In DUDC click **Add a Game…** and pick it from your open windows. (Or choose its `.exe`; on a Mac the game's app, on Linux the `.exe` in its Proton folder or the game's program.) On Windows any mode works, exclusive fullscreen too; on a Mac or Linux use **borderless or windowed**.
4. Die. 💀
   - **Souls games** are counted automatically.
   - **Any other game:** the first time, press `F8` on the death screen and drag a box around the death text. From then on deaths are counted automatically.
5. Streaming? Click **OBS Setup** in the sidebar.

You can always count by hand too: **+1 Death** (`F9`), **-1** (`F10`), **Undo** (`F11`).

## Default controls

| Action | Keyboard | Controller |
|---|---|---|
| +1 Death | `F9` | not set |
| -1 Death | `F10` | not set |
| Undo | `F11` | not set |
| Toggle overlay | `Ctrl+F12` | not set |
| Calibrate death screen | `F8` | not set |
| Pause / resume auto-detect | `Ctrl+F8` | not set |
| Previous / next boss | `Ctrl+F9` / `Ctrl+F10` | not set |
| Boss defeated | `Ctrl+F11` | not set |

To change any of them, go to **Settings → Controls**:
- **Keyboard:** click a field and press a key.
- **Controller:** click **Record**, then hold a button combo and release it.

Controller presses also reach the game, so use a combo, not a single button.

## Auto death detection: how it works

The **Detection** page always shows the next step and the button for it. To change how deaths count, click **No Death Screen?**; every setting is under **More Options → Set Up Detection**:

| Method | Best for | Setup |
|---|---|---|
| **Calibrated death screen** | Any game with a death screen | Press `F8` on the death screen and box the death text |
| **Souls preset** | Elden Ring, Dark Souls I–III, Sekiro | None |
| **Health bar empties** | Games without a death screen | At full health, press `F8` and box your health bar |
| **The game's save file** | Black Myth: Wukong, and (experimental) games whose save holds a death count DUDC can find | Pick your character's save on the Detection page; for other games, die twice, then tick **Count deaths from this save** |
| **Game log file** | Games that write deaths to a log (e.g. Minecraft) | Choose the log file and the death text, then click **Test** |

**Death screens:** DUDC grabs the game's window a few times per second. It compares the area where the death text appears with the death screens you've saved, using a contrast-independent image match, so fade-ins and brightness changes don't matter. It also remembers the color of the death text or symbol: the same colored mark in the same spot counts, whatever the scene behind it looks like. And it compares the outline of the letters, which finds see-through, dark, slightly moved or resized text. The text must also stand out from what's around it, so the same view without it doesn't count.

**Health bar:** a death counts when the bar stays empty for a second, one-hit kills included. While you play, DUDC learns what the empty part of your bar looks like, so it can tell an empty bar from one that a menu, map or cutscene hides, covers or darkens. A bar that turns yellow or red as it drains, or flashes white, is still your bar. The catch: a bar with a see-through background leaves nothing to recognize, so there a death counts only from low health (about a third or less), and in a very dark scene a one-hit kill can be missed: press `F9` for those. Death screens you add still count in this mode too.

**Log file:** each new line matching your text is one death. Lines already in the file when detection starts are skipped, and a new log from the next game launch is followed automatically. The text is a case-insensitive regular expression, so `|` separates alternatives. In Minecraft, for example, use `latest.log` in `%APPDATA%\.minecraft\logs` with `YourName (was slain|died|fell|drowned|burned|blew up)`. In multiplayer, include your name so other players' deaths don't count.

To keep the count accurate:
- **No double counting:** a death needs about half a second of death screen, and a long death screen counts once.
- **Cooldown:** a short gap between deaths is enforced (8 s by default, adjustable).
- **Pause** with `Ctrl+F8` for cutscenes, co-op, or watching someone else play.
- **Calibrate tightly:** box just the death text (like "YOU DIED"), not the game world behind it.

**Supported:** any game with a consistent death screen, a visible health bar, or a log that records deaths. Elden Ring, Dark Souls I–III and Sekiro work with no setup.

**Limitations:**
- On Windows, exclusive-fullscreen games are read through Desktop Duplication when the normal capture is black. On a Mac or Linux, or if a game still captures as black (some protected or very old games), use borderless or windowed mode, or read the game from OBS (Console page). The app tells you if this happens.
- Games with no death screen, no health bar and no death log can't be detected. Use the hotkeys there.
- The Souls preset looks for red in the middle of the screen, so a big red object there (a cape, blood) can count as a death. If it misfires, teach that game's death screen and use that instead.
- A death screen shown for less than a second is usually missed, and one over a scene of nearly the same color can be.
- Deaths read from a save count when the game saves, not at the moment you die.

## Troubleshooting

**A hotkey doesn't work / "Hotkey unavailable"**
Another program has already registered that key. On many PCs plain `F12` is taken. The app keeps trying and tells you once the key is free; or pick another key in **Settings → Controls** (the editor warns you as you type). On a laptop, the F keys may be brightness/volume keys: hold **Fn** with them, or turn on Fn Lock.
- **Mac:** F-keys need **fn** unless you turn on standard function keys (System Settings → Keyboard).
- **Linux:** a pure Wayland session doesn't allow global keys; see the Mac and Linux notes under Download.

**Deaths aren't detected**
1. Check the status line on the Death Counter page. It should say *"Watching <game>.exe for deaths"* (or *"Watching Display 1 for deaths"*).
   If it keeps saying *Waiting for <game>.exe to start* while the game runs, the game runs under another program: choose **More Options → What to watch → A whole display** on the Detection page.
2. If it says the capture is **black**, switch the game to borderless or windowed mode (on Windows, exclusive fullscreen is normally handled for you), or read the game from OBS (Console page). On a Mac, allow Screen Recording for the app; on a Wayland desktop, read the game from OBS instead.
3. If it's watching but misses deaths, click **Check Detection** (Detection page) right after a death: it says why it wasn't counted and has a button that fixes it.

**The overlay shows a green box in OBS**
Add a **Chroma Key** filter to the source (Key Color Type: Green). See **OBS Setup** in the sidebar.

**My antivirus complains**
False positives happen with unsigned apps. DUDC uses the system's own hotkey API (no keyboard hook) and ships as a normal folder build to keep this to a minimum. You can check every build's source and logs under [Actions](https://github.com/Jvn1604/UniversalDeathCounter/actions).

**Where is my data?**
- **Mac:** `~/Library/Application Support/UniversalDeathCounter/saves/`
- **Linux:** `~/.local/share/UniversalDeathCounter/saves/`
- **Installer:** `%APPDATA%\UniversalDeathCounter\saves\`
- **Portable:** the `saves` folder next to the exe.

**Move everything to another PC, or keep a full backup:**
- **⋮ (top right) → Back Up Everything…** puts every profile, death, setting, look and picture in one `.dudcbackup` file. Your OBS password isn't in it.
- **⋮ → Restore Everything…** replaces what's in the app with that file. What you had is backed up first, in `Saved Progress`. The app closes; open it again and everything is there.

**Save and load one profile's progress:**
- **⋮ → Save Progress… (Ctrl+S)** saves the open profile's games to one file, including the session in progress.
- **⋮ → Load Save…** brings it back and carries on with that session. Replace swaps your data for the save's (yours is saved first); Add puts its games next to yours. Older backups load too.
- **Auto-save:** about 15 seconds after any change, every 5 minutes and when you close the app, to `Saved Progress` in the data folder above.
- **Closing asks first**, and your progress is already saved by the time it asks. Turn the question off in Settings → General.

## Build from source

Requires Python 3.12+ on Windows, macOS or Linux. The table uses Windows paths; on Mac and Linux use `venv/bin/` instead of `.\venv\Scripts\`.

```powershell
git clone https://github.com/Jvn1604/UniversalDeathCounter.git
cd UniversalDeathCounter
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python -m src.app
```

On a Mac or Linux:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python -m src.app
```

| Task | Command |
|---|---|
| Run tests | `.\venv\Scripts\python -m pytest` |
| Lint and conflict-marker checks | `.\venv\Scripts\pre-commit run --all-files` (or `pre-commit install` once to run them on every commit) |
| Build the app folder | `.\venv\Scripts\pyinstaller packaging\UniversalDeathCounter.spec` → `dist\UniversalDeathCounter\` |
| Build the installer | `iscc packaging\installer.iss` ([Inno Setup 6](https://jrsoftware.org/isinfo.php)) |
| Build the Mac app / Linux AppImage | the same `pyinstaller` command on that OS (`dist/UniversalDeathCounter.app`), then `packaging/make_appimage.sh <version>` on Linux |
| Regenerate icons / screenshots (incl. the skull tiers) | `python packaging\make_icons.py` / `python packaging\make_screenshots.py` |

**Releasing:**
1. Bump `APP_VERSION` in `src/utils/constants.py`.
2. Merge to `main`.
3. Push a matching tag such as `v2.11.0`.

GitHub Actions then tests on all three systems, builds the installer, portable zip, Mac .dmg and Linux AppImage, and publishes the release. If the repository secrets are set, it also code-signs them; see [docs/code-signing.md](docs/code-signing.md).

<details>
<summary><b>Project structure</b></summary>

```
src/
├── app.py            # Entry point
├── core/             # Counter, session and statistics logic
├── database/         # SQLite layer (the only module with SQL)
├── detection/        # Window lookup per OS, capture, death-screen matchers, OBS client
├── models/           # The game record
├── hotkeys/          # Global hotkeys (Windows, macOS, X11), controllers, conflicts
├── overlay/          # OBS overlay window and its designs
├── i18n/             # Translations (Tamil)
├── ui/               # Main window, Home dashboard, skulls, Quick Start guide, dialogs
├── themes/           # Built-in stylesheets (Phantom Dark, Daylight) + theme catalog
└── utils/            # Constants, platform info, profiles, startup, phone remote, updater
packaging/            # PyInstaller spec, Inno Setup script, AppImage script, signing, icon/screenshot tools
themes/               # Downloadable themes (Synthwave, Bonfire), fetched by the app on request
tests/                # pytest suite (790+ tests, run on Windows, macOS and Linux)
```

Design notes:
- **Event-sourced counting:** every +1 and -1 is a row with a signed `delta`, so undo, history and graphs come for free.
- **Detection only reads the screen** through pure-numpy matchers, so it's unit tested without a game.
- **No heavy dependencies:** PySide6, numpy, mss and psutil. The OS APIs (hotkeys, controllers, window lookup: Win32, Carbon/Quartz on macOS, X11 and the kernel's joystick devices on Linux) are called directly through `ctypes`.

</details>

## Roadmap

- [x] Automatic death detection with per-game calibration and a Souls preset
- [x] Xbox and PlayStation controller bindings, plus a keybind editor with conflict detection
- [x] Multi-monitor support, and an OBS setup guide
- [x] Console players: phone remote, window capture and OBS capture-card reading
- [x] Evolving skull, Home dashboard and Quick Start guide
- [x] macOS and Linux (including Steam Deck desktop mode)
- [ ] Controller combos on macOS
- [x] Shareable detection setups (Setups Library)
- [x] Live detection score and sensitivity slider
- [ ] More ready-made setups (Hollow Knight / Silksong, Lies of P, Cuphead)
- [x] Exclusive-fullscreen capture on Windows (Desktop Duplication)

Ideas and bug reports are welcome in [Issues](https://github.com/Jvn1604/UniversalDeathCounter/issues).

## Contributing

1. Fork the repo and create a branch.
2. Run `pre-commit install` once so commits are checked for lint errors and leftover merge-conflict markers.
3. Add tests for logic changes and make sure `pytest` passes.
4. Open a pull request explaining what changed and why.

## License

[MIT](LICENSE) © Jeeventhiran Sivanantham
