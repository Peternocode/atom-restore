"""bundle.py: a capture bundle inside a `home` snapshot is verified before a restore uses it (spec E.2, E.21)."""
import json
import os

import fuzz
import helpers
from smartsnap import bundle, errors

SNAP = "/m/bazzite_home/home.20261120T1200"
REQUIRED = helpers.BUNDLE_REQUIRED


def write_bundle(world, files, manifest_override=None):
    return helpers.write_bundle(world, SNAP, files, manifest_override)


def complete_files():
    files = {n: "content of %s\n" % n for n in REQUIRED}
    files["image.json"] = json.dumps({"reference": "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite:stable",
                                      "version": "44.1"})
    return files


class OpenBundleTests(helpers.World):
    def ctx(self):
        return self.make_ctx(helpers.FakeRunner([]))

    def test_a_complete_bundle_opens_and_reads(self):
        write_bundle(self, complete_files())
        b = bundle.open_bundle(self.ctx(), SNAP)
        self.assertEqual(b.read_json("image.json")["version"], "44.1")
        self.assertEqual(b.read_text("kargs.txt"), "content of kargs.txt\n")
        self.assertTrue(b.has("etc.tar"))
        self.assertFalse(b.has("flatpak-system.txt"))

    def test_no_bundle_is_a_verification_error(self):
        self.mkdir(SNAP)
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("no capture bundle", str(cm.exception))

    def test_a_changed_file_is_found_by_its_hash(self):
        directory = write_bundle(self, complete_files())
        self.put(directory + "/kargs.txt", "content of kargs.TXT\n")  # same size, other bytes
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("kargs.txt does not match its sha256", str(cm.exception))

    def test_a_truncated_file_is_found_by_its_size(self):
        directory = write_bundle(self, complete_files())
        self.put(directory + "/etc.tar", "x")
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("etc.tar has 1 bytes", str(cm.exception))

    def test_a_missing_file_is_named(self):
        directory = write_bundle(self, complete_files())
        os.remove(self.path(directory + "/machine.json"))
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("machine.json is missing", str(cm.exception))

    def test_a_required_file_absent_from_the_manifest_is_refused(self):
        files = complete_files()
        del files["etc.tar"]
        write_bundle(self, files)
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("etc.tar is not in the manifest", str(cm.exception))

    def test_another_format_is_refused(self):
        write_bundle(self, complete_files(), {"format": 1})
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("not of a format this version reads (2)", str(cm.exception))

    def test_a_bundle_without_the_files_of_m13_is_damaged(self):
        """F3 of the review of M17: format 2 always has the list of differences and the sums of /usr/etc."""
        directory = write_bundle(self, complete_files())
        manifest = json.loads(self.read(directory + "/manifest.json"))
        del manifest["files"]["differences.json"]
        self.put(directory + "/manifest.json", json.dumps(manifest))
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("differences.json is not in the manifest", str(cm.exception))

    def test_a_manifest_name_with_a_slash_is_refused(self):
        files = complete_files()
        directory = write_bundle(self, files)
        manifest = json.loads(self.read(directory + "/manifest.json"))
        manifest["files"]["../x"] = {"size": 1, "sha256": "0"}
        self.put(directory + "/manifest.json", json.dumps(manifest))
        with self.assertRaises(errors.VerificationError) as cm:
            bundle.open_bundle(self.ctx(), SNAP)
        self.assertIn("../x: bad manifest entry", str(cm.exception))

class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "bundle"
