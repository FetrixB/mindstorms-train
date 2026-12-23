"""A little line-following train with a Christmas tune."""

import time

import hub as hub_api
from mindstorms import ColorSensor, MSHub
from mindstorms.control import wait_for_seconds


hub = MSHub()
motor_a = hub_api.port.A.motor
motor_b = hub_api.port.B.motor
track_sensor = ColorSensor('C')

# Tune these values to match the color and brightness of the track.
TARGET = 27.0
KP = 0.8
KI = 0.01
KD = 0.008
BASE_SPEED = 37
MAX_STEERING = 7
DIRECTION = -1
LOOP_DELAY = 0.01

# We Wish You a Merry Christmas (MIDI notes, duration, pause).
SONG = [
    (62, 300, 80),
    (67, 450, 60), (67, 220, 50), (69, 220, 50), (67, 350, 60), (66, 350, 60),
    (64, 450, 60), (72, 220, 50), (64, 450, 100),
    (69, 350, 60), (69, 220, 50), (71, 220, 50), (69, 350, 60), (67, 450, 100),
    (66, 350, 60), (62, 350, 60), (66, 450, 100),
    (71, 350, 60), (71, 220, 50), (72, 220, 50), (71, 350, 60), (69, 450, 100),
    (67, 350, 60), (64, 350, 60), (62, 350, 60), (62, 450, 100),
    (64, 350, 60), (69, 350, 60), (66, 450, 100),
    (67, 350, 80), (62, 350, 80),
    (67, 250, 50), (67, 250, 50), (67, 450, 80),
    (66, 250, 50), (66, 450, 80),
    (67, 250, 50), (66, 250, 50), (64, 450, 80),
    (62, 350, 80), (69, 350, 80),
    (71, 250, 50), (69, 250, 50), (69, 250, 50), (67, 250, 50), (67, 450, 80),
    (74, 250, 50), (74, 250, 50), (74, 450, 80),
    (64, 350, 80), (69, 350, 80), (66, 450, 80), (67, 800, 300),
]

integral = 0.0
last_error = 0.0
filtered_derivative = 0.0
last_turn_direction = 1
last_control_time = time.ticks_ms()

song_index = 0
music_phase = 0
music_deadline = time.ticks_ms()
hub.speaker.stop()

while True:
    now = time.ticks_ms()
    dt_ms = time.ticks_diff(now, last_control_time)
    dt = dt_ms / 1000.0
    if dt <= 0 or dt > 0.1:
        dt = 0.02
    last_control_time = now

    # Follow the dark rail line. PID correction controls the train's steering.
    light = track_sensor.get_reflected_light()
    error = TARGET - light
    integral += error * dt
    integral = max(-20, min(20, integral))

    raw_derivative = (error - last_error) / dt
    filtered_derivative = 0.7 * filtered_derivative + 0.3 * raw_derivative
    correction = KP * error + KI * integral + KD * filtered_derivative

    steering = int(DIRECTION * correction)
    steering = max(-MAX_STEERING, min(MAX_STEERING, steering))

    # Remember which way to search if the sensor moves onto the bright floor.
    if abs(steering) >= 2:
        last_turn_direction = 1 if steering > 0 else -1
    if light > 55:
        steering = last_turn_direction * MAX_STEERING

    speed = BASE_SPEED
    # The polarity test showed A+/B- drives backward, so invert both for forward.
    # Keep the inner wheel at 30% while steering so it still turns under load.
    motor_a.pwm(-max(30, min(100, speed - steering)))
    motor_b.pwm(max(30, min(100, speed + steering)))
    last_error = error

    # Play the song without blocking track following between notes.
    now = time.ticks_ms()
    if time.ticks_diff(now, music_deadline) >= 0:
        note, duration, pause = SONG[song_index]
        if music_phase == 0:
            hub.speaker.start_beep(note)
            music_phase = 1
            music_deadline = time.ticks_add(now, duration)
        elif music_phase == 1:
            hub.speaker.stop()
            music_phase = 2
            music_deadline = time.ticks_add(now, pause)
        else:
            song_index = (song_index + 1) % len(SONG)
            music_phase = 0

    wait_for_seconds(LOOP_DELAY)
