import unittest

import helpers
from helpers import FakeRunner, fixture
from smartsnap import config, errors, preflight

GOOD_FINDMNT = '{"filesystems":[{"target":"/var/mnt/btr_pool","source":"/dev/x","fstype":"btrfs","options":"rw,subvolid=5,subvol=/"}]}'


def good_rules():
    return [
        (["btrfs", "subvolume", "list"], 0, fixture("btrfs-subvolume-list.txt"), ""),
        (["findmnt"], 0, GOOD_FINDMNT, ""),
        (["btrbk", "--version"], 0, "btrbk command line client, version 0.32.7\n", ""),
        (["rpm-ostree", "status", "--json"], 0, fixture("rpm-ostree-status.json"), ""),
    ]


class PreflightTests(helpers.World):
    def ctx(self, runner, euid=0, ostree=True, fstab=None):
        if ostree:
            self.put("/run/ostree-booted")
        self.put("/etc/fstab", fixture("fstab") if fstab is None else fstab)
        return self.make_ctx(runner, config.Config(), euid=euid)

    def failures(self, ctx):
        return [r.name for r in preflight.run_preflight(ctx) if not r.ok]

    def test_all_good(self):
        ctx = self.ctx(FakeRunner(good_rules()))
        self.assertEqual(self.failures(ctx), [])
        preflight.require_preflight(ctx)

    def test_a_fresh_kinoite_has_the_layout_and_is_refused_for_its_ostree_branch(self):
        """M9: the installer of Fedora Kinoite 44 makes the same top-level subvolumes (in another order) and mounts
        them by name, so the checks of 2.3 that read the layout pass there too. Q26 (a): it boots an ostree branch,
        not a container image, and that is refused here, at `install`, naming the branch."""
        rules = ([(["btrfs", "subvolume", "list"], 0, fixture("kinoite-btrfs-subvolume-list.txt"), "")]
                 + good_rules()[1:3] + [(["rpm-ostree", "status", "--json"], 0, fixture("kinoite-rpm-ostree-status.json"), "")])
        ctx = self.ctx(FakeRunner(rules), fstab=fixture("kinoite-fstab"))
        self.assertEqual(self.failures(ctx), ["booted from a container image"])
        with self.assertRaisesRegex(errors.PreconditionError, r"ostree branch fedora:fedora/44/x86_64/kinoite"):
            preflight.require_preflight(ctx)

    def test_the_image_check_names_the_booted_image(self):
        image = [r for r in preflight.run_preflight(self.ctx(FakeRunner(good_rules()))) if r.name.startswith("booted")]
        self.assertEqual(image[0].detail, "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable")

    def test_rpm_ostree_that_fails_fails_the_check(self):
        rules = good_rules()[:3] + [(["rpm-ostree", "status", "--json"], 1, "", "error: daemon not running\n")]
        self.assertIn("booted from a container image", self.failures(self.ctx(FakeRunner(rules))))

    def test_a_bazzite_image_and_its_variants_are_flagships(self):
        """ADR-0037: the variants of an image are `<image>-<variant>`; a name that only starts the same is not one."""
        for image in ("ghcr.io/ublue-os/bazzite", "ghcr.io/ublue-os/bazzite-nvidia-open", "ghcr.io/ublue-os/bazzite-deck-gnome"):
            self.assertTrue(preflight.is_flagship(image), image)
        for image in ("ghcr.io/ublue-os/aurora", "ghcr.io/ublue-os/bazzitex", "ghcr.io/someone/bazzite",
                      "quay.io/fedora-ostree-desktops/kinoite"):
            self.assertFalse(preflight.is_flagship(image), image)

    def test_the_recorded_bazzite_has_no_warning(self):
        self.assertIsNone(preflight.untested_image_warning(self.ctx(FakeRunner(good_rules()))))

    def test_another_image_passes_the_checks_with_a_warning_that_names_it(self):
        """ADR-0037: an image that is not a flagship is used, not refused (Aurora, synthetic from the recording)."""
        aurora = fixture("rpm-ostree-status.json").replace("ublue-os/bazzite-nvidia-open:stable", "ublue-os/aurora:stable")
        ctx = self.ctx(FakeRunner(good_rules()[:3] + [(["rpm-ostree", "status", "--json"], 0, aurora, "")]))
        self.assertEqual(self.failures(ctx), [])
        warning = preflight.untested_image_warning(ctx)
        self.assertIn("the image ghcr.io/ublue-os/aurora, which atom-restore is not tested on (it is tested on Bazzite)",
                      warning)

    def test_a_system_from_an_ostree_branch_keeps_the_refusal_and_gets_no_warning(self):
        """Q26 (a): the branch is refused by the check of 2.3; the warning does not say it a second time."""
        ctx = self.ctx(FakeRunner(good_rules()[:3] + [(["rpm-ostree", "status", "--json"], 0,
                                                        fixture("kinoite-rpm-ostree-status.json"), "")]))
        self.assertIn("booted from a container image", self.failures(ctx))
        self.assertIsNone(preflight.untested_image_warning(ctx))

    def test_a_status_that_fails_gives_no_warning(self):
        rules = good_rules()[:3] + [(["rpm-ostree", "status", "--json"], 1, "", "error: daemon not running\n")]
        self.assertIsNone(preflight.untested_image_warning(self.ctx(FakeRunner(rules))))

    def test_not_root_does_not_run_btrfs(self):
        r = FakeRunner(good_rules())
        ctx = self.ctx(r, euid=1000)
        fails = self.failures(ctx)
        self.assertEqual(len(fails), 2)  # root, and layout which needs root
        self.assertFalse([c for c, _ in r.calls if c[:2] == ["btrfs", "subvolume"]])
        with self.assertRaises(errors.PreconditionError) as cm:
            preflight.require_preflight(ctx)
        self.assertEqual(cm.exception.exit_code, 3)

    def test_not_ostree(self):
        self.assertIn("ostree/bootc system", self.failures(self.ctx(FakeRunner(good_rules()), ostree=False)))

    def test_missing_top_level_subvolume(self):
        listing = "ID 256 gen 1 top level 5 path root\nID 257 gen 1 top level 5 path home\n"
        rules = [(["btrfs", "subvolume", "list"], 0, listing, "")] + good_rules()[1:]
        fails = self.failures(self.ctx(FakeRunner(rules)))
        self.assertEqual(len(fails), 1)
        self.assertTrue(fails[0].startswith("btrfs top-level"))

    def test_nested_does_not_count_as_top_level(self):
        text = "ID 256 gen 1 top level 5 path root\nID 257 gen 1 top level 5 path home\nID 9 gen 1 top level 257 path home/var\n"
        rules = [(["btrfs", "subvolume", "list"], 0, text, "")] + good_rules()[1:]
        self.assertEqual(len(self.failures(self.ctx(FakeRunner(rules)))), 1)

    def test_fstab_without_subvol_lines(self):
        ctx = self.ctx(FakeRunner(good_rules()), fstab="UUID=a / btrfs defaults 0 0\n")
        self.assertIn("fstab mounts subvolumes by name", self.failures(ctx))

    def test_pool_not_mounted(self):
        rules = good_rules()
        rules[1] = (["findmnt"], 1, "", "")
        self.assertEqual(len(self.failures(self.ctx(FakeRunner(rules)))), 1)

    def test_pool_mounted_but_not_top_level(self):
        rules = good_rules()
        rules[1] = (["findmnt"], 0, GOOD_FINDMNT.replace("subvolid=5", "subvolid=257"), "")
        self.assertEqual(len(self.failures(self.ctx(FakeRunner(rules)))), 1)

    def test_btrbk_too_old(self):
        rules = good_rules()
        rules[2] = (["btrbk", "--version"], 0, "btrbk command line client, version 0.31.3\n", "")
        self.assertEqual(len(self.failures(self.ctx(FakeRunner(rules)))), 1)

    def test_btrbk_newer_major_ok(self):
        rules = good_rules()
        rules[2] = (["btrbk", "--version"], 0, "btrbk command line client, version 0.40.0\n", "")
        self.assertEqual(self.failures(self.ctx(FakeRunner(rules))), [])

    def test_btrbk_missing(self):
        fails = self.failures(self.ctx(FakeRunner(good_rules(), missing=["btrbk"])))
        self.assertEqual(len(fails), 1)

    def test_a_crashing_check_is_reported_not_raised(self):
        rules = good_rules()
        rules[0] = (["btrfs", "subvolume", "list"], 0, "garbage\n", "")
        fails = self.failures(self.ctx(FakeRunner(rules)))
        self.assertEqual(len(fails), 1)


if __name__ == "__main__":
    unittest.main()
