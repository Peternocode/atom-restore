"""restore_accounts.py: the accounts of the backup merged into those of the fresh system by name (spec 7.6,
ADR-0042, ADR-0063). The expected texts are written out here, from the rules of the module's docstring."""
import helpers
from fresh_system import POOL_LINE, TESTER_GROUP, TESTER_PASSWD, Fresh, RestoreWorld

from smartsnap import errors
from smartsnap import restore_accounts as acc

# the fresh system: the installer's user, its image accounts in /usr/lib (3.2)
HERE = {"passwd": "root:x:0:0:root:/root:/bin/bash\ntester:x:1000:1000::/var/home/tester:/bin/bash\n",
        "group": "root:x:0:\nwheel:x:10:tester\ntester:x:1000:\n",
        "shadow": "root:!locked::0:99999:7:::\ntester:$y$fresh:20000:0:99999:7:::\n",
        "gshadow": "root:::\nwheel:::tester\ntester:!::\n",
        "subuid": "tester:524288:65536\n", "subgid": "tester:524288:65536\n"}
IMAGE = {"passwd": "sshd:x:74:74::/usr/share/empty.sshd:/sbin/nologin\n",
         "group": "sshd:x:74:\nlibvirt:x:973:\n"}
# the backup: the same user with another password, a second person, a group of their own, an image group joined
OLD = {"passwd": HERE["passwd"] + "anna:x:1001:1001::/var/home/anna:/bin/bash\n",
       "group": "root:x:0:\nwheel:x:10:tester,anna\ntester:x:1000:\nanna:x:1001:\nlibvirt:x:973:tester\n",
       "shadow": "root:$y$oldroot:19000:0:99999:7:::\ntester:$y$old:19500:0:99999:7:::\nanna:$y$anna:19600:0:99999:7:::\n",
       "gshadow": "root:::\nwheel:::tester,anna\ntester:!::\nanna:!::\nlibvirt:!::tester\n",
       "subuid": "tester:100000:65536\nanna:165536:65536\n", "subgid": "tester:100000:65536\nanna:165536:65536\n"}


class MergeTests(helpers.TestCase):
    def setUp(self):
        self.m = acc.merge(OLD, HERE, IMAGE)

    def test_a_missing_user_and_group_are_added_with_their_numbers(self):
        self.assertEqual((self.m.users, self.m.groups, self.m.problems), (["anna"], ["anna"], []))
        self.assertEqual(self.m.texts["passwd"], HERE["passwd"] + "anna:x:1001:1001::/var/home/anna:/bin/bash\n")

    def test_memberships_of_both_and_an_image_group_moved_to_etc(self):
        # added in the order of the backup's file
        self.assertEqual(self.m.texts["group"],
                         "root:x:0:\nwheel:x:10:tester,anna\ntester:x:1000:\nanna:x:1001:\nlibvirt:x:973:tester\n")
        self.assertEqual(self.m.texts["gshadow"],
                         "root:::\nwheel:::tester,anna\ntester:!::\nanna:!::\nlibvirt:!::tester\n")
        self.assertEqual(self.m.members, ["anna in wheel", "tester in libvirt"])

    def test_the_passwords_are_the_backups_but_roots(self):
        self.assertEqual(self.m.texts["shadow"], "root:!locked::0:99999:7:::\ntester:$y$old:19500:0:99999:7:::\n"
                                                 "anna:$y$anna:19600:0:99999:7:::\n")
        self.assertEqual(self.m.passwords, ["tester"])  # anna is added, not changed
        self.assertIn("passwords of the backup for: tester (the password typed at the installation stops working)",
                      self.m.lines())

    def test_the_subordinate_ids_are_the_backups(self):
        self.assertEqual(self.m.texts["subuid"], "tester:100000:65536\nanna:165536:65536\n")
        self.assertEqual(self.m.ranges, ["tester", "anna"])

    def test_a_second_merge_changes_nothing(self):
        merged = dict(HERE, **self.m.texts)
        again = acc.merge(OLD, merged, IMAGE)
        self.assertEqual((again.texts, again.lines()), ({}, []))

    def test_a_number_taken_by_another_name_stops(self):
        here = dict(HERE, passwd=HERE["passwd"] + "bob:x:1001:1000::/var/home/bob:/bin/bash\n",
                    group=HERE["group"] + "bobs:x:1001:\n")
        m = acc.merge(OLD, here, IMAGE)
        self.assertEqual(m.problems, ["group anna (1001): the number is taken here by bobs",
                                      "user anna (1001): the number is taken here by bob"])

    def test_an_overlapping_range_stops(self):
        here = dict(HERE, subuid=HERE["subuid"] + "bob:150000:65536\n")
        self.assertIn("subuid of tester (100000:65536) overlaps that of bob here", acc.merge(OLD, here, IMAGE).problems)

    def test_the_same_accounts_change_nothing(self):
        self.assertEqual(acc.merge(HERE, HERE, IMAGE).texts, {})

    def test_a_primary_group_gets_its_number_here(self):
        """A user added whose group the image has under another number here."""
        old = dict(OLD, passwd=OLD["passwd"] + "svc:x:990:972::/:/sbin/nologin\n", group=OLD["group"] + "libvirt2:x:972:\n")
        image = dict(IMAGE, group=IMAGE["group"] + "libvirt2:x:960:\n")
        m = acc.merge(old, HERE, image)
        self.assertIn("svc:x:990:960::/:/sbin/nologin\n", m.texts["passwd"])


class BadInputTests(helpers.TestCase):
    def test_a_broken_line_is_refused(self):
        with self.assertRaises(errors.Failure):
            acc.merge(dict(OLD, passwd="anna:x:notanumber:1::/:/bin/sh\n"), HERE, IMAGE)


class ThroughTheCommandTests(RestoreWorld):
    """B6 merges the accounts before the files of /etc, keeps the old files beside them (D7) and says so."""
    SHADOW = "root:!locked::0:99999:7:::\ntester:$y$fresh:20000:0:99999:7:::\n"

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put("/etc/shadow", self.SHADOW)
        old = {"passwd": TESTER_PASSWD + "anna:x:1001:1001::/var/home/anna:/bin/bash\n",
               "group": TESTER_GROUP + "anna:x:1001:\n",
               "shadow": "root:!locked::0:99999:7:::\ntester:$y$old:19500:0:99999:7:::\nanna:$y$anna:19600:0:99999:7:::\n"}
        self.backup(etc_diff="".join("M    %s\n" % k for k in sorted(old)), etc_files=old)

    def test_the_accounts_are_merged_and_the_old_files_kept(self):
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertEqual(out.code, 0, out)
        self.assertIn("merge the accounts of the backup by name (7.6)", out.out)
        self.assertIn("add users: anna", out.out)
        self.assertIn("passwords of the backup for: tester (the password typed at the installation stops working)",
                      out.out)
        self.assertTrue(self.read("/etc/passwd").endswith("anna:x:1001:1001::/var/home/anna:/bin/bash\n"))
        self.assertIn("tester:$y$old:", self.read("/etc/shadow"))
        self.assertEqual(self.read("/etc/shadow.before-restore.20261115T100000+0000"), self.SHADOW)
        self.assertEqual(self.state()["steps"][acc.STEP]["users"], ["anna"])
