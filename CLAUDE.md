# smartsnap: rules for every session

- Read `smartsnap-spec.md` in full first. It is the only source of decisions.
- `smart-snap-report.en.md` is a historical journal. If it disagrees with the spec, the spec is right.
- Current stage: see section 10 of the spec (start at 10.1, milestone M1, then in order).
- Do not use sudo on the host. Commands that need root are run by the user, who pastes the output.
- Details fixed during implementation (unit file text, JSON schemas, wording) are written back into the spec.
- Language: replies to the user in Russian; code, comments, configs, commands, files in English.
- Do not commit or push unless asked.

Run the unit tests (no root, standard library only):

    python3 -m unittest discover -s tests -v

Code layout and its rules: spec appendix E.10. Source in `src/smartsnap/`; `./smartsnap` runs it in place.
Build the single-file tool that gets installed (zipapp, reproducible):

    python3 tools/build.py        # -> build/smartsnap
