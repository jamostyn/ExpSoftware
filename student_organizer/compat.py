"""Everything that differs between Windows, macOS and Linux lives here.

The rest of the app should never check ``sys.platform`` or call an
OS-specific API directly -- add a helper here instead.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# Keyboard: Ctrl on Windows/Linux, Command on a Mac.
MOD_KEY = "Command" if IS_MAC else "Control"
MOD_LABEL = "Cmd" if IS_MAC else "Ctrl"

# Back and Forward (navigation.py): Cmd+[ and Cmd+] on a Mac, Alt+Left and Alt+Right elsewhere.
BACK_FORWARD_KEYS = (("<Command-bracketleft>", "<Command-bracketright>") if IS_MAC
                     else ("<Alt-Left>", "<Alt-Right>"))

# Right-click: on a Mac the secondary button is Button-2, and Control-click
# is the one-button equivalent.
RIGHT_CLICK_EVENTS = ("<Button-2>", "<Control-Button-1>") if IS_MAC else ("<Button-3>",)

# Macs draw tabs and buttons with much wider frames than Windows, and a small Mac screen has no
# room for both sides of it (window_fit: a window is never wider than the screen).
# Around a tab's title (sides, top and bottom). 14 at the sides made a student's six titles, with
# their counts, wider than the room beside the student list on a 1024-pixel Mac screen.
TAB_TITLE_PADDING = (6, 6) if IS_MAC else (14, 6)
# Inside a tabbed area (left, top, right, bottom); None: the system's own. A Mac's own is 18 at the sides.
TABBED_AREA_PADDING = (10, 8, 10, 17) if IS_MAC else None
# Characters a small button (one letter or a short word) is made wider than its text; a Mac's frame
# already adds about 40 pixels.
SMALL_BUTTON_EXTRA = 0 if IS_MAC else 2

# Colours chosen to stay readable on both light and dark (macOS dark mode)
# window backgrounds.
MUTED = "#7a7a7a"
ACCENT = "#3b7dc4"
# Widgets that we give an explicit light background also need an explicit
# dark text colour, otherwise dark mode draws white-on-white.
TEXT_FG = "#111111"
TEXT_BG = "#ffffff"
TEXT_BG_READONLY = "#f7f7f7"
HEADING_BG = "#d5e2f0"      # behind a box's heading line (Notes tab): a light tint of ACCENT


# For subprocess: stops Windows flashing a black console window.
NO_CONSOLE = {"creationflags": 0x08000000} if IS_WIN else {}  # CREATE_NO_WINDOW


# For subprocess: a program that keeps running after the app that started it has quit.
DETACHED = ({"creationflags": 0x00000008 | 0x00000200}  # DETACHED_PROCESS | NEW_PROCESS_GROUP
            if IS_WIN else {"start_new_session": True})

IS_FROZEN = bool(getattr(sys, "frozen", False))  # running as a PyInstaller-built app


def wheel_units(event) -> int:
    """How many lines a mouse-wheel event scrolls: positive is down, negative up. Windows
    reports 120 per notch, a Mac reports small whole numbers (one per notch, more when spun)."""
    if IS_MAC:
        return -event.delta
    steps = max(1, abs(event.delta) // 120)
    return steps if event.delta < 0 else -steps


def resource_path(name: str) -> Path:
    """Locate bundled files both when run from source and from a PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / name


def app_location() -> Path | None:
    """What an update replaces: the ``.app`` folder on a Mac, the ``.exe`` on Windows.
    None when running from source."""
    if not IS_FROZEN:
        return None
    exe = Path(sys.executable).resolve()
    return exe.parents[2] if IS_MAC else exe


