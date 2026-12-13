# The app used to be called Student Organizer. This file only passes on to ExpSoftware.pyw so an
# old shortcut to it keeps working. Safe to delete.
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().with_name("ExpSoftware.pyw")), run_name="__main__")
