---
name: python-style
description: Python project conventions — uv for environments and dependencies, ruff (with Google-style docstrings via pydocstyle "D" rules), pytest, and type hints everywhere. Use when creating, editing, or setting up tooling for a Python project.
---

# Python Style

- Use Google-style docstrings (`Args:`, `Returns:`, `Yields:`, `Raises:`, `Attributes:`) on every module, class, public function/method and `__init__`, so API docs can be auto-generated (mkdocstrings / Sphinx napoleon). Ruff's `D` rules enforce this.
- `uv` is the prefered method of managing python versions and dependencies. 
- `ruff` is the prefered linter. If this is missing ask if the user wants to add ruff as `dev` dependency and then run ruff checks at the end of a coding task. If an existing ruff config lacks the `D` rules, ask before adding them, since they may flag many existing docstrings. Configure ruff with these rules in the `pyproject.toml` file:
  ```toml
  [tool.ruff]
  line-length = 88

  [tool.ruff.lint]
  # The rule categories to enable.
  select = [
      "E",   # pycodestyle (catches formatting-adjacent errors)
      "F",   # Pyflakes (catches logical errors, like unused variables)
      "I",   # isort (automatically sorts your imports)
      "UP",  # pyupgrade (suggests modern syntax upgrades)
      "B",   # flake8-bugbear (catches common bugs and gotchas)
      "SIM", # flake8-simplify (suggests cleaner, more elegant code)
      "D",   # pydocstyle (docstrings, for generated API docs)
  ]

  [tool.ruff.lint.pydocstyle]
  convention = "google"

  [tool.ruff.lint.per-file-ignores]
  "tests/**" = ["D"]
  ```
- `pytest` is the prefered testing harness. If this is missing, ask the user if they want to add it as a `dev` dependency.
- Add type hints to all functions, methods, etc.