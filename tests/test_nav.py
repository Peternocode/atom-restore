"""tools/nav.py (spec 10.6, ADR-0044): what a transcript says the agent read and changed, on transcripts made here."""
import json
import os
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import nav  # noqa: E402

NOTES = {"send": "spec/notes/e16-send.md", "target": "spec/notes/e16-send.md"}


def call(cid, name, **inp):
    return json.dumps({"message": {"role": "assistant", "content": [{"type": "tool_use", "id": cid, "name": name,
                                                                       "input": inp}]}})


def result(cid, text):
    return json.dumps({"message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": cid,
                                                                  "content": [{"type": "text", "text": text}]}]}})


def bash(cid, command, out=""):
    return [call(cid, "Bash", command=command), result(cid, out)]


class Session(helpers.TestCase):
    def test_reads_before_the_first_change_are_counted_with_what_they_returned(self):
        lines = (bash("1", "cat spec/README.md spec/10-plan.md", "x" * 100)
                 + [call("2", "Read", file_path=helpers.ROOT + "/spec/notes/e16-send.md"), result("2", "y" * 10)]
                 + [call("3", "Edit", file_path=helpers.ROOT + "/src/smartsnap/send.py"), result("3", "ok")]
                 + bash("4", "sed -n 1,20p spec/05-backup.md", "z" * 1000))
        s = nav.session(lines, NOTES)
        self.assertEqual((s["tools"], s["spec_reads"], s["by_read"], s["before_change"], s["whole_files"]),
                         (4, 3, 1, 110, 2))
        self.assertEqual((s["edited_modules"], s["without_note"]), (["send"], []))

    def test_a_module_changed_before_its_note_was_read_is_named(self):
        lines = (bash("1", "python3 - <<'EOF'\np='src/smartsnap/target.py'\nopen(p,'w').write(s)\nEOF")
                 + bash("2", "grep -n README spec/notes/e16-send.md")
                 + [call("3", "Edit", file_path="src/smartsnap/send.py")])
        s = nav.session(lines, NOTES)
        self.assertEqual((s["edited_modules"], s["without_note"]), (["target", "send"], ["target"]))

    def test_scratch_files_and_reads_of_other_files_are_not_changes(self):
        lines = (bash("1", "cat > /tmp/x/nav.py <<'EOF'\nEOF") + bash("2", "ls tests 2>/dev/null >/dev/null")
                 + [call("3", "Write", file_path="/tmp/scratch/readme.txt")]
                 + bash("4", "head -5 spec/08-cli.md", "abc"))
        s = nav.session(lines, NOTES)
        self.assertEqual((s["spec_reads"], s["before_change"]), (1, 3))

    def test_a_command_that_writes_a_spec_file_is_not_a_read_of_it(self):
        s = nav.session(bash("1", "sed -i 's/a/b/' spec/10-plan.md && grep -n b spec/10-plan.md"), NOTES)
        self.assertEqual(s["spec_reads"], 0)

    def test_a_session_on_the_one_file_spec_does_not_count_notes(self):
        lines = (bash("1", "sed -n 1,40p smartsnap-spec.md", "s")
                 + [call("2", "Edit", file_path="src/smartsnap/send.py")])
        self.assertIsNone(nav.session(lines, NOTES)["without_note"])

    def test_broken_lines_are_skipped(self):
        self.assertEqual(nav.session(["{not json", "[]", json.dumps({"message": {"content": "text"}})], NOTES)["tools"],
                         0)


class Notes(helpers.TestCase):
    def test_the_note_of_a_module_comes_from_the_table_of_the_index(self):
        with open(os.path.join(helpers.ROOT, "spec", "README.md"), encoding="utf-8") as fh:
            notes = nav.module_notes(fh.read())
        self.assertEqual(notes["send"], "spec/notes/e16-send.md")  # the row of E.16 names `send`, `target`
        self.assertEqual(notes["restore_system"], "spec/notes/e21-restore-system.md")
        self.assertNotIn("e10-code-layout.md", notes.values())  # "all modules" names none

    def test_the_directory_of_the_transcripts_is_named_after_the_path(self):
        self.assertEqual(os.path.basename(nav.default_dir("/var/home/pedro/Projects/btrbk_smart_snap")),
                         "-var-home-pedro-Projects-btrbk-smart-snap")
