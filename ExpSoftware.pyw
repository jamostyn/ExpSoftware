# Double-click this file to start the app without a console window.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from student_organizer.app import main  # noqa: E402

main()
