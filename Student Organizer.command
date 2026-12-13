#!/bin/bash
# The app used to be called Student Organizer. This file only passes on to ExpSoftware.command so
# an old alias, Dock stack entry or bookmark of this name keeps working. Safe to delete.
exec /bin/bash "$(dirname "$0")/ExpSoftware.command" "$@"
