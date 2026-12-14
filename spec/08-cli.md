## 8. Command-line contract

```
atom-restore install [--enable-timers] [--keep-btrbk-timer] [--yes]
atom-restore disk enroll <device> [--name NAME] [--passphrase-file FILE] | disk adopt <device> [--passphrase-file FILE] | disk remove <name> | disk list
atom-restore exclude add <path> [--nocow] [--keep-old] [--yes] | exclude remove <path> | exclude list
atom-restore config list | config set <key> <value>
atom-restore capture
atom-restore savepoint create [<label>] | savepoint list | savepoint remove [<name>] [--confirm NAME]
atom-restore send [--if-connected]
atom-restore check
atom-restore status [--json]
atom-restore differences [--json]
atom-restore list [--backup-root DIR] [--json]
atom-restore restore path <path> [--date D] [--from local|target] [--to DIR] [--backup-root DIR]
atom-restore restore system [--backup-root DIR] [--device DEV] [--passphrase-file FILE] [--reboot] [--no-reboot] [--abandon] [--date D] [--identity backup|new] [--etc-take PATH]... [--etc-keep PATH]... [--var-keep PATH]... [--flatpak-skip APP]... [--dry-run]
atom-restore help [<command>...]
```

`disk adopt` registers an already formatted atom-restore disk on a new installation (step C4).

`config set` changes one setting of `mirror` or `check` (5.1) and applies it at once: the value is checked with the whole configuration, `config.json` written, the generated files whose text changes written again (`btrbk.conf`, the send timer), systemd reloaded and an enabled timer restarted, as the `*ctl` tools of systemd do (ADR-0083). `config list` shows every setting with its value, marked where it is the default, and what the other commands record; it reads only a file anyone may read (profile views, E.4). It is `config list` and not a bare `config`, which ADR-0083 named, so that `config` is a group like `disk` and `exclude` (above).

`differences` prints what a restore from the last backup does not bring back, and why: the list of differences that the last capture wrote (`differences.json`, E.23), grouped, with the sizes `send` measured; `--json` prints the file itself. The same list, without the reasons, is in README.txt on the disk (E.22) and in the plan of `install` (E.11).

**Help** (decided 2026-11-24, user; checked against clig.dev, the GNU standards, git, gh and cargo). `atom-restore help`, `atom-restore --help` and `-h` print the same overview; `atom-restore` without a command prints it to stderr and exits 2. The overview lists the commands by task, each with its one line: **set up** (`install`, `disk`, `exclude`, `config`), **back up** (`send`, `savepoint`), **inspect** (`check`, `status`, `differences`, `list`), **restore** (`restore path`, `restore system`); then the global options, examples and "Run 'atom-restore help COMMAND'". `capture` is not listed (`send` and `savepoint create` run it), nor the hidden `notify`. `atom-restore help <command>...` is `atom-restore <command>... --help`: a description, every argument and option explained, and examples.

- The text of the help lives in one place, the parser in `cli.py`; this section is the contract (the commands, arguments and options above, checked by `test_spec`), and the help is not copied here or into the notes.
- A group without an action (`atom-restore savepoint`, `disk`, `exclude`, `config`, `restore`) prints its help, the same text as `atom-restore help savepoint` (its actions, each with its one line, and "Run 'atom-restore help savepoint ACTION'"), to stderr and exits 2, as `atom-restore` without a command does (clig.dev: concise help when a command that needs arguments gets none). `help` in the place of an action (`atom-restore savepoint help`) is not a third form of help: it is a usage error that names `atom-restore help savepoint` (clig.dev lists `app help sub` and `app sub --help`, not `app sub help`; decided 2026-11-24, user).
- A usage error is shown with the usage of the command it is in (`atom-restore savepoint remove: error: …`), not of `atom-restore`.
- Where the person named something that does not fit, the message says what to type, with the command at the end, and runs nothing it guessed (clig.dev: suggest, do not assume, above all for a change). `savepoint remove` is the case worked out (5.9). A command that the person is told to run is written as they must type it: with `sudo` where it needs root (every command but `list`, `restore path`, `savepoint list` and `help`; decided 2026-11-24, user, after `run \`atom-restore send\`` was refused without it). `test_cli` checks the messages that say "run", "with" or "consider".
- It is written for the person, who has no spec: no section numbers ("(7.6)", "(E.21)", step names such as "B9").
- A step whose length grows with the person's data or the network (a walk of `home` or `var`, a copy, a size, the manifest of `home`, a download of the image) is never silent (decided 2026-12-08, user, ADR-0115, after `restore system --dry-run` showed nothing for minutes): on a terminal, after a second, one line on stderr with the step, its count and its time, rewritten each second and cleared at the end; on a terminal or not, a step of a second or more ends with one line on stdout. The transfers of `btrfs receive` show bytes and rate (ADR-0093). The mechanism is `activity` (E.10).
- Names and text say the task, never a period or value that the configuration can change ("daily", "hourly"); where a value matters the text names the setting (`max_backup_age_days`), or the program prints the value it uses. The same holds for messages and unit descriptions (decided 2026-11-24, user). `test_cli` checks the three.

