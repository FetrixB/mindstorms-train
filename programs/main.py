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
KI = 0.005
KD = 0.012
BASE_SPEED = 36
MAX_STEERING = 20
DIRECTION = -1
LOST_LINE_LIGHT = 42
FOUND_LINE_LIGHT = 36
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
line_return_side = 1  # +1: turn toward A; -1: turn toward B.
line_lost = False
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

    # Continuously steer from reflected-light error.
    light = track_sensor.get_reflected_light()
    if not line_lost and light > LOST_LINE_LIGHT:
        line_lost = True
    elif line_lost and light < FOUND_LINE_LIGHT:
        line_lost = False

    error = TARGET - light
    raw_derivative = (error - last_error) / dt
    filtered_derivative = 0.8 * filtered_derivative + 0.2 * raw_derivative

    candidate_integral = max(-20, min(20, integral + error * dt))
    candidate_steering = DIRECTION * (
        KP * error + KI * candidate_integral + KD * filtered_derivative
    )
    # Anti-windup: integrate only when unsaturated or when error pulls steering
    # back toward the usable range.
    if (abs(candidate_steering) <= MAX_STEERING or
            candidate_steering * DIRECTION * error < 0):
        integral = candidate_integral

    steering = DIRECTION * (
        KP * error + KI * integral + KD * filtered_derivative
    )
    steering = max(-MAX_STEERING, min(MAX_STEERING, int(steering)))

    # Keep the last valid direction toward the line before entering the bright floor.
    if not line_lost and light < LOST_LINE_LIGHT and abs(steering) >= 3:
        line_return_side = 1 if steering > 0 else -1

    if line_lost:
        # A single sensor cannot tell left from right on blank floor. Use the
        # last signed PID correction as the estimate, and search with a forward arc.
        if line_return_side > 0:
            motor_a.pwm(-30)
            motor_b.pwm(50)
        else:
            motor_a.pwm(-50)
            motor_b.pwm(30)
        integral = 0.0
        filtered_derivative = 0.0
    else:
        speed = BASE_SPEED - int(abs(steering) * 0.25)
        # A+/B- drives backward; reverse both and keep the inner wheel powered.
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
