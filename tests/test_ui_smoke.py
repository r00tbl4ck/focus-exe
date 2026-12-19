"""Builds the real window offscreen and exercises navigation, mini mode and settings."""

from PySide6.QtCore import QCoreApplication


def test_main_window_smoke(qapp, tmp_path, data_dir):
    from focus_exe.core.controller import AppController
    from focus_exe.data.database import Database
    from focus_exe.ui.main_window import MainWindow
    from focus_exe.ui.theme import theme

    db = Database(tmp_path / "ui.db", tmp_path / "pending.json")
    c = AppController(db)
    c.sounds.enabled = False
    c.notifier.enabled = False
    theme().apply(qapp, c.settings.theme, c.settings.accent_color)
    w = MainWindow(c, None)
    w.show()
    for i in range(5):
        w.show_page(i)
        QCoreApplication.processEvents()
    assert w.pages.currentIndex() == 4

    c.toggle()
    assert w.timer_page.start_btn.text() == "Pause"
    c.toggle()
    assert w.timer_page.start_btn.text() == "Resume"
    c.reset()

    w.toggle_mini()
    assert w.mini.isVisible() and not w.isVisible()
    w.restore_from_mini()
    assert w.isVisible() and not w.mini.isVisible()

    c.update_settings(theme="light", accent_color="#10b981", focus_minutes=30)
    QCoreApplication.processEvents()
    assert theme().palette.name == "light"
    assert w.timer_page.ring.time_text == "30:00"
    assert w.settings_page.focus.value() == 30

    w.history_page.search.setText("nothing")
    w.history_page.refresh()
    assert w.history_page.model.rowCount() == 0

    w.quit()
    c.shutdown()
