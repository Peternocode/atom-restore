# Contributing

Remarks, advice and pull requests are welcome.

- **Defects:** open an Issue. **Questions and ideas:** use Discussions.
- **A change of behaviour:** talk first, in an Issue or a Discussion. The decisions of this project are recorded in `spec/`
  and `spec/adr/`; a change that contradicts a recorded decision needs a new record, so it is cheaper to ask before you
  write the code. The maintainer takes the decisions.
- **Before you send a change:** `python3 -m unittest discover -s tests` (no root, no network). The property tests and the
  lint are described in the "Development" section of the README.
- **Code:** the program uses the standard library only; the layout rules are in `spec/notes/e10-code-layout.md`. The
  development tools may use the virtual environment.
- **Risk:** `restore system` and `disk enroll` change the machine they run on. Do not run them on a computer you use
  unless you understand the risk; try them in a virtual machine first (the README says how).
- **The rules of the work**, for people and for agents: `CLAUDE.md`.
- **Licence:** MIT. A change you send is under the same licence.
