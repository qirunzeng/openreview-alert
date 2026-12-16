import io
import unittest
from contextlib import redirect_stdout, redirect_stderr
from types import SimpleNamespace
from unittest.mock import Mock, patch

import openreview_alert as app


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.venue = "Example.org/2025/Track"
        self.paper = SimpleNamespace(
            number=42, id="example", forum="example", content={}, domain=self.venue,
            invitations=[self.venue + "/-/Submission"])
        self.root = {"id": "example", "forum": "example"}
        self.decision = dict(id="official", forum="example",
                             invitations=[self.venue + "/Submission42/-/Decision"],
                             content={"decision": {"value": "Accept (Poster)"}})
        self.client = Mock()
        self.client.get_group.return_value.content = {}
        self.client.get_note.return_value = self.paper
        self.args = app.parse_args(["--forum", "https://openreview.net/forum?id=example&noteId=other"])

    def snapshot(self, *replies):
        self.client.get_all_notes.return_value = [
            Mock(to_json=Mock(return_value=r)) for r in [self.root, *replies]]
        return app.check(self.client, self.args, set())

    def test_forum(self):
        self.assertEqual((self.args.forum, self.args.interval), (["example"], 180))
        snapshots = self.snapshot(self.decision)
        self.assertEqual(snapshots["example"][3], {"official": "Accept (Poster)"})
        self.client.get_group.assert_called_once_with(self.venue)
        self.client.get_all_notes.assert_called_once_with(forum="example")

    def test_number_and_interval(self):
        self.args = app.parse_args(["--venue", "https://openreview.net/group?id=Example.org%2F2025%2FTrack",
                                    "--number", "42", "--interval", "45"])
        self.client.get_notes.return_value = [self.paper]
        self.assertEqual(self.args.interval, 45)
        self.snapshot()
        self.client.get_notes.assert_called_once_with(invitation=self.paper.invitations[0], number=42, limit=2)
        self.client.get_notes.return_value = []
        with self.assertRaises(RuntimeError):
            self.snapshot()

    def test_author_lookup(self):
        args = app.parse_args(["--venue", self.venue, "--all"])
        self.client.get_all_notes.return_value = [self.paper]
        papers = list(app.submissions(self.client, args, {"~Example1", "test@example.org"}))
        self.assertEqual(len(papers), 1)

    def test_wrong_target(self):
        self.args = app.parse_args(["--venue", self.venue, "--forum", "example", "--number", "42"])
        for key, wrong in [("id", "other"), ("number", 1), ("invitations", ["another"])]:
            with self.subTest(key=key), patch.object(self.paper, key, wrong):
                with self.assertRaises(RuntimeError):
                    self.snapshot()
        self.client.get_all_notes.assert_not_called()

    def test_invalid_arguments(self):
        for argv in [["--number", "0"], ["--forum", "https://example.org/forum?id=abc"],
                     ["--forum", "x", "--interval", "0"], ["--venue", self.venue, "--number", "-1"],
                     ["--forum", "x", "--all"], ["--venue", "x", "--interval", "29"]]:
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                app.parse_args(argv)

    def test_ignore_non_decisions(self):
        wrong = [dict(self.decision, forum="other"), dict(self.decision, ddate=1)]
        for name in ["Official_Review", "Official_Comment", "Meta_Review"]:
            wrong.append(dict(self.decision, invitations=[f"{self.venue}/Submission42/-/{name}"]))
        for value in ["", " ", None, "Pending", "TBD", "N/A", "Undecided", "No decision"]:
            wrong.append(dict(self.decision, content={"decision": {"value": value}}))
        self.assertEqual(self.snapshot(*wrong)["example"][3], {})

    def test_custom_decision(self):
        self.client.get_group.return_value.content = {
            "decision_name": {"value": "Outcome"}, "decision_field_name": {"value": "result"},
            "submission_name": {"value": "Entry"}}
        reply = dict(self.decision, invitations=[self.venue + "/Entry42/-/Outcome"], content={"result": "Reject"})
        self.assertEqual(self.snapshot(reply)["example"][3], {"official": "Reject"})

    def test_updates(self):
        watch = app.Watch()
        old = dict(self.decision, id="old", invitations=["Comment"])
        new = dict(old, id="new")
        self.assertFalse(watch.update(self.snapshot(old), "both"))
        current = self.snapshot(old, new, self.decision)
        self.assertEqual(len(watch.update(current, "both")), 2)
        self.assertFalse(watch.update(current, "both"))
        changed = dict(self.decision, content={"decision": "Reject"})
        self.assertEqual(watch.update(self.snapshot(changed), "both")[0][2], "Reject")

    def test_missing_forum(self):
        self.client.get_all_notes.return_value = []
        with self.assertRaises(ValueError):
            app.check(self.client, self.args, set())

    def test_three_pings_only_on_result(self):
        with patch.object(app.sys, "platform", "darwin"), patch.object(app.time, "sleep"), \
                patch.object(app.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            app.notify("Error", "No result")
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            app.notify("Decision", "Reject", result=True)
            self.assertEqual([call.args[0][0] for call in run.call_args_list],
                             ["/usr/bin/afplay"] * 3 + ["osascript"])

    def test_wait_then_alert_and_exit(self):
        snapshots = [self.snapshot(), self.snapshot(self.decision)]
        with patch.object(app, "login", return_value=(self.client, set())), \
                patch.object(app, "check", side_effect=snapshots), patch.object(app, "notify") as notify, \
                patch.object(app.time, "sleep") as sleep, redirect_stdout(io.StringIO()):
            self.assertEqual(app.monitor(self.args, "test", "test"), 0)
            sleep.assert_called_once()
            notify.assert_called_once_with("OpenReview · " + self.venue, "#42 Accept (Poster)", result=True)

    def test_redact(self):
        exc = Exception({"status": 401, "message": "Bearer abcd test@example.org password=secret"})
        status, msg = app.error_details(exc, ("test@example.org",))
        self.assertEqual(status, 401)
        for raw in ("abcd", "test@example.org", "secret"):
            self.assertNotIn(raw, msg)


if __name__ == "__main__":
    unittest.main()