def app_executable(app: Path) -> Path:
    """The program inside an app as ``app_location()`` returns it. On a Mac that is the one the
    bundle's Info.plist names, falling back to the bundle's own name: an app updated from 0.3.0 or
    older is still called "Student Organizer.app" but holds a program called ExpSoftware."""
    if not IS_MAC:
        return app
    folder = app / "Contents" / "MacOS"
    try:
        import plistlib
        with open(app / "Contents" / "Info.plist", "rb") as handle:
            name = plistlib.load(handle)["CFBundleExecutable"]
        if isinstance(name, str) and name and "/" not in name and (folder / name).exists():
            return folder / name
    except (OSError, ValueError, KeyError):  # plistlib.InvalidFileException is a ValueError
        pass
    return folder / app.stem


def launch_app(app: Path) -> None:
    """Start an app (as ``app_location()`` returns it) so it outlives this program."""
    if IS_MAC:
        subprocess.Popen(["open", str(app)], stdin=subprocess.DEVNULL)  # noqa: S603, S607
    else:
        subprocess.Popen([str(app)], stdin=subprocess.DEVNULL, **DETACHED)  # noqa: S603


def unzip_app(archive: Path, folder: Path) -> None:
    """Unpack a downloaded app. A Mac's ``ditto`` keeps what a .app needs (run permission,
    links) which Python's zipfile drops."""
    if IS_MAC:
        subprocess.run(["ditto", "-x", "-k", str(archive), str(folder)], check=True,  # noqa: S603, S607
                       capture_output=True)
    else:
        import zipfile
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(folder)


def save_to_disk(path: Path) -> None:
    """Wait until a file (or a folder's list of files) is really on the disk, so a power cut can't
    take it back. A Mac needs its own call for that; Windows can't do it for a folder."""
    folder = path.is_dir()
    if folder and IS_WIN:
        return
    # O_BINARY: else Windows takes the file for a text, and cuts off a last byte 1A while opening it.
    handle = os.open(path, os.O_RDONLY if folder else os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        if IS_MAC:
            import fcntl
            try:
                fcntl.fcntl(handle, fcntl.F_FULLFSYNC)
                return
            except OSError:
                pass                    # a network or virtual drive without it
        os.fsync(handle)
    finally:
        os.close(handle)


def wait_for_exit(pid: int, timeout_s: float = 60) -> bool:
    """Wait until the program with this id has quit. -> False if it was still running."""
    deadline = time.monotonic() + timeout_s
    if IS_WIN:
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return True   # not running
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, int(timeout_s * 1000)) == 0
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        time.sleep(0.2)
    return False


def refresh_timezone() -> None:
    """Make Python notice that the computer's time zone changed while the app is open."""
    if IS_WIN:
        try:
            import ctypes
            ctypes.cdll.ucrtbase._tzset()
        except (OSError, AttributeError):
            pass  # noticed at the next start instead
    else:
        time.tzset()


def config_dir(app_name: str) -> Path:
    """Per-user settings folder for this app (created if missing)."""
    if IS_WIN:
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif IS_MAC:
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    folder = base / app_name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def open_path(path) -> None:
    """Open a file or folder with the system's default app (Explorer / Finder)."""
    path = str(path)
    if IS_WIN:
        os.startfile(path)  # noqa: S606
    elif IS_MAC:
        subprocess.Popen(["open", path])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", path])  # noqa: S603, S607


FILE_MANAGER = "Explorer" if IS_WIN else ("Finder" if IS_MAC else "file manager")

_family: str | None = None


def _font_family() -> str:
    global _family
    if _family is None:
        if IS_WIN:
            _family = "Segoe UI"
        else:
            try:  # use whatever the system's own UI font is
                from tkinter import font as tkfont
                _family = tkfont.nametofont("TkDefaultFont").actual("family")
            except Exception:
                _family = "Helvetica"
    return _family


def ui_font(size: int = 10, *style: str) -> tuple:
    """A font tuple sized for the platform.

    Sizes are written as they look on Windows (10 = normal text). macOS draws
    the same point size noticeably smaller and its normal UI text is 13pt, so
    sizes are shifted up there.
    """
    if IS_MAC:
        size += 3
    return (_font_family(), size, *style)


