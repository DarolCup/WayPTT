import subprocess
import unittest
from unittest.mock import patch

from wayptt.cli import choose, edit_binding


class DialogTests(unittest.TestCase):
    def test_kde_prefers_kdialog_even_with_wofi_installed(self):
        with (
            patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"}),
            patch("wayptt.cli.shutil.which", return_value="/usr/bin/tool"),
            patch("wayptt.cli.subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, "BTN_EXTRA\n")
            self.assertEqual(choose("Talk", ["BTN_SIDE", "BTN_EXTRA"]), "BTN_EXTRA")
            self.assertEqual(run.call_args.args[0][0], "kdialog")

    def test_custom_binding_and_default_value(self):
        with (
            patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"}),
            patch("wayptt.cli.shutil.which", return_value="/usr/bin/kdialog"),
            patch("wayptt.cli.subprocess.run") as run,
        ):
            run.side_effect = [
                subprocess.CompletedProcess([], 0, "Другое… (ввести evdev-код)\n"),
                subprocess.CompletedProcess([], 0, "KEY_F10\n"),
            ]
            self.assertEqual(choose("Talk", ["BTN_SIDE"], editable=True), "KEY_F10")
            self.assertEqual(
                run.call_args.args[0],
                ["kdialog", "--title", "WayPTT", "--inputbox", "Talk", "BTN_SIDE"],
            )

    def test_cancel_does_not_configure_daemon(self):
        with (
            patch("wayptt.cli.request", return_value={"talk": "BTN_SIDE"}) as request,
            patch("wayptt.cli.choose", return_value=""),
        ):
            edit_binding("talk")
            request.assert_called_once_with("status")

    def test_kdialog_cancellation_discards_stdout(self):
        with (
            patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"}),
            patch("wayptt.cli.shutil.which", return_value="/usr/bin/kdialog"),
            patch("wayptt.cli.subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 1, "BTN_SIDE")
            self.assertEqual(choose("Talk", ["BTN_SIDE"]), "")

    def test_hyprland_keeps_wofi_and_custom_text(self):
        with (
            patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "Hyprland"}),
            patch("wayptt.cli.shutil.which", return_value="/usr/bin/tool"),
            patch("wayptt.cli.subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, "KEY_F10\n")
            self.assertEqual(choose("Talk", ["BTN_SIDE"], editable=True), "KEY_F10")
            self.assertEqual(run.call_args.args[0][0], "wofi")

    def test_rofi_fallback(self):
        with (
            patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "Hyprland"}),
            patch("wayptt.cli.shutil.which", side_effect=lambda name: name == "rofi"),
            patch("wayptt.cli.subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, "BTN_EXTRA\n")
            self.assertEqual(choose("Talk", ["BTN_SIDE"]), "BTN_EXTRA")
            self.assertEqual(run.call_args.args[0][0], "rofi")

    def test_missing_dialog_has_actionable_error(self):
        with patch("wayptt.cli.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "kdialog"):
                choose("Talk")
