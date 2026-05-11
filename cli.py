#!/usr/bin/env python3

import evdev
from evdev import InputDevice, UInput, ecodes as e

def main():
    devices = [InputDevice(path) for path in evdev.list_devices()]

    physical = None
    for device in devices:
        if 'Logitech G' in device.name and 'Remapped' not in device.name:
            physical = device
            break

    if physical is None:
        print("Logitech G device not found.")
        return

    print(f"Found Logitech G device: {physical.name} at {physical.path}")

    # Create a virtual input device to send events to the system
    ui = UInput.from_device(physical, name=f"{physical.name} Remapped")

    try:
        for event in physical.read_loop():
            # print(f"Event: {event}")

            type = event.type
            code = event.code
            val = event.value

            if type == e.EV_ABS:
                # Steering wheel
                # e.ABS_X
                # Pedals
                # e.ABS_Y: Clutch
                # e.ABS_RZ: Brake
                # e.ABS_Z: Accelerator

                if code == e.ABS_Z:
                    code = e.ABS_Y
                    val = int(127.5 - (255 - val) / 2)
                elif code == e.ABS_RZ:
                    code = e.ABS_Y
                    val = int(127.5 + (255 - val) / 2)
                elif code == e.ABS_Y:
                    continue # Skip the original clutch input

            send_event(ui, type, code, val)

    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        ui.close()

def send_event(ui, type, code, val):
    # print(f"Send event: type={type}, code={code}, value={val}")
    ui.write(type, code, val)
    ui.syn()

if __name__ == "__main__":
    main()
