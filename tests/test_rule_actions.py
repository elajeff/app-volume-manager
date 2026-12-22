"""Regression checks for temporary targets and saved-rule removal."""

import unittest
from unittest.mock import Mock, patch

from app_volume_manager.audio_monitor import SESSIONS_CHANGED
from app_volume_manager.rules import AppRule
from app_volume_manager.settings import SettingsError
from app_volume_manager.ui.main_window import AUDIO_EVENT_CHECK_MS
from app_volume_manager.volume_service import AudioSession
from tests.support import click_row, close_window, open_window

MESSAGEBOX = "app_volume_manager.ui.main_window.messagebox"
KEY = (123, "discord.exe")


def discord(set_volume=lambda _value: None, volume=100, started=1.0):
    return AudioSession(
        "Discord.exe", "new-device", set_volume, process_id=123, current_volume=volume,
        process_started_at=started,
    )


def running_process(started=1.0):
    return Mock(is_running=lambda: True, create_time=lambda: started)


def check_the_only_row(app):
    click_row(app, app.table.get_children()[0])


class RuleActionTests(unittest.TestCase):
    def test_applying_to_another_app_keeps_the_temporary_volume(self):
        rule = AppRule("Discord.exe", 70, process_signature="discord.exe|main")
        session = discord()
        session.process_signature = rule.process_signature
        other = AudioSession(
            "Spotify.exe", "spotify", lambda _value: None, process_id=456,
            current_volume=100, process_signature="spotify.exe|main",
        )
        app = open_window(self, sessions=[session, other], rules=[rule])
        app.temporary.add(KEY, 20, running_process())
        app.refresh_list()
        click_row(app, "process:spotify.exe:456")
        app.target_volume_var.set(40)

        app.apply_to_selected()

        self.assertEqual(app.temporary.get(KEY), 20)
        self.assertEqual(session.current_volume, 20)

    def test_a_new_app_rule_replaces_the_temporary_volume(self):
        session = discord()
        app = open_window(self, sessions=[session])
        app.temporary.add(KEY, 20, running_process())
        app.refresh_list()

        app._save_app_rule(AppRule("Discord.exe", 60))

        self.assertEqual(session.current_volume, 60)

    def test_editing_a_saved_app_rule_replaces_the_temporary_volume_of_a_silent_app(self):
        app = open_window(self, rules=[AppRule("Discord.exe", 70)])
        app.temporary.add(KEY, 20, running_process())
        check_the_only_row(app)
        app.target_volume_var.set(60)
        app.apply_to_selected()
        session = discord()
        app.backend.sessions = [session]

        app.refresh_list()

        self.assertEqual(session.current_volume, 60)

    def test_add_rule_opens_with_the_percentage_the_slider_shows(self):
        app = open_window(self)
        app.target_volume_var.set(49.6)
        with patch("app_volume_manager.ui.main_window.show_rule_dialog") as dialog:
            app.add_rule()
        self.assertEqual(dialog.call_args.args[2], 50)

    def test_dropdown_list_follows_the_theme(self):
        app = open_window(self)
        popdown = app.root.tk.call("ttk::combobox::PopdownWindow", app.theme_picker)
        for theme in ("Dark", "Light"):
            app.theme_var.set(theme)
            app.change_theme()
            background = app.root.tk.call(f"{popdown}.f.l", "cget", "-background")
            self.assertEqual(str(background), app.colors["field"])

    def test_scans_wait_for_an_action_message_to_be_read(self):
        app = open_window(self, sessions=[discord()])
        app._save_app_rule(AppRule("Discord.exe", 60))
        app.backend.sessions = []

        app._poll_sessions()
        self.assertEqual(app.status_var.get(), "Saved Discord.exe.")

        app._end_message()
        self.assertIn("No active audio sessions", app.status_var.get())

    def test_temporary_target_survives_audio_gap_but_expires_with_process(self):
        app = open_window(self)
        process = running_process()
        app.temporary.add(KEY, 20, process)
        app.refresh_list()
        self.assertEqual(app.temporary.get(KEY), 20)
        calls = []
        session = discord(calls.append)
        app.backend.sessions = [session]
        app.refresh_list()
        self.assertEqual(calls, [20])
        # psutil's retained Process object detects termination and PID reuse.
        process.is_running = lambda: False
        session.current_volume = 100
        app.refresh_list()
        self.assertEqual(calls, [20])
        self.assertNotIn(KEY, app.temporary)

    def test_temporary_selection_records_process_identity(self):
        app = open_window(self, sessions=[discord()])
        check_the_only_row(app)
        app.target_volume_var.set(20)
        process = running_process()
        with patch("app_volume_manager.selection.psutil.Process", return_value=process):
            app.apply_to_selected()
        self.assertEqual(app.temporary.get(KEY), 20)
        process.is_running = lambda: False
        app.refresh_list()
        self.assertNotIn(KEY, app.temporary)
        self.assertEqual(app.store.saved, [])

    def test_reused_pid_does_not_receive_the_checked_process_volume(self):
        app = open_window(self, sessions=[discord()])
        check_the_only_row(app)
        writes = []
        app.backend.sessions = [discord(writes.append, started=2.0)]
        with patch("app_volume_manager.selection.psutil.Process", return_value=running_process(2.0)), \
             patch(f"{MESSAGEBOX}.showerror") as error:
            app.apply_to_selected()
        error.assert_called_once()
        self.assertEqual(writes, [])
        app.refresh_list()
        self.assertFalse(app.checked_rows)

    def test_failed_volume_write_is_reported_after_saving_the_rule(self):
        session = discord(Mock(side_effect=OSError("device disappeared")))
        session.process_signature = "discord.exe|main"
        app = open_window(self, sessions=[session])
        check_the_only_row(app)

        app.apply_to_selected()

        self.assertEqual(app.store.saved[-1][0].volume, 50)
        self.assertEqual(session.current_volume, 100)
        self.assertIn("Saved 1 rule(s). Could not set", app.status_var.get())

    def remove_selected(self, saved, confirmed):
        rule = AppRule("Discord.exe", 70) if saved else None
        app = open_window(self, sessions=[discord(volume=20)], rules=[rule] if rule else [])
        try:
            check_the_only_row(app)
            app.temporary.add(KEY, 20, running_process())
            with patch(f"{MESSAGEBOX}.askyesno", return_value=confirmed):
                app.remove_selected()
            return KEY in app.temporary, len(app.store.saved), list(app.rules)
        finally:
            close_window(app)

    def test_remove_clears_temporary_targets_with_or_without_saved_rule(self):
        for saved in (False, True):
            for confirmed in (False, True):
                with self.subTest(saved=saved, confirmed=confirmed):
                    still_targeted, saves, rules = self.remove_selected(saved, confirmed)
                    self.assertEqual(still_targeted, not confirmed)
                    self.assertEqual(saves, int(saved and confirmed))
                    if confirmed:
                        self.assertEqual(rules, [])

    def test_failed_saved_rule_removal_keeps_temporary_target(self):
        rule = AppRule("Discord.exe", 70)
        app = open_window(self, sessions=[discord(volume=20)], rules=[rule])
        check_the_only_row(app)
        app.temporary.add(KEY, 20, running_process())
        app.store.error = SettingsError("read only")
        with patch(f"{MESSAGEBOX}.askyesno", return_value=True), patch(f"{MESSAGEBOX}.showerror") as error:
            app.remove_selected()
        error.assert_called_once()
        self.assertEqual(app.rules, [rule])
        self.assertEqual(app.temporary.get(KEY), 20)

    def test_app_rule_can_be_removed_while_a_profile_overrides_it(self):
        session = discord()
        profile = AppRule("Discord.exe", 15, process_signature="discord.exe|main")
        session.process_signature = profile.process_signature
        app = open_window(self, sessions=[session], rules=[AppRule("Discord.exe", 70), profile])
        click_row(app, "rule:discord.exe")

        with patch(f"{MESSAGEBOX}.askyesno", return_value=True):
            app.remove_selected()

        self.assertEqual(app.store.saved[-1], [profile])

    def test_queued_new_session_uses_rules_after_removal(self):
        callbacks = {}

        def monitor_factory(**kwargs):
            callbacks.update(kwargs)
            return Mock(healthy=True)

        writes = []
        rule = AppRule("Discord.exe", 20)
        app = open_window(self, sessions=[discord(volume=20)], rules=[rule], monitor_factory=monitor_factory)
        check_the_only_row(app)
        new_session = discord(writes.append)
        app.backend.sessions = [new_session]
        callbacks["on_change"](SESSIONS_CHANGED)
        with patch(f"{MESSAGEBOX}.askyesno", return_value=True):
            app.remove_selected()

        app.root.after(AUDIO_EVENT_CHECK_MS * 2, app.root.quit)
        app.root.mainloop()

        self.assertIs(app.last_sessions[0], new_session)
        self.assertEqual(app.store.saved[-1], [])
        self.assertEqual(writes, [])


if __name__ == "__main__":
    unittest.main()
