# atom-restore

Back up and restore the working state of a Bazzite system (your data, `/etc`, the applications) on top of
[btrbk](https://github.com/digint/btrbk). Written for the Fedora Atomic Desktops, Bazzite first; one file of Python,
standard library only.

- **Backup:** when an encrypted backup disk is plugged in, the tool takes a snapshot and sends it to the disk (a mirror,
  not an archive). Named savepoints are kept until you remove them.
- **Restore:** `restore path` brings back one file or directory. `restore system` puts a whole backup onto a freshly
  installed system: `home`, `var`, `/etc`, the accounts, the kernel arguments and the Flatpaks, in phases with a reboot
  between them.

The project is not released. Read what a command does before you run it:

    ./atom-restore --help
    ./atom-restore help restore

## Try it in a VM first

`restore system` replaces `home` and `var` of the machine it runs on (the old ones are kept beside, and the way back is
printed), reboots it and changes its boot entries. `disk enroll` formats a disk. **Do not run them on a computer you
use unless you understand the risk.** The development tools run them in a virtual machine for this reason; the unit tests run them against doubles.

`--dry-run` shows the plan of a command and changes nothing, by design (spec E.4); the commands that change the system
need root and refuse to run without it. `help` and `list` run without root.

## Development

The program needs only Python 3 (standard library). Everything below is for working on it; none of it is needed to
install or run the tool, and none of it depends on one person's machine: the places are set by arguments or variables.

    python3 -m unittest discover -s tests          # the unit tests, no root, no network
    python3 tools/build.py                         # the single file that gets installed: build/atom-restore

The checks that run before every commit (`git config core.hooksPath tools/hooks`, once per clone) need a virtual
environment with the development tools, made once with the network:

    python3 -m venv ~/.venvs/smartsnap-dev
    ~/.venvs/smartsnap-dev/bin/pip install --group dev       # the list is in pyproject.toml
    tools/lint.sh                                            # DEV_VENV=DIR uses another place for the venv
    ~/.venvs/smartsnap-dev/bin/python -m unittest discover -s tests/prop -t tests

The tests of level 2 run the whole program in a virtual machine (QEMU in a rootless podman container; the host needs
podman, ssh and `/dev/kvm`, no root). They take from 10 to 40 minutes and write several GB to the disk of the VM
directory, which is `$VMTEST_DIR` (default `~/VMs/smartsnap`). A base image of the system under test is made once from an
installer ISO of it, which you download yourself:

    python3 tools/vm.py fetch                                # what the tests take from outside, once
    python3 tools/vm.py install --iso PATH/TO/bazzite.iso    # the base image, once
    python3 -m unittest discover -s vmtests -v

How the base image is made and what each VM test shows are in `spec/notes/e19-vm-harness.md` and
`spec/notes/e20-vm-scenarios.md`.

## About and contributions

Started by Peternocode and built together with an AI agent (Claude): the agent writes the code, the author decides, and
every decision is recorded in `spec/adr/`. It is not finished, and there is no release.

I would be glad if people who know this ground better (btrfs, ostree, the Fedora Atomic Desktops) took it further,
forked it, or told me where it is wrong. Take what is useful. You do not have to ask, but I would be glad to hear about
it: a short note in Discussions is enough. Defects go to Issues, questions and ideas to Discussions, changes to pull
requests (see `CONTRIBUTING.md`). The licence is MIT.

## Where the decisions are

The specification is the directory `spec/`: start with `spec/README.md`. Why something is the way it is, and who decided,
is in `spec/DECISIONS.md` and `spec/adr/`. The rules for working on the code are in `CLAUDE.md`.
