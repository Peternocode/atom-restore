"""Guard of the decision log (ADR-0001): `spec/adr/` and its index `spec/DECISIONS.md` agree, every ADR-NNNN
reference resolves, links answer each other, an accepted decision says what checks it, and every `Decision:` trailer
in the history points at a record. Discipline alone drifts silently; this turns a drift into a failing test."""
import os
import re
import subprocess
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import decisions  # noqa: E402

# Where a record may be named, besides the records themselves.
REFERRING = ["CLAUDE.md", os.path.join("spec", "DECISIONS.md")]


class DecisionLog(helpers.TestCase):
    def setUp(self):
        self.files = decisions.record_files()
        self.records = decisions.read_records()
        self.ids = {meta["id"] for meta, _, _ in self.records.values()}

    def test_files_are_numbered_in_sequence_with_no_gaps_or_duplicates(self):
        bad = [f for f in self.files if not decisions.FILENAME.match(f)]
        self.assertEqual(bad, [], "file names must be NNNN-lowercase-slug.md")
        numbers = [int(decisions.FILENAME.match(f).group(1)) for f in self.files]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))

    def test_front_matter_is_well_formed_and_matches_the_file_name(self):
        for name, (meta, _, _) in self.records.items():
            with self.subTest(record=name):
                self.assertEqual([k for k in decisions.REQUIRED if k not in meta], [])
                self.assertEqual(meta["id"], "ADR-" + name[:4])
                self.assertIn(meta["type"], decisions.TYPES)
                self.assertIn(meta["status"], decisions.STATUSES)
                self.assertIsInstance(meta["tags"], list)
                self.assertIsInstance(meta["decision-makers"], list)
                if meta["status"] == "superseded":
                    self.assertTrue(meta.get("superseded_by"), "a superseded record names its successor")
                if meta["status"] in ("accepted", "rejected"):
                    self.assertIn("user", meta["decision-makers"], "accepted or rejected only on the user's word")

    def test_a_proposed_or_deferred_record_says_when_to_look_at_it_again(self):
        for name, (meta, _, _) in self.records.items():
            if meta["status"] == "proposed" or "deferred" in meta["tags"]:
                with self.subTest(record=name):
                    self.assertTrue(meta.get("revisit-when"), "revisit-when")

    def test_every_adr_reference_resolves(self):
        texts = {name: body for name, (_, _, body) in self.records.items()}
        for rel in REFERRING + [os.path.relpath(p, helpers.ROOT) for p in helpers.spec_files() + helpers.spec_data_files()]:
            with open(os.path.join(helpers.ROOT, rel), encoding="utf-8") as fh:
                texts[rel] = fh.read()
        for name, text in texts.items():
            with self.subTest(file=name):
                dangling = sorted({"ADR-" + r for r in decisions.REF.findall(text)} - self.ids)
                self.assertEqual(dangling, [])

    def test_links_name_existing_records_and_answer_each_other(self):
        by_id = {meta["id"]: meta for meta, _, _ in self.records.values()}
        for meta in by_id.values():
            for field, answer in decisions.LINKS.items():
                for other in decisions.as_list(meta.get(field)):
                    with self.subTest(record=meta["id"], field=field):
                        self.assertIn(other, by_id)
                        self.assertIn(meta["id"], decisions.as_list(by_id[other].get(answer)),
                                      "%s says %s: %s; %s has no %s: %s" % (meta["id"], field, other, other, answer,
                                                                           meta["id"]))

    def test_an_accepted_decision_names_the_tests_that_hold_it_and_they_exist(self):
        for name, (meta, _, body) in self.records.items():
            if meta["type"] != "decision" or meta["status"] != "accepted":
                continue
            with self.subTest(record=name):
                text = decisions.confirmation(body)
                self.assertIsNotNone(text, "an accepted decision has a `### Confirmation` section")
                named = decisions.TEST_REF.findall(text)
                self.assertTrue(named or decisions.unchecked(text),
                                "the Confirmation names a test, or starts with %s" % " or ".join(decisions.UNCHECKED))
                missing = ["%s::%s" % ref if ref[1] else ref[0] for ref in named if not decisions.test_exists(*ref)]
                self.assertEqual(missing, [])

    def test_a_decision_record_names_its_prior_art(self):
        """ADR-0067, ADR-0077: a decision names the tools and models that do the same, found before it or after."""
        for name, (meta, _, body) in self.records.items():
            if decisions.needs_prior_art(meta):
                with self.subTest(record=name):
                    self.assertTrue(decisions.prior_art(body), "a `## Prior art` section, or \"None found\" in it")

    def test_the_index_lists_every_record_once_with_its_own_title_type_and_status(self):
        with open(decisions.INDEX, encoding="utf-8") as fh:
            rows = re.findall(r"^\| \[(\d{4})\]\(adr/([^)]+)\) \| (.+?) \| (\w+) \| (\w+) \|$", fh.read(), re.M)
        linked = [row[1] for row in rows]
        self.assertEqual(sorted(linked), self.files, "every record linked exactly once, no link to a missing file")
        self.assertEqual(len(linked), len(set(linked)))
        for number, name, title, kind, status in rows:
            meta, own_title, _ = self.records[name]
            with self.subTest(record=name):
                self.assertEqual(number, name[:4])
                self.assertEqual((title, kind, status), (own_title, meta["type"], meta["status"]))

    def test_every_decision_trailer_in_the_history_points_at_a_record(self):
        try:
            out = subprocess.run(
                ["git", "-C", helpers.ROOT, "log", "--format=%h%x09%(trailers:key=Decision,valueonly,separator=%x2C)"],
                capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest("no git history to check: %s" % exc)
        bad = []
        for line in out.splitlines():
            commit, _, values = line.partition("\t")
            for value in filter(None, (v.strip() for v in values.split(","))):
                if not re.fullmatch(r"ADR-\d{4}", value) or value not in self.ids:
                    bad.append("%s: Decision: %s" % (commit, value))
        self.assertEqual(bad, [])


class AcceptedRecordsStayAsAccepted(helpers.TestCase):
    """ADR-0055: what an accepted record says stays as it was in the first commit where it was accepted; only its
    status, links, revisit-when and Confirmation change, and a new record amends it otherwise. Git is the seal."""

    def test_no_accepted_record_changed_its_fixed_part(self):
        changed = []
        for name in decisions.record_files():
            with open(os.path.join(decisions.ADR_DIR, name), encoding="utf-8") as fh:
                text = fh.read()
            meta = decisions.parse_record(name, text)[0]
            if meta["status"] == "proposed" or meta["id"] in decisions.CORRECTIONS:
                continue
            sealed = decisions.first_accepted(name)
            if sealed is not None and decisions.fixed_part(sealed) != decisions.fixed_part(text):
                changed.append(name)
        self.assertEqual(changed, [], "changed after it was accepted; amend it with a new record (ADR-0055)")

    def test_every_correction_names_an_accepted_record_and_a_reason(self):
        for rid, reason in decisions.CORRECTIONS.items():
            self.assertRegex(rid, r"^ADR-\d{4}$")
            self.assertTrue(reason.strip())

    def test_the_fixed_part_ignores_status_links_and_confirmation_and_nothing_else(self):
        text = ("---\nid: ADR-0001\nstatus: accepted\ntags: [x]\n---\n\n# ADR-0001: x\n\nContext.\n\n"
                "### Confirmation\n\nPending: x.\n\n## More Information\n\ny\n")
        later = (text.replace("status: accepted", "status: superseded\nsuperseded_by: ADR-0002")
                 .replace("Pending: x.", "`tests/test_spec.py`")
                 .replace("## More Information", "## Prior art (found after the decision)\n\n- z\n\n## More Information"))
        self.assertEqual(decisions.fixed_part(text), decisions.fixed_part(later))
        sealed = text.replace("## More Information", "## Prior art\n\n- z\n\n## More Information")
        self.assertNotEqual(decisions.fixed_part(text), decisions.fixed_part(sealed), "prior art written with it")
        self.assertNotEqual(decisions.fixed_part(text), decisions.fixed_part(text.replace("Context.", "Other.")))
        self.assertNotEqual(decisions.fixed_part(text), decisions.fixed_part(text.replace("tags: [x]", "tags: [y]")))
        self.assertNotEqual(decisions.fixed_part(text), decisions.fixed_part(text.replace("\ny\n", "\nz\n")))


class Helpers(helpers.TestCase):
    """The pieces of the guard and of the commit-msg warning, on inputs whose answer is known."""

    def test_the_brief_names_only_what_is_open_by_number(self):
        records = {"0001-a.md": ({"id": "ADR-0001", "status": "accepted"}, "a", ""),
                   "0002-b.md": ({"id": "ADR-0002", "status": "proposed"}, "b", "")}
        questions = [{"id": "Q1", "status": "closed"}, {"id": "Q2", "status": "open"}, {"id": "Q3", "status": "moot"}]
        self.assertEqual(decisions.brief_lines(records, questions),
                         ["open questions: Q2 (spec/data/questions.json)",
                          "proposed records: ADR-0002 (tools/decisions.py report)"])
        self.assertEqual(decisions.brief_lines({}, [])[0], "open questions: none (spec/data/questions.json)")

    def test_a_record_without_front_matter_or_with_another_id_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no front matter"):
            decisions.parse_record("0001-x.md", "# ADR-0001: x\n")
        with self.assertRaisesRegex(ValueError, "heading says ADR-0002"):
            decisions.parse_record("0001-x.md", "---\nid: ADR-0001\n---\n# ADR-0002: x\n")

    def test_the_confirmation_section_is_read_up_to_the_next_heading(self):
        body = "# ADR-0001: x\n\n### Confirmation\n\n`tests/test_spec.py::SpecLayout`\n\n## More Information\n\nz\n"
        self.assertEqual(decisions.confirmation(body), "`tests/test_spec.py::SpecLayout`")
        self.assertIsNone(decisions.confirmation("# ADR-0001: x\n"))
        self.assertTrue(decisions.unchecked("Pending: step 3 of M10 (10.2)."))

    def test_prior_art_is_read_up_to_the_next_section_and_asked_of_every_decision_not_rejected(self):
        body = "## Context\nx\n## Prior art\n- git diff --dirstat\n## More Information\ny\n"
        self.assertEqual(decisions.prior_art(body), "- git diff --dirstat")
        later = body.replace("## Prior art\n", "## Prior art (found after the decision)\n")
        self.assertEqual(decisions.prior_art(later), "- git diff --dirstat")
        self.assertIsNone(decisions.prior_art("## Context\nx\n"))
        self.assertTrue(decisions.needs_prior_art({"type": "decision", "status": "accepted"}))
        self.assertTrue(decisions.needs_prior_art({"type": "decision", "status": "proposed"}))
        self.assertFalse(decisions.needs_prior_art({"type": "decision", "status": "rejected"}))
        self.assertFalse(decisions.needs_prior_art({"type": "finding", "status": "accepted"}))

    def test_a_named_test_exists_only_when_its_file_and_name_do(self):
        self.assertTrue(decisions.test_exists("tests/test_spec.py", "SpecLayout.test_no_heading_is_in_two_places"))
        self.assertTrue(decisions.test_exists("tests/test_spec.py", ""))
        self.assertFalse(decisions.test_exists("tests/test_spec.py", "SpecLayout.test_no_such_test"))
        self.assertFalse(decisions.test_exists("tests/test_no_such_file.py", ""))

    def test_the_warning_sees_a_changed_decision_and_not_an_ordinary_line(self):
        diff = ("diff --git a/spec/10-plan.md b/spec/10-plan.md\n--- a/spec/10-plan.md\n+++ b/spec/10-plan.md\n"
                "@@ -1 +1 @@\n-| Q26 | open |\n+| Q26 | decided (a) |\n+An ordinary sentence.\n"
                "+| 12 | Hypothesis in the venv | taken |\n+This was decided 2026-11-26.\n")
        self.assertEqual(decisions.spec_decision_lines(diff), [
            "-| Q26 | open |", "+| Q26 | decided (a) |", "+| 12 | Hypothesis in the venv | taken |",
            "+This was decided 2026-11-26."])
        data = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-  \"owners\": {}\n+  \"owners\": {\"a\": \"why\"}\n"
        self.assertEqual(decisions.data_rule_lines(data), ['-  "owners": {}', '+  "owners": {"a": "why"}'])
        self.assertIn("spec/data/policies.json", decisions.RULE_DATA)
        self.assertTrue(decisions.has_decision_trailer("Subject\n\nSpec: 10\nDecision: ADR-0001\n"))
        self.assertFalse(decisions.has_decision_trailer("Subject\n\nSee ADR-0001.\n"))