**How a command asks: the template of choices** (decided 2026-11-22, user; checked against clig.dev, GNU conventions and the installers apt, dnf, pacman, Anaconda, Calamares). Where a command offers a list of reversible choices, it shows them as one numbered table with a default for every item, and the default is what the command is run for. Then:

- `Take these? [Y/n]`: Enter or `y` accepts the whole template; `n` lets the user change it.
- Changing: the user types the numbers of the items to toggle (`2 5`); the table is shown again with the change; an empty line ends. Then the final plan and `Apply? [y/n/q]`, where `n` returns to the table and `q` stops without a change (exit 4).
- An answer that is not one of those offered repeats the question; it is never read as yes or no. Ctrl-C at any question stops without a change (exit 4): nothing is changed before the final confirmation.
- Every answer can be given in advance by a repeatable flag (below). A command that can be resumed (`restore system`, 7.2) keeps the answers in its state: a later run applies them without asking them again, but shows the resulting plan and asks `Apply?` once more.
- Without a terminal on stdin nothing is asked and the answer is no (exit 4), and the message names the flags. The questions and messages go to stderr, the plan to stdout, so `--dry-run` output can be redirected.
- `--dry-run` prints the template with the defaults and the flags applied, and asks nothing.
- Not a template: an irreversible step is confirmed on its own by typing text (`disk enroll`, 5.2; `savepoint remove`, 5.9, whose `--confirm NAME` answers it in advance by naming the savepoint again, as clig.dev advises for scripts), and a single warning stays one question (`exclude add` on a Steam directory, 5.7; `disk adopt` and `disk remove`, which the passphrase of the disk undoes, 5.2, ADR-0141).
- `restore system` takes exactly one of `--backup-root` (a disk opened by hand) and `--device` (the tool opens it, E.21), or `--abandon` alone (exit 2 otherwise); `--passphrase-file` only with `--device`. `--abandon` (ADR-0119) needs no disk and no passphrase: it says what the recorded steps changed and how to take it back, asks once, removes the continuation and moves the record of the restore aside; it refuses (exit 3) while an exchange of `home` or `var` is begun and not finished. After the one `Apply?` (ADR-0132) the reboots of A6 and B9 follow by themselves; `--no-reboot` stops there and says when to reboot, `--reboot` is the default and stays for scripts.
- `restore system` deliberately has no `--yes`: it runs once, with reboots, by a person at the console; the VM tests give it a pseudo-terminal (`vmtests/scenario.py`).

`install` uses the template for its two choices (5.2 steps 5 and 6, decided 2026-11-23, user): disable an enabled `btrbk.timer` (default yes; `--keep-btrbk-timer` presets no) and enable the timers that are not enabled (default as `--enable-timers` says). It is asked before anything is written; with nothing to choose (no old timer, the timers enabled) nothing is asked. `--yes` takes the template as the defaults and the flags make it, without asking.

`restore system` asks what the restore is once, at the start (`restore or copy? [r/c]`, 7.4, ADR-0132; a hint from the hardware is shown, there is no default), and, after its `Apply?`, prints the table of `/etc` (B6) and of the Flatpaks (C2) with the defaults and asks nothing: to change one, stop and run the same command with the flags (ADR-0132, 9d); `--identity backup|new` answers the first in advance, and it is then not asked. `--etc-take` and `--etc-keep PATH` preset one file of the `/etc` plan (7.6, path relative to `/etc`); `--var-keep PATH` keeps this system's version of one path of `var` (7.5, path relative to `/var`), where the backup's would come. `keep` means the same in both: the new system's version stays. `--flatpak-skip APP` presets one item of the C2 list (7.7): every installable Flatpak of the backup that this system lacks is installed by default, and this one is not; a skipped one is taken back by running without the flag.

`send --if-connected` is what the timer runs (5.5): no enrolled disk connected is success, not exit 3. `snapshot` and `space` were removed with D9: a snapshot is taken by `send` or by `savepoint create`, and there is no history budget to analyse.

Exit codes: `0` success; `1` operation failed; `2` usage error; `3` precondition not met (unsupported layout, not root, disk absent); `4` user declined a confirmation; `5` verification after a step failed, system left in the documented intermediate state.

Sizes and tables (ADR-0069): a size is written in powers of 1024 with the IEC names, in the largest unit where it is at least 1, with one decimal below 10 and none from 10 on (`144 KiB`, `1.5 GiB`, `932 GiB`), rounded to the nearest; a limit of the configuration keeps its own unit. A table has columns as wide as their content, two spaces apart, sizes and counts aligned to the right. Both are `text` (E.10).

Implementation constraints:

- Delivered as one executable file, standard library only (the terms for a dependency packed into it are in 4.3), Python 3.9 or newer (the image has 3.14 [host]; older systems matter for `list` and `restore path`). The source is a package in `src/smartsnap/`; the delivered file is a zipapp built from it by `tools/build.py` (decided 2026-11-15, see E.10).
- All external commands go through one runner that logs the command line, supports dry-run, and never uses a shell.
- No command besides `disk enroll` can format anything; no command deletes a subvolume, with one exception: `savepoint remove` deletes the savepoint it names, after a confirmation (5.9, Q19). The other deletions are those of btrbk's retention inside `send` (5.3). Which modules may build these commands is the table of owners in E.10, which `test_architecture` enforces.

---

