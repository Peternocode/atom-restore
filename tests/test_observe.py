"""vmtests/observe.py: the comparison of two snapshots of installations (M13 step 2, E.20). The rest runs in VMs."""
import os
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "vmtests"))
import observe  # noqa: E402

F = {"type": "file", "size": 2, "sha256": "aa", "mode": 0o644, "owner": "root", "group": "root",
     "xattrs": {"security.selinux": "01"}}


def snap(etc, var=None):
    return {"etc": etc, "var": var or {}}


class CompareTests(helpers.TestCase):
    def test_each_kind_of_difference_is_named(self):
        a = snap({"same": F, "gone": F, "c": F, "m": F, "o": F, "l": F, "x": F})
        b = snap({"same": F, "new": F, "c": dict(F, sha256="bb"), "m": dict(F, mode=0o600), "o": dict(F, group="wheel"),
                  "l": dict(F, xattrs={"security.selinux": "02"}),
                  "x": dict(F, xattrs={"security.selinux": "01", "user.a": "00"})})
        self.assertEqual(observe.compare(a, b), {
            ("etc", "gone"): ["only in A"], ("etc", "new"): ["only in B"], ("etc", "c"): ["content"],
            ("etc", "m"): ["mode"], ("etc", "o"): ["owner"], ("etc", "l"): ["label"], ("etc", "x"): ["xattrs"]})

    def test_a_difference_is_explained_only_by_the_same_path_and_kind(self):
        diff = {("etc", "a"): ["content"], ("etc", "b"): ["content", "mode"], ("var", "c"): ["only in B"]}
        noise = {("etc", "a"): ["content"], ("etc", "b"): ["content"], ("etc", "c"): ["only in B"]}
        self.assertEqual(observe.minus(diff, noise), {("etc", "b"): ["content", "mode"], ("var", "c"): ["only in B"]})

    def test_a_path_new_at_every_boot_is_matched_by_its_shape(self):
        a = "tmp/systemd-private-0912295d70804485a0530a3070aa03f9-chronyd.service-dzKy5D/tmp"
        b = "tmp/systemd-private-222b8b0cddd54b2ab5911137843a6936-chronyd.service-Ue41j8/tmp"
        self.assertEqual(observe.shape(a), observe.shape(b))
        self.assertEqual(observe.minus({("var", b): ["only in B"]}, {("var", a): ["only in A", "only in B"]}), {})
