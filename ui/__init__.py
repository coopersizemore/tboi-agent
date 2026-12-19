"""Local web dashboard: launch the project's CLI commands, browse sessions,
replays, evals and training runs. Start it with `python -m ui`.

The dashboard runs the existing `python -m ...` commands as subprocesses; it
never reimplements them. The CLI stays the source of truth.
"""
