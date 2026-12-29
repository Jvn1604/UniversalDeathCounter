# Changelog

What changed in each version of DePhantom Universal Death Counter (DUDC),
newest first. Downloads are on the
[Releases page](https://github.com/Jvn1604/UniversalDeathCounter/releases).

## [Unreleased]

## [3.0.8] - 2026-12-29

### Added
- **Black Myth: Wukong counts deaths by itself.** The game has no death screen, but it
  keeps its own death count in its save. On the Detection page, under *In-game death count
  (save file)*, pick your character's save: each new death counts when the game saves,
  usually as you come back to life. Unlocking a new shrine, which can raise the game's
  own number, isn't counted as a death.
- **Deaths can count from other games' saves too** (experimental). Once DUDC has found the
  game's own death count, tick *Count deaths from this save* on the Detection page and
  check the number it shows. New deaths then count when the game saves, and the death
  screen isn't used meanwhile. If the count can't be found any more, the bell says so and
  your earlier way of counting is back.
- **Report a wrong or missed death with its picture.** Check Detection shows the last ten
  decisions: counted deaths, near misses and deaths you added yourself. Pick a wrong one and
  DUDC saves one file with the picture and the game's detection setup, and opens GitHub for
  you to attach it. The pictures stay in memory until then, and nothing is sent by the app.

- **Make the overlay designs your own** (Settings → Overlay).
  - **Your own pictures:** swap the skull in any design, the Classic card too. Also the
    seal (Kanji Seal), the neon frame (Neon Sign), the gravestone, candles, pumpkin and ghost
    (Tombstone), the swirls (Death Banner) and the stripes (HUD Panel). Everything but the
    skull can also be hidden.
  - **Something behind the design:** your own image, a colored card or a green screen.
  - Your own text on the seal and the gravestone, and the panel's color.
  - **Move and resize every part:** drag it in the Settings preview. The overlay itself
    can't be changed by accident while you play.
  - **Each design remembers its own** colors, pictures, text and layout.
- **Save your own looks** under a name, share one as a file with its pictures, and let a game
  always use its own look.
- **Control over each line of text:** color, size, and above or below the count. Plus one
  line of your own, such as `{game} - try {deaths}`.
- **Move to another PC with one file:** ⋮ → Back Up Everything… holds every profile, death,
  setting, look and picture, and Restore Everything… puts them back. What you had is backed
  up first. The OBS password isn't in the file.
- **Delete a profile from the GAME box** at the top right. A copy of its games is kept in
  Saved Progress first, so Load Save can bring them back.
- **An effect when you die:** Pop, Shake, Glow or Blood splash, on the overlay and in OBS.
  Pop is on by default; choose None to turn it off.

### Changed
- **Everything under Show works in every overlay design.** Game name, boss name, what it
  counts and the Session • All-time line only worked in the Classic card. If you already use
  another design, these start unticked, so your stream looks the same until you tick them.
  Settings now shows only what works with the chosen design, and the overlay's right-click
  menu has them all under **Show**.
- **Better overlays.**
  - Pick a design from pictures in Settings → Overlay.
  - Kanji Seal, Tombstone, Death Banner and HUD Panel are easier to read on any scene:
    dark rims behind white parts, a big light number on the gravestone, larger labels.
  - Classic card: the lines sit together, there's no empty line without a boss, the small
    text is larger and grows with the number, and choosing a bigger number makes the card
    big enough for it. An overlay you've already placed keeps its size and place.
- **Every step of the skull is now easy to see,** also at the overlay's size. Some steps, such
  as 80, 90 and 100 deaths, looked almost the same. Now Bruised is cracked, Bloodied bleeds,
  the flames look like flames, and there are fangs, tusks and a red crown. Past 100 the horns
  and crown take the new color too, with shards, icicles, a ring and golden rays. The names
  and the deaths they need are the same.
- **Easier to start and to understand.**
  - Adding a game: start it and click it in a list of your open windows. Finding the .exe
    still works.
  - The Detection page shows one next step with the button that does it. Everything a
    set-up game doesn't need is under **More Options**.
  - "How do you know you died?" shows the three usual answers first, in fewer words.
  - Teaching the death screen is explained in three short steps.
  - The open windows list waits for your click: it could take the first window by itself.
- **Death screens are recognized better, and with less work.** DUDC now also compares the
  outline of the death text. In tests, half see-through text over a changing scene was
  found 97 times in 100 (28 before), white text over a busy scene 97 (71 before), and text
  that moved and changed size about twice as often. A look takes about half as long.
  Screens you've already saved get this too; very old ones need teaching again.
- **Fewer false deaths in games with a fixed camera.** The same view without the death text
  could count as a death. In tests that happened 10 times in 554 (91 before).
- **Short death screens are caught more often,** above all through OBS: in a simulation, one
  shown for a second counted 86 times in 100 (37 before).
- **The health bar works in many more games.** One-hit kills count now, from any health.
  A bar that changes color as it drains (green, yellow, red) no longer counts a death that
  didn't happen, and its real deaths are seen. A menu, map or loading screen that hides
  the bar at medium health is no longer mistaken for a death, and two deaths a few seconds
  apart both count.

### Fixed
- **Quick Start's detection step is ticked only when deaths can count by themselves.** It
  stayed unticked for Black Myth: Wukong, and was ticked for a health bar you hadn't
  marked or a log file you hadn't chosen.
- **Check Detection says when the game's log file isn't set up yet.**
- **The status dot shows the right color.** A game with a word like "black" in its name
  turned it red while everything worked, and it stayed grey when the screen capture was
  blocked or OBS refused the connection.
- **The bell keeps every problem that stops deaths from counting**: also a source that is
  black in OBS, OBS errors, and a log file that can't be read.
- **A black picture is noticed in a normal window on Windows 11 too.** The thin border
  Windows draws around it made the picture look not quite black, so the dot stayed green.
- The Stats page fits narrower windows: a long boss name pushed its cards past the edge.
- The Detection page no longer says "All set" while the status above it shows a failure.
- Check Detection works in Tamil: it could say the screen isn't being read when it was.
- **DUDC no longer guesses a save's death count.** If several different numbers went up with
  each death, it could pick the wrong one; now it keeps learning until one is left.
- A death added with F9 no longer counts again when the game saves something else before it
  saves that death.
- **The window no longer freezes for up to 11 seconds when another program holds the data
  file.** The death counts at once and is saved as soon as the file is free, with the time
  it happened. The bell says so if that takes more than 30 seconds.
- **A death is really tried again when it can't be saved.** The second try never ran, so
  that death was lost.
- The app closes properly even if another program still holds the data file, and says so if
  a death couldn't be saved.
- The sound and "Death auto-counted" no longer appear for a death that couldn't be counted.
- **A damaged data file no longer stops the app from opening.** Some kinds of damage did:
  now the file is always kept under another name and the app starts with a new one.
- A file that isn't a save, or is damaged, always gets a message when you load it. Some
  kinds were ignored without a word. A damaged setup file or profile list is handled too.
- Log detection refuses a search text that could freeze the app, such as `(a+)+`.
- The phone page says a link no longer works for any wrong key; some got no answer.
- Opening an empty profile stops reading the last game's save file, which caused an error
  the next time that game saved.

### Removed
- **The speedrun timer.** DUDC is only a death counter now: the Timer page and window,
  splits, run history, the number-pad keys, "Deaths this run", Settings → Speedrun, and
  the installer's question about what to show are gone. Your deaths, bosses, sessions,
  screens and settings stay as they are. Splits and runs you saved aren't shown any more,
  and new save files leave them out.

## [3.0.6] - 2026-12-28

### Added
- **A ready-made setup for WUCHANG: Fallen Feathers** in Detection → Setups Library.
  It knows the red "You Have Fallen" mark over any scene, and leaves the similar
  "Madness Descends" mark alone.
- **Check Detection** (Detection page): a death wasn't counted? It says why in plain
  words, shows how close the last 10 minutes came in a small graph, and has a button that
  fixes it.

### Improved
- **Death screens are found over any background.** When you teach a death screen,
  the app now also remembers the color of the death text or symbol. Wherever that
  same colored mark shows up again in the same spot, it counts, however different
  the scene behind it looks, even with no dark band behind the text and during a
  fade-in. Teach your death screen again to get this. Screens taught before this
  update keep working as they did.
- **...even when the text isn't exactly where you taught it.** For games like WUCHANG:
  Fallen Feathers, where the scene behind the death text changes every time, the app
  now also looks for the colored text a little around its spot and slightly bigger or
  smaller. That covers a window with a title bar, text that grows as it appears, and a
  setup shared from another PC. It also works for marks with a rough, painted texture,
  and when the same red looks a little more orange in one capture than in another.
- **One dimmed moment no longer loses a death.** A flash or effect passing over the death
  text used to start the check over; one look that nearly matched is now let through.
- **Much less memory while you play (Windows).** In the tray or behind a game, the app
  hands the memory it isn't using back to Windows. Nothing is unloaded or lost.
- **About 2.5 MB smaller install.** Parts of the image-math library the app never uses
  are left out.

### Fixed
- **Crashes with a controller plugged in (Windows).** Every 2 seconds the app asked an
  old Windows joystick function about controllers. It could fail inside Windows and
  damage the app's memory: crashes, or counts that stopped being saved. The app now only
  uses it for controllers that need it (PlayStation and other non-Xbox ones), and only
  when you've set a controller button for an action.
- **A failed save of a death is tried again** on a fresh connection, so one problem no
  longer blocks every count after it. If it still can't be saved, the app says so.
- **No more crash right after closing the app**, and a close that gets stuck ends by
  itself, so the app opens again instead of saying it's already running.
- **The app opens even if its data file or profile list is damaged.** The damaged file is
  kept under another name, and the app tells you which auto-save brings your deaths back.
- **A damaged save can't cost you your data.** If something in a save couldn't be read,
  Load Save could stop halfway, with your own games already removed or mixed with the
  save's. Now a save loads completely or nothing changes, run in progress included.
- **The game list at the top keeps up with your game's name.** After Rename Game, or
  after replacing your data with another game's save, it still showed the old name.
- **Green Screen overlay: the small lines are readable again.** The game, boss and
  caption were dark text inside the black outline, so they ran together. They're light
  now, unless you picked your own color or switched the text edge off.
- **Set Up Detection: button texts are no longer cut off.**
- **Home:** the word in the boss ring no longer runs over the ring.
- **Clear All Data stops if its safety copy can't be saved** (a full disk, for example).
  It used to delete everything anyway.
- **The OBS Browser Source now matches the overlay.** Your background image, the thin
  card border and a design's Opacity never reached OBS. They do now, so you may notice
  a thin red border or a slightly see-through design on stream: change them in
  Settings → Overlay (Border and Opacity).
- **Opacity fades a drawn design evenly** on the overlay, with no shapes showing
  through each other.
- **Health-bar detection counted a death when you paused or switched windows**
  at low health. Another window in front of the game no longer counts, and the
  bar must really run out: a pause menu that hides, covers or darkens it doesn't
  count. A death that fades the screen to black still counts.

### Removed
- **The Ghost overlay design.** If you were using it, the overlay shows the Classic
  card until you pick another design in Settings → Overlay → Design.
- **The Glass and Clay themes.** If you were using one, the app shows Phantom Dark
  until you pick another theme in Settings → Appearance.

## [3.0.5] - 2026-12-20

### Fixed
- **A screen taught in Set Up Detection counts straight away.** It used to wait
  until the window was closed, and a death screen taught there from a file now
  turns detection on the same way the hotkey and Capture Screen do.
- **Boss victories are detected when watching a whole display or OBS.** A saved
  victory screen was only watched for in a game's own window, so console games
  and games watched on a display never marked a boss defeated.
- **A screenshot from another screen shape now counts deaths.** A death screen
  taught on a 16:9 screenshot missed every death on a 21:9 ultrawide (and the
  other way round). The app now keeps the screenshot's shape and also looks where
  games put the text on a wider or narrower screen. Teach older screens again to get it.
- **One death screen no longer counts twice.** A single odd frame on a long
  "Continue?" screen made it count again once the cooldown ended.
- **The text-colour check stays on for a tight selection.** When the death text
  filled most of the box you drew, the check quietly switched off.
- **A death screen taught from a screenshot now checks the text colour too.** The
  same text in another colour no longer counts: in Sekiro, the white 死 you can
  still resurrect from isn't counted, only the red one of a real death. Screens
  taught before this update still match by shape only: teach them again to get it.
- **One odd saved setting could stop Settings from opening.** Every setting now
  has one type, default and range: an unreadable value uses the default, and a
  number out of range is pulled back in.
- **Settings that were never saved now use one default everywhere.** Before,
  some places assumed a different default for the same setting after an Undo.
- **The phone remote could count deaths with the death counter switched off.**
  Its buttons now follow the same feature switches as the keys and controller.
- **A finished speedrun was lost when you continued an older attempt** from Run
  History before resetting. It's now saved first.
- **A number setting saved as "inf" stopped that window opening.** It now uses
  the default, like any other unreadable value.

### Security
- **Shared setup files no longer carry a log pattern.** A crafted one could
  freeze log detection for whoever imported it. After importing a log-based setup,
  type the death text in Set Up Detection.
- **A shared setup file or a damaged database can't break auto-detect.** Saved
  screens of sizes the app never makes are refused (they could stop detection for
  a game, make every frame ~25x slower or capture the whole screen), a damaged one
  is skipped instead of stopping the others, and broken health-bar values are ignored.
- **Updates are checked against GitHub's checksum** before they install, not only
  their size, and a download bigger than the release says is stopped at once.
- **The OBS page answers only OBS on this PC.** A website can no longer read your
  count through it by pointing its own name at your computer.
- **The phone remote drops connections that send nothing** after 5 seconds, and
  a malformed request no longer holds it up.

### Changed
- **Watching several parts of the screen costs less.** Each screen grab has a
  fixed cost, so areas are now grabbed together when that's quicker: the Souls
  preset takes about 16.5 ms a look instead of about 20 ms at 1440p.
- **Every count is saved faster.** The database now adds each change to a small
  log beside it instead of rewriting a journal: about 2 ms to under 0.1 ms per
  death on an SSD, and much less waiting on a hard drive.
- **About 11 MB less memory while watching at 1440p or 4K.** The last few
  seconds kept for Capture Screen are stored at about the detail a 1080p screen
  gives, as they already were at 1080p.
- **Screen detection rests while nothing is happening.** After 2 seconds with no
  death or victory screen in sight it looks 2.5 times a second instead of 5, and
  goes back to full speed the moment one appears: about a third less CPU during play.
- **Death-screen matching is 2-7x faster** (e.g. 1440p: 10 ms to 1 ms a frame
  during play, 26 ms to 4 ms on a death screen), and the health-bar check ~2.5x,
  with the same results. Captured screen areas are no longer re-ordered per pixel.
- **Lighter while you play.** The Timer page stops refreshing while the window
  is minimized or in the tray, and game artwork is kept at screen size (Steam's
  is 4K wide) for the selected game only, saving about 16 MB per game you open.
- **Smaller download:** unused icons and build-only images are no longer bundled.
- **About 4.5 MB smaller install.** The Statistics charts are now drawn by the app
  itself and follow your theme's colors, so the Qt Charts and OpenGL libraries
  are no longer bundled.
- **Faster, lighter start.** The image-math library now loads only when screen or
  save-file detection is used, so the app opens about 65 ms faster and uses about
  12 MB less memory if you count deaths by hand or from game logs.

## [3.0.1] - 2026-12-08

### Added
- **Near misses in the log.** When a screen comes close to your saved death screen
  but never matches, the log says how close it got (e.g. "reached 0.74, needs
  0.80"), so a missed death shows whether to teach again or lower the match level.
- **Screenshot teaching is easier to find.** The death-screen hints now say Capture
  Screen can also take a screenshot file or a pasted one, even with the game closed.

### Fixed
- **Death screens over a changing scene** (e.g. WUCHANG: Fallen Feathers, where the
  same red mark and "You Have Fallen" appear over a different place each time):
  screens are now compared in color, so colored death text stays readable over
  a gray or busy background. A screen taught before this update still works;
  teach it again for the full benefit.
- **The drawn overlay designs ignored Number size and Opacity.** Number size now
  sets a design's size, and Opacity fades the whole design.

## [3.0.0] - 2026-12-01

### New
- **Tamil:** Settings → General → Language. The menus, page titles,
  buttons, Settings, the Add a Game guide, statuses and tips are in Tamil from
  the next start (longer help texts stay in English for now). Uses Windows'
  own Tamil font; Tamil mode needs about 45 MB more memory for it.
- **Add a game, step by step:** one guide for every kind of game. Step 1 asks
  where you play it from: a Steam / Epic / GOG game (pick its .exe), a
  **Microsoft Store, Xbox app or Game Pass** game (start it, then click it in
  a list that finds it by itself, with the steps shown beside it), or an
  emulator, cloud game or console stream (the app watches the display).
  Step 2 asks **how you know you died**, with a clear choice for games
  **without a death screen**: the health bar, the game's log file, its own
  death count in the save file, or just a key. The Detection page has the same
  choice under **No Death Screen?**.
- **Two new themes, Synthwave and Bonfire:** hot pink and cyan neon over a
  deep purple night, and charred panels with ember gold over a warm glow.
  Download them in Settings → Appearance (about 28 KB each); uninstall any time.
- **Proof that auto-detect counted:** a sound and a red flash around the
  overlay when a death is counted by itself, so you know even in fullscreen.
  Both can be turned off on the Detection page.
- **Live match score and sensitivity:** the Detection page shows how alike the
  screen is to your saved death screen right now (*Live match: 62% · counts at
  80%*), with a slider per game. Missing deaths? Lower it a little; counting the
  wrong screens? Raise it.
- **Time played and deaths per hour** on the Stats page.
- **Microsoft Store and Game Pass games:** their folder can't be browsed, so
  start the game and use *A running game…* (add-game menu) or *Pick a Running
  Game…* (Detection page): the app takes the game's .exe from its window, and
  auto-detect follows it like any other game.
- **Two new overlay designs:** *HUD Panel* (an angular black-and-white game HUD
  with the skull in its own bracket) and *Ghost* (a cute ghost in purple flames,
  with a small skull beside the number). Both take your colors and font.

### Changed
- **Every click shows something:** a press that changes nothing says why, the
  big number lights up when it changes, keys pressed in a game flash the
  overlay, and switching games, pausing auto-detect, copying the phone link and
  choosing what the big number shows all confirm.
- **Safer resets:** Reset Session, Reset Total and Clear All Data name the
  action on their button with Cancel as the default, and the resets can be
  undone for 10 seconds.
- **One game picker** (top right, with *Add a game…*), and no number shown twice.
- A key another app holds is marked amber on its button.
- **Easier to use by keyboard and to read:** visible keyboard focus everywhere,
  clearer pressed and disabled states, stronger contrast in both themes (most in
  Light), and names for icon buttons and charts for screen readers.
- Consistent wording: one name for each thing, and no jargon.

### Fixed
- **Wrong game picture behind the counter:** a game with a short or unusual
  name (e.g. "mi") got the first Steam search result's banner (Microsoft
  Flight Simulator). Steam artwork is now used only when the name matches the
  game, and each profile keeps its own pictures (game numbers repeat between
  profiles, so one game could show another's).
- **−1 Death and the skull's "N more to…" line cut off** in narrower windows.
- **A profile named "Death Counter" shared the Default profile's auto-save**
  file, so each overwrote the other.
- Auto-detect looks up running programs a little more cheaply while it waits
  for the game.
- What's New showed the notes as one long paragraph.

## [2.20.0] - 2026-11-12

### New
- **Every game has its own profile.** The box at the top right is now the game
  you're playing (*GAME · Elden Ring*). Adding a game creates its profile and
  switches to it, loading a save does the same for its game, and launching a
  game switches to its profile by itself. Your keys, theme and overlay look are
  the same in every profile.
- On the first start after updating, games that shared a profile (and any in
  Default) move to their own profiles, with everything they have: deaths,
  bosses, sessions, death screens, speedrun splits and runs, the boss you had
  picked, and a run in progress. A backup is saved in Saved Progress first,
  and a game only leaves its old profile once the new one has every death.
- All profiles share one Saved Progress folder; saves made in a profile before
  are moved there (never over a file of the same name).
- Clear All Data saves a copy in Saved Progress first, so Load Progress can
  bring it back.
- **Notification bell** (top bar): what the app wanted to tell you, kept even
  when you were in the game. A red badge counts the new ones; each comes with
  a button that goes where it can be fixed (an update, a key another program
  took, auto-detect pausing, a failed save, a death key with no game...).
- **What's New** inside the app (menu, top right, or About): every version's
  changes. It opens by itself once after an update, showing what it brought.

### Fixed
- **Loading a save no longer doubles your deaths.** *Add Alongside* with a game
  you already have combines it: sessions, deaths, bosses, screens and runs that
  are already there are skipped.
- **Autosave keeps up.** The quick save no longer waits for a pause in deaths,
  Windows shutting down or logging off saves first, a save file held by
  OneDrive or an antivirus is written once it's free, and a failed save says so
  instead of showing an old time.
- **Auto-detect no longer stops for good** when Windows refuses a screen capture
  for a moment (lock screen, admin prompt, display change). It waits two
  seconds and carries on.
- **F9 / F10 / F11 with no game picked** now say the death wasn't counted and how
  to pick or add a game, instead of doing nothing.

### Changed
- The save-file death count is marked **Experimental**: some save formats can't
  be read yet.

## [2.19.0] - 2026-11-07

### New
- **Choose what to install:** everything, the death counter only, or the
  speedrun timer only. Change it later in Settings → General → Features.
- **Roll back to an earlier version** from the menu (top right, the three dots), if an update causes
  trouble. Your games, deaths and settings stay.
- **Overlay designs can be coloured:** accent, number and word colours and the
  font, for Kanji Seal, Neon Sign, Tombstone and Death Banner, on the overlay
  and the OBS page.
- **Black outline for overlay text** (the new default), so light text stays
  readable on bright scenes; the soft shadow is still a choice.
- **Keep counting in the background:** closing the window offers to keep F9 /
  F10, the overlay and auto-detect running in the tray.
- **Key check** in Settings → Controls: press a key anywhere, even in a game,
  and it shows when the app receives it. It also explains Fn on laptops.
- The Detection page names the next of three setup steps.

### Fixed
- **Death screens taught from an uploaded screenshot count again,** even when
  the screenshot is framed a little differently from the game (whole monitor,
  a title bar, another resolution).
- **F9 / F10 with the window closed, minimised or behind another app:** the keys
  are registered again after sleep, retried when Windows is slow to free them,
  and picked up as soon as another program that held them lets go.
- **Two monitors:** F8 (teach the death screen) watches the display the game is
  on.
- **The overlay and timer remember their place and size** between starts, even
  when a second monitor is off for a while.
- Save, Apply and Discard only light up once something changed.
- Labels no longer stay grey after a button becomes usable.

### Changed
- Clearer F9 / F10 / F11 key badges.
- The Controls page is laid out more cleanly.
- Lighter: drawn overlay designs are painted once per change, auto-detect holds
  one screen frame less, the controller check rests when no buttons are bound,
  and a tall death-text area costs about a fifth of what it did.

## [2.17.0] - 2026-11-06

### New
- **The game's own death count from its save file**, including deaths from
  before you installed DUDC and from earlier NG+ cycles (with a *this cycle
  only* option).
- **Exclusive-fullscreen games** can be watched on Windows (Desktop
  Duplication).
- **Overlay designs:** Kanji Seal, Neon Sign, Tombstone and Death Banner, with a
  skull that evolves as deaths pile up.
- **Setups Library:** ready-made auto-detect setups, shared between players.
- **Switch off features you don't use** (timer, stats, console, mini mode).
- Home as a bento grid; a friendlier first start with an add-game menu.

### Fixed
- The count looked reset right after an in-app update.
- About a third less memory.

## [2.16.0] - 2026-11-01

### New
- A guide with a live checklist, bug reports from inside the app, an OBS
  Browser Source page for the overlay, and ways to write the count
  (*DEATH - 12*, *12 DEATHS*...).

### Changed
- Settings polish and fixes from the bug sheet.

## [2.15.0] - 2026-10-31

### New
- Real Glass and Clay themes, and optional game artwork.

## [2.14.0] - 2026-10-31

### New
- More overlay options, and auto-detect without the game's .exe (watch a whole
  display).

## [2.13.0] - 2026-10-31

### New
- A Home dashboard, a Death Counter page, and Settings inside the main window.

## [2.12.0] - 2026-10-30

### New
- Continue past sessions and speedrun runs, and count deaths per run.

## [2.11.1] - 2026-10-30

### Fixed
- The count is kept after an update or restart.

## [2.11.0] - 2026-10-30

### New
- **macOS and Linux** versions.
- A friendly Home dashboard, the evolving skull, and a Quick Start guide.

## [2.9.0] - 2026-10-29

### New
- **Console players:** a phone remote, and watching a capture-card window or an
  OBS source.

## [2.8.2] - 2026-10-29

### Changed
- An update card in the sidebar; update checks survive GitHub's rate limit.

## [2.8.1] - 2026-10-28

### Fixed
- Settings freezing.

### Changed
- Faster detection and a smaller install.

## [2.8.0] - 2026-10-28

### New
- Run-only timer keys, a welcome guide, mini mode and one-click updates.

## [2.7.1] - 2026-10-28

### New
- Boss-kill detection: bosses are marked defeated, the next boss is picked, and
  the timer can split by itself.
- A new look: a dark gaming dashboard with sidebar pages.

### Fixed
- Crash recovery, backups, memory, and a case of lost data found in testing.

## [2.5.0] - 2026-10-28

### New
- Health-bar and log-file death detection.
- Fonts, background images and overlay styling.
- A speedrun timer: splits, personal bests, golds, deaths per run, game time,
  auto-pause, crash recovery, run history and records.

### Fixed
- Tray notifications crashing; counters, OBS capture and the graph.

## [2.0.0] - 2026-10-28

### New
- **Automatic death detection** from the screen, controller support, and the
  DUDC name.

[Unreleased]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v3.0.8...HEAD
[3.0.8]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v3.0.6...v3.0.8
[3.0.6]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v3.0.5...v3.0.6
[3.0.5]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v3.0.1...v3.0.5
[3.0.1]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.20.0...v3.0.0
[2.20.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.19.0...v2.20.0
[2.19.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.17.0...v2.19.0
[2.17.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.16.0...v2.17.0
[2.16.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.15.0...v2.16.0
[2.15.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.14.0...v2.15.0
[2.14.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.13.0...v2.14.0
[2.13.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.12.0...v2.13.0
[2.12.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.11.1...v2.12.0
[2.11.1]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.11.0...v2.11.1
[2.11.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.9.0...v2.11.0
[2.9.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.8.2...v2.9.0
[2.8.2]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.8.1...v2.8.2
[2.8.1]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.8.0...v2.8.1
[2.8.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.7.1...v2.8.0
[2.7.1]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.5.0...v2.7.1
[2.5.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v2.0.0...v2.5.0
[2.0.0]: https://github.com/Jvn1604/UniversalDeathCounter/compare/v1.5.0...v2.0.0
