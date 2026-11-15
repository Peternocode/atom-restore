"""smartsnap: thin wrapper around btrbk for Bazzite (Fedora Atomic). See smartsnap-spec.md.

Standard library only. The portable part (spec D8: parsers, `list`, `restore path`) runs on Python 3.9;
reading config.toml needs 3.11 (tomllib). Module map and dependency rules: spec appendix E.10.
"""

__version__ = "0.1.0-m2"
