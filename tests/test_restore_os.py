"""restore_os.py: phase A of `restore system`, the operating system (spec 7.3, E.21). The phase as the command
runs it is tested in test_restore_system.py."""
import helpers
from smartsnap import restore_os

NVIDIA = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"


class KargsTests(helpers.TestCase):
    def test_arguments_bound_to_an_installation_are_never_added(self):
        self.assertEqual(restore_os.missing_kargs("root=UUID=old rd.luks.uuid=luks-old quiet x=1", "root=UUID=new quiet"),
                         ["x=1"])

    def test_the_tag_of_one_build(self):
        self.assertEqual(restore_os.version_reference(NVIDIA, "44.20261012.1"), NVIDIA + "-44.20261012.1")
