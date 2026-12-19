# Focus.exe

A polished, offline-first Pomodoro timer and focus tracker for the desktop, built with
Python and PySide6 (Qt 6). Linux first (developed on Arch Linux with KDE Plasma), and it
also runs on Windows.

- **Accurate timer.** The countdown comes from the system clock, not from counting ticks.
  It stays exact while the window is minimised, hidden in the tray, or the laptop is
  suspended.
- **Everything stays local.** Sessions, settings, statistics and achievements are stored
  in SQLite on your machine. Nothing is sent anywhere.
- **Your sessions are not lost.** Completed sessions are committed immediately. If the app
  crashes or is killed, it offers to resume the session on the next start.

## Features

| Area | What you get |
| --- | --- |
| Timer | 25 / 5 / 15 minute defaults; configurable durations and long-break cadence; start, pause, resume, reset, skip; automatic transitions; optional auto-start of breaks and focus sessions; animated progress ring with cycle dots |
| Focus sessions | Task name with auto-complete from earlier tasks, optional notes, daily goal with live progress |
| Statistics | Total focus time, completed sessions, average session, today / week / month, current and longest streak; daily, weekly and monthly bar charts, an 18-week activity heatmap, a time-of-day chart, top tasks |
| History | Date, start and finish time, duration, type, task, status; full-text search; filters by type, status and date range; CSV export |
| Achievements | 21 badges (streaks, totals, deep-work days, early bird, night owl and more), with progress bars for locked badges |
| Customisation | Durations, cadence, daily goal, dark/light theme, 9 accent presets plus a custom colour picker, 4 synthesised sounds with volume, notification toggle, auto-start options |
| Desktop | System tray with a live progress icon and quick controls, close to tray, mini timer window, always-on-top, keyboard shortcuts, launch at login, start minimised |
| Idle detection | Pauses focus when you are away and does not count the idle minutes. Optionally resumes when you come back |
| Motivation | A new motivational message every day |

### Keyboard shortcuts

| Key | Action |
| --- | --- |
| `Space` | Start / pause / resume |
| `Ctrl+R` | Reset the current session |
| `Ctrl+N` | Skip to the next session |
| `Ctrl+M` | Toggle the mini timer |
| `Ctrl+T` | Toggle always on top |
| `Ctrl+L` | Edit the current task |
| `Ctrl+1` to `Ctrl+5` | Timer, Statistics, History, Achievements, Settings |
| `Ctrl+W` | Hide to tray |
| `Ctrl+Q` | Quit |
| `F1` | Show all shortcuts |

Middle-clicking the tray icon starts or pauses the timer.

## Installation

### Arch Linux

```bash
sudo pacman -S --needed python git libnotify xcb-util-cursor
git clone https://github.com/r00tbl4ck/focus-exe.git
cd focus-exe
./scripts/install.sh
```

The installer works per user and never uses `sudo`. It:

1. checks for Python 3.12 or newer,
2. creates a virtual environment in `.venv/` and installs PySide6 into it,
3. adds a **Focus.exe** entry to your application menu, installs the icon, and creates a
   `focus-exe` command in `~/.local/bin`.

To start it, use the application menu, run `focus-exe`, or run `./focus.sh` from the checkout.

The optional system packages:

- `libnotify` provides `notify-send`, used for desktop notifications. Without it, Focus.exe
  falls back to `gdbus` (from glib2) or to tray balloon messages.
