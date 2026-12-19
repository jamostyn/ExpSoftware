"""The shared parts this app uses that load no tkinter and check no system: formatted text
(rich_text), tables and tables inside formatted text (rich_tables), wheel and trackpad scrolling (scroll). They live in ../workspace_shared/, a copy of code several apps share, kept up to date by the
workspace and shipped with the app. The formatted text box is rich_box.py (it loads tkinter);
the clipboard part works differently per system, so only compat.py loads it.

Loaded through use_part, so this app could replace one part with its own version in
student_organizer/overrides/<part>.py; it has none.
"""

from workspace_shared import use_part

PACKAGE = "student_organizer"

rich_text = use_part("rich_text", PACKAGE)   # formatted text as runs of tags; how it is stored
tables = use_part("tables", PACKAGE)         # one table model and its copy formats (tables.FORMATS)
rich_tables = use_part("rich_tables", PACKAGE)   # tables inside formatted text; copy flavours of runs
# Mouse wheel and Mac trackpad gestures (Tk 9 sends two-finger scrolling as <TouchpadScroll>) for every
# scrolling area; it loads no tkinter and tells the systems apart by Tk's windowing system.
# Every list, text box and scrolling area calls scroll.add(widget); no file binds the wheel itself.
scroll = use_part("scroll", PACKAGE)
