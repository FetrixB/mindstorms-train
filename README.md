# Mindstorms Base

Run LEGO MINDSTORMS Robot Inventor Python programs on a hub over Bluetooth, without the LEGO app. The uploader uses macOS Bluetooth; hub programs use the original LEGO firmware and `mindstorms` API.

## Setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the macOS Command Line Tools (`xcode-select --install`). Turn on and pair the hub, then run:

```sh
make setup
make info
make list
```

## Run

Edit `programs/main.py`, then run:

```sh
make run
```

This uploads and starts the program in slot 1, replacing anything already there. Use `make run SLOT=2` for another slot, and `make stop` to stop a running program. Run `make help` for more options.

After starting the program, `make run` logs hub telemetry for 10 seconds by default, including motor speed, encoder angle, PWM, and the color sensor's reflected-light reading. Set `MONITOR_SECONDS=0` to keep monitoring until Ctrl-C; this stops the monitor but leaves the hub program running. Use `MONITOR_INTERVAL=0.5` to change the log interval.
