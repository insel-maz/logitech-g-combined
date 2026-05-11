#!/usr/bin/env python3

import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PySide6.QtGui import QAction, QIcon

from device.device_worker import DeviceWorker, PhysicalDevice


class App:
    def __init__(self):
        self.device_worker = DeviceWorker()

        self.device_actions: dict[str, QAction] = {}

        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)

        self.menu = QMenu()
        self.quit_action = QAction("Quit")
        self.quit_action.triggered.connect(self.quit)
        self.menu.addAction(self.quit_action)

        self.tray = QSystemTrayIcon()
        self.tray.setIcon(QIcon.fromTheme("input-gaming"))
        self.tray.setToolTip("Logitech G Devices")
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.rebuild_menu)
        self.refresh_timer.start(5000)

        self.app.aboutToQuit.connect(self.cleanup)

        self.rebuild_menu()
        
    def quit(self):
        self.app.quit()
    
    def cleanup(self):
        print("Cleaning up...")
        self.refresh_timer.stop()
        self.device_worker.close()
        self.tray.hide()

    def run(self):
        self.device_worker.start()
        sys.exit(self.app.exec())

    def rebuild_menu(self):
        new_devices = self.device_worker.list_devices()
        new_device_paths = {physical.path for physical in new_devices.keys()}

        # Remove actions for devices that no longer exist
        for path, action in self.device_actions.items():
            if path not in new_device_paths:
                self.menu.removeAction(action)

        new_device_actions = {}
        for physical, active in new_devices.items():
            action = self.device_actions.get(physical.path)
            if action is None:
                action = QAction(f"{physical.name} at {physical.path}")
                action.setCheckable(True)
                action.triggered.connect(lambda checked, p=physical: self.toggle_device(p, checked))
            action.setChecked(active)
            new_device_actions[physical.path] = action

        i = 0        
        for path, action in new_device_actions.items():
            ref_action = self.menu.actions()[i]
            if action != ref_action:
                self.menu.removeAction(action)
                self.menu.insertAction(ref_action, action)
            i += 1

        self.device_actions = new_device_actions

    def toggle_device(self, physical: PhysicalDevice, active: bool):
        if active:
            self.device_worker.add_device(physical)
        else:
            self.device_worker.remove_device(physical)

if __name__ == "__main__":
    App().run()
