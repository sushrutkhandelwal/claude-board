"""The guidance people see when notifications or the helper aren't working.

    python3 -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import doctor  # noqa: E402
import notify  # noqa: E402

CFG = dict(config.DEFAULTS, mac_notifications=True)


def fake_send(error=""):
    def send(*a, **k):
        notify.last_error = error
        return True
    return send


@unittest.skipUnless(doctor.MAC, "macOS notification checks")
class Notifications(unittest.TestCase):
    def setUp(self):
        notify.last_error = ""
        self.patches = [mock.patch.object(config, "load", return_value=CFG),
                        mock.patch.object(notify, "register", return_value=True),
                        mock.patch.object(notify, "open_settings")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        notify.last_error = ""

    def by_title(self, checks, title):
        return next(c for c in checks if c.title == title)

    def test_blocked_gives_steps_and_setup_opens_settings(self):
        with mock.patch.object(notify, "terminal_notifier", return_value="/opt/homebrew/bin/terminal-notifier"), \
             mock.patch.object(notify, "send", fake_send("Notifications are not allowed for this application")):
            c = self.by_title(doctor.check_notifications(send_test=True, fix=True), "Notifications")
        self.assertEqual(c.status, "fail")
        self.assertIn("terminal-notifier", c.fix[0])
        self.assertTrue(any("Allow notifications" in line for line in c.fix))
        notify.open_settings.assert_called_once()
        notify.register.assert_called_once()

    def test_turned_off_counts_as_blocked(self):
        notify.last_error = "Notifications are turned off for this application. Enable them in System Settings"
        with mock.patch.object(notify, "terminal_notifier", return_value="/x/terminal-notifier"):
            self.assertEqual(notify.method()["state"], "blocked")

    def test_doctor_without_fix_opens_nothing(self):
        with mock.patch.object(notify, "terminal_notifier", return_value="/x/terminal-notifier"), \
             mock.patch.object(notify, "send", fake_send("not allowed")):
            doctor.check_notifications(send_test=True, fix=False)
        notify.open_settings.assert_not_called()

    def test_missing_terminal_notifier_suggests_install(self):
        with mock.patch.object(notify, "terminal_notifier", return_value=None), \
             mock.patch.object(notify, "send", fake_send("")):
            checks = doctor.check_notifications(send_test=True, fix=False)
        tip = self.by_title(checks, "Click to open")
        self.assertEqual(tip.status, "warn")
        self.assertTrue(any("terminal-notifier" in line for line in tip.fix))
        self.assertEqual(self.by_title(checks, "Notifications").status, "ok")

    def test_working(self):
        with mock.patch.object(notify, "terminal_notifier", return_value="/x/terminal-notifier"), \
             mock.patch.object(notify, "send", fake_send("")):
            c = self.by_title(doctor.check_notifications(send_test=True, fix=False), "Notifications")
        self.assertEqual(c.status, "ok")
        self.assertIn("Clicking one opens the session", c.detail)


class Report(unittest.TestCase):
    def test_exit_code_reflects_failures(self):
        with mock.patch("builtins.print"):
            self.assertEqual(doctor.report([doctor.Check("ok", "A", "fine")], "t"), 0)
            self.assertEqual(doctor.report([doctor.Check("fail", "A", "broken", ["do x"])], "t"), 1)


if __name__ == "__main__":
    unittest.main()