def enable_dpi_awareness() -> None:
    """Crisp text on high-DPI Windows screens; taskbar grouping. No-op elsewhere."""
    if not IS_WIN:
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        # An internal id, not shown anywhere. Keep it: changing it would split an existing
        # taskbar pin from the running app (two icons).
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "StudentOrganizer.App")
    except Exception:
        pass


def set_window_icon(root, assets_dir: Path) -> None:
    """Window/taskbar icon: .ico on Windows, .png elsewhere."""
    try:
        if IS_WIN:
            root.iconbitmap(default=str(assets_dir / "app.ico"))
        else:
            import tkinter as tk
            root._icon_image = tk.PhotoImage(file=str(assets_dir / "app.png"))
            root.iconphoto(True, root._icon_image)
    except Exception:
        pass  # a missing icon should never stop the app from opening


# -- formatted text on the clipboard --------------------------------------------
# Programs that copy formatted text also put an HTML version on the clipboard (Mac
# apps such as TextEdit put RTF instead, which macOS's own textutil turns into HTML).
# Tk itself only reads plain text, so each system needs its own way in.
CLIPBOARD_TIMEOUT_S = 3

# JavaScript for Automation, run by osascript: read HTML (or RTF) from a pasteboard.
# argv[0] names the pasteboard; '' means the normal clipboard (tests use their own).
_MAC_READ = """
ObjC.import('AppKit');
function run(argv) {
  var pb = argv[0] ? $.NSPasteboard.pasteboardWithName($(argv[0]))
                   : $.NSPasteboard.generalPasteboard;
  var h = pb.stringForType($('public.html'));
  if (!h.isNil()) return 'html:' + ObjC.unwrap(h);
  var r = pb.stringForType($('public.rtf'));
  if (!r.isNil()) return 'rtf:' + ObjC.unwrap(r);
  return '';
}
"""


def _mac_clipboard_html(pasteboard: str = "") -> str:
    out = subprocess.run(["osascript", "-l", "JavaScript", "-e", _MAC_READ, pasteboard],
                         capture_output=True, text=True, timeout=CLIPBOARD_TIMEOUT_S).stdout
    out = out.rstrip("\n")
    if out.startswith("html:"):
        return out[5:]
    if out.startswith("rtf:"):
        return subprocess.run(["textutil", "-stdin", "-format", "rtf", "-convert", "html",
                               "-stdout"], input=out[4:], capture_output=True, text=True,
                              timeout=CLIPBOARD_TIMEOUT_S).stdout
    return ""


def cf_html_document(data: bytes) -> str:
    """Windows' 'HTML Format' clipboard data -> the HTML page inside it. The data starts
    with a header such as 'StartHTML:0000000105' giving byte positions (not characters)."""
    head = data[:400].decode("ascii", errors="replace")
    start = _cf_offset(head, "StartHTML")
    end = _cf_offset(head, "EndHTML")
    if start is None or start < 0:
        start = _cf_offset(head, "StartFragment") or 0
    if end is None or end <= start or end > len(data):
        end = len(data)
    return data[start:end].decode("utf-8", errors="replace")


def _cf_offset(head: str, name: str) -> int | None:
    import re
    m = re.search(name + r":(-?\d+)", head)
    return int(m[1]) if m else None


def _win_clipboard_html() -> str:
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
    fmt = user32.RegisterClipboardFormatW("HTML Format")
    for _ in range(5):          # another program may have the clipboard open for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return ""
    try:
        handle = user32.GetClipboardData(fmt)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return ""
        try:
            data = ctypes.string_at(pointer, kernel32.GlobalSize(handle))
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
    return cf_html_document(data.rstrip(b"\0"))


def clipboard_html(widget) -> str:
    """The clipboard's formatted (HTML) version, or '' if it has none or can't be read."""
    try:
        if IS_MAC:
            return _mac_clipboard_html()
        if IS_WIN:
            return _win_clipboard_html()
        return widget.clipboard_get(type="text/html")
    except Exception:   # any failure here just means: paste the plain text instead
        return ""
