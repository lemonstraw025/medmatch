"""MedMatch — clinical trial matching.

This file is intentionally minimal. A package's __init__.py runs every time any
submodule is imported (e.g. `from medmatch import llm`), so it must NOT have
side effects. The previous version was a full search script that connected to
the database and called input() at import time, which made the package
unimportable. The maintained hybrid-search implementation lives in
`medmatch.hybrid_search` (soon to be refactored into a `search` package).
"""

__all__: list[str] = []