- `xcb-util-cursor` is required by Qt's X11/XWayland backend (see
  [Wayland notes](#wayland-notes)).

To uninstall:

```bash
./scripts/install.sh --uninstall           # keeps your session data
./scripts/install.sh --uninstall --purge   # also deletes your data
```

### Other Linux distributions

Install Python 3.12 or newer and `libnotify` (for example
`sudo apt install python3 python3-venv libnotify-bin libxcb-cursor0` on Debian/Ubuntu), then
run `./scripts/install.sh`.

### Windows

1. Install Python 3.12 or newer from [python.org](https://www.python.org/downloads/windows/).
   Tick *Add python.exe to PATH* during setup.
2. Download or clone this repository.
3. Double-click **`focus.bat`**. The first run creates `.venv\` and installs PySide6. Later
   runs start the app straight away, without a console window.

You can also do it manually from PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw focus.py
```

On Windows, notifications appear as tray toasts, and *Launch at login* adds an entry under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.

### Running from source (any platform)

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python focus.py            # or: .venv/bin/python -m focus_exe
```

Command-line options: `--minimized` (start in the tray), `--mini` (start in mini timer
mode), `--data-dir PATH` (use another data directory, which allows a portable install),
`--debug`, and `--version`.

## Building a standalone executable

PyInstaller builds a self-contained folder that does not need Python installed.

**Linux:**

```bash
./scripts/build.sh
# -> dist/focus-exe/focus-exe  and  dist/focus-exe-<version>-linux-x86_64.tar.gz
```

**Windows** (run from the repository folder):

```bat
scripts\build_windows.bat
rem -> dist\focus-exe\focus-exe.exe
```

Both scripts install the dev requirements, run the test suite, and then call
`pyinstaller focus-exe.spec`. The spec bundles the `assets/` folder and leaves out Qt
modules the app does not use. The Linux bundle is about 250 MB unpacked, most of it Qt
and the FFmpeg libraries QtMultimedia uses for sound. For a single-file executable, run
`pyinstaller --onefile --windowed --add-data "assets:assets" --name focus-exe focus.py`
(on Windows, use `assets;assets`). A single-file build starts more slowly because it
unpacks itself on every launch.

## Where your data lives

| Platform | Location |
| --- | --- |
| Linux | `$XDG_DATA_HOME/focus-exe/` (usually `~/.local/share/focus-exe/`) |
| Windows | `%APPDATA%\Focus.exe\` |

- `focus.db` is the SQLite database: sessions, daily statistics, settings, achievements
  and app state.
- `focus.log` is a rotating log file, the first place to look when something goes wrong.
- `pending_sessions.json` only exists if a session could not be written, for example
  because the disk was full. It is imported automatically on the next start.

You can set the `FOCUS_EXE_DATA_DIR` environment variable to use another location.

## Reliability

- **Clock-based timing.** On Linux the countdown uses `CLOCK_BOOTTIME`, which keeps
  counting during suspend and ignores wall-clock changes (NTP, DST, manual changes). On
  Windows it uses `time.monotonic()`. A precise single-shot timer fires at the deadline. The
  display refresh drops from 10 Hz to 1 Hz while no window is visible, so a hidden app uses
  almost no CPU.
- **One timer only.** A single-instance lock (a local socket) stops a second copy from
  starting: launching again brings the existing window to the front. Inside the app there
  is exactly one timer engine, and *start* does nothing while it is already running.
- **Crash recovery.** While a session runs, its state is saved every 10 seconds and on
  every start, pause and resume. After a crash, kill or power loss, Focus.exe asks on the
  next start whether to **resume** the session or **save it as interrupted**.
- **Clean shutdown.** Quitting, `SIGTERM`/`SIGINT`, or logging out while a focus session
  runs records it as *interrupted* (if it lasted at least a minute).
- **Database safety.** The database uses WAL journaling and one transaction per session.
  Schema `CHECK` constraints reject invalid data. A file that cannot be read is moved
  aside as `focus.db.corrupt-<timestamp>`, a fresh database is created, and the UI tells
  you what happened.
- **Settings validation.** Every stored value is validated and clamped, so a bad value
  falls back to its default and never crashes the app.

### What counts in statistics

Only **completed focus sessions** count towards focus time, session counts, goals, streaks
and achievements. Skipped and interrupted sessions still appear in the history. A streak
is a run of consecutive days with at least one completed focus session. Today's streak
stays alive until midnight even if you have not focused yet today.

### Wayland notes

Wayland deliberately does not let applications keep a window above other windows or
choose where a window appears. Always-on-top mode and the mini timer need both. With the
default **Display backend: Automatic** setting, Focus.exe on a Wayland session runs
through **XWayland**, where both features work. If XWayland is not available, Qt falls back
to native Wayland automatically. You can force native Wayland in *Settings → Window &
system* (this takes effect after a restart). In native Wayland mode the always-on-top
toggle is disabled and explains why.

Wayland also has no global "idle time" query. On KDE Plasma, Sway, Hyprland and other
compositors that support the `ext-idle-notify-v1` protocol, Focus.exe asks the compositor
directly (`focus_exe/idle/wayland.py`, which uses only `libwayland-client`). On GNOME it
uses Mutter's IdleMonitor D-Bus API. On X11 it uses the XScreenSaver extension, and on
Windows `GetLastInputInfo`. If no source is available, the Settings page says so and
disables the option.

## Project structure

```
focus_exe/
├── main.py                 entry point: arguments, logging, platform choice, start-up, recovery prompt
├── paths.py                data, cache and log locations
├── core/
│   ├── models.py           Phase, TimerState, SessionRecord, Durations, ...
│   ├── timer_core.py       pure-Python Pomodoro state machine (clock-injected, fully tested)
│   ├── timer_engine.py     Qt wrapper: deadline + display timers, signals
│   ├── controller.py       glue between timer, database, services and UI
│   ├── settings.py         settings schema, defaults and validation
│   ├── statistics.py       summaries, series, streaks, formatting
│   ├── achievements.py     badge definitions and evaluation
│   ├── motivation.py       daily messages
│   └── autostart.py        launch at login (XDG autostart / Windows Run key)
├── data/database.py        SQLite schema, migrations, queries, journaling, recovery
├── idle/                   idle detection (Wayland, X11, GNOME, Windows)
├── services/               notifications, synthesised sounds, single-instance lock
└── ui/
    ├── theme.py            palettes, accent colour, Qt style sheet
    ├── icons.py            original SVG line icon set + app icon
    ├── main_window.py      sidebar, pages, shortcuts, tray/mini coordination
    ├── mini_timer.py       frameless always-on-top mini window
    ├── tray.py             tray icon with live progress ring
    ├── shortcuts.py        shortcut table
    ├── pages/              timer, statistics, history, achievements, settings
    └── widgets/            progress ring, charts, toggle switch, segmented control, cards, toasts
tests/                      pytest suite: timer logic, engine, database, statistics, controller, UI smoke test
scripts/                    install.sh, build.sh, build_windows.bat, make_ico.py
```

## Development

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest          # 59 tests; Qt tests run headless (QT_QPA_PLATFORM=offscreen)
.venv/bin/ruff check focus_exe tests
```

The timer logic in `TimerCore` takes an injectable clock, so tests can simulate hours of
use, irregular polling, suspend/resume and crashes instantly.

## License

MIT. See [LICENSE](LICENSE).
