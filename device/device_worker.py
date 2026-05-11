import os
import selectors
import threading
from dataclasses import dataclass

import evdev
from evdev import InputDevice, UInput, ecodes as e

@dataclass(frozen=True)
class PhysicalDevice:
    path: str
    name: str

@dataclass(frozen=True)
class DeviceState:
    physical: PhysicalDevice
    input_device: InputDevice
    uinput_device: UInput

class DeviceWorker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)

        self.closed = False

        try:
            self.selector = selectors.DefaultSelector()
            self.r_fd, self.w_fd = os.pipe()
            self.selector.register(self.r_fd, selectors.EVENT_READ)
            self.lock = threading.Lock()
            self.stop_event = threading.Event()

            self.devices: dict[str, DeviceState] = {}
            self.pending_add: dict[str, PhysicalDevice] = {}
            self.pending_remove: dict[str, PhysicalDevice] = {}
        except BaseException:
            self._free(closing=False)
            raise

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._free(closing=True)

    def _free(self, closing: bool):
        selector = None
        r_fd = None
        w_fd = None
        stop_event = None
        try:
            selector = self.selector
            r_fd = self.r_fd
            w_fd = self.w_fd
            stop_event = self.stop_event
        except AttributeError:
            pass

        if selector is not None:
            if r_fd is not None and w_fd is not None:
                if stop_event is not None:
                    stop_event.set()
                if closing and self.is_alive() and threading.current_thread() is not self:
                    try:
                        self._wakeup()
                    except OSError:
                        pass
                    self.join()
                try:
                    selector.unregister(r_fd)
                except Exception:
                    pass
                for fd in (r_fd, w_fd):
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            try:
                selector.close()
            except Exception:
                pass

    def _wakeup(self):
        os.write(self.w_fd, b"x")

    def run(self):
        while not self.stop_event.is_set():
            events = self.selector.select()
            for key, _ in events:
                if key.fileobj == self.r_fd:
                    os.read(self.r_fd, 1024)
                    if self.stop_event.is_set():
                        return
                    self._apply_pending_changes()
                else:
                    state = key.data
                    try:
                        for event in state.input_device.read():
                            self._handle_event(state, event)
                    except Exception as e:
                        print(f"Error reading from device {state.physical.name} at {state.physical.path}: {e}")
                        self._remove_device_now(state)

    def add_device(self, physical: PhysicalDevice):
        with self.lock:
            self.pending_add[physical.path] = physical
            self.pending_remove.pop(physical.path, None)
        self._wakeup()

    def remove_device(self, physical: PhysicalDevice):
        with self.lock:
            self.pending_remove[physical.path] = physical
            self.pending_add.pop(physical.path, None)
        self._wakeup()

    def _apply_pending_changes(self):
        with self.lock:
            to_add = self.pending_add
            self.pending_add = {}
            to_remove = self.pending_remove
            self.pending_remove = {}
        
        for physical in to_add.values():
            state = self._get_device_state(physical.path)
            if state is not None:
                continue
            self._add_device_now(physical)

        for physical in to_remove.values():
            state = self._get_device_state(physical.path)
            if state is not None:
                self._remove_device_now(state)

    def _get_device_state(self, path: str) -> DeviceState | None:
        with self.lock:
            return self.devices.get(path)

    def _add_device_now(self, physical: PhysicalDevice):
        try:
            input_device = InputDevice(physical.path)
            uinput_device = UInput.from_device(input_device, name=f"{physical.name} Remapped")
            state = DeviceState(physical, input_device, uinput_device)
            self.selector.register(input_device, selectors.EVENT_READ, data=state)
            with self.lock:
                self.devices[physical.path] = state
            print(f"Added device: {physical.name} at {physical.path}")
        except OSError as e:
            print(f"Failed to add device {physical.name} at {physical.path}: {e}")

    def _remove_device_now(self, state: DeviceState):
        self.selector.unregister(state.input_device)
        state.input_device.close()
        state.uinput_device.close()
        with self.lock:
            self.devices.pop(state.physical.path, None)
        print(f"Removed device: {state.physical.name} at {state.physical.path}")

    def _handle_event(self, state: DeviceState, event: evdev.InputEvent):
        type = event.type
        code = event.code
        val = event.value

        if type == e.EV_ABS:
            if code == e.ABS_Z:
                code = e.ABS_Y
                val = int(127.5 - (255 - val) / 2)
            elif code == e.ABS_RZ:
                code = e.ABS_Y
                val = int(127.5 + (255 - val) / 2)
            elif code == e.ABS_Y:
                return # Skip the original clutch input

        # print(f"Send event: type={type}, code={code}, value={val}")
        state.uinput_device.write(type, code, val)
        state.uinput_device.syn()

    def list_devices(self) -> dict[PhysicalDevice, bool]:
        result = {}
        with self.lock:
            active_paths = set(self.devices.keys())

        for path in evdev.list_devices():
            try:
                physical = InputDevice(path)

                if 'Logitech G' in physical.name and 'Remapped' not in physical.name:
                    result[PhysicalDevice(path=path, name=physical.name)] = path in active_paths

                physical.close()
            except OSError:
                pass

        return dict(sorted(result.items(), key=lambda item: item[0].path))
