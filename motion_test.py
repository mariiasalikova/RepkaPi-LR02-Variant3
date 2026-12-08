import RepkaPi.GPIO as GPIO
import time

TRIG = 11
ECHO = 13
LED = 15
THRESHOLD = 5.0

GPIO.setmode(GPIO.BOARD)
GPIO.setup(ECHO, GPIO.IN)
GPIO.setup(TRIG, GPIO.OUT)
GPIO.setup(LED, GPIO.OUT)
GPIO.output(TRIG, GPIO.LOW)
GPIO.output(LED, GPIO.LOW)

def measure():
    if GPIO.input(ECHO):
        return None

    GPIO.output(TRIG, GPIO.HIGH)
    time.sleep(0.00005)
    GPIO.output(TRIG, GPIO.LOW)

    deadline = time.monotonic() + 0.04
    while not GPIO.input(ECHO):
        if time.monotonic() > deadline:
            return None

    start = time.monotonic()

    while GPIO.input(ECHO):
        if time.monotonic() - start > 0.04:
            return None

    distance = (time.monotonic() - start) * 17150
    return distance if 2 <= distance <= 400 else None

previous = None
last_motion = 0

try:
    time.sleep(0.5)

    while True:
        distance = measure()

        if distance is None:
            print("Invalid measurement")
            previous = None
        else:
            if previous is not None:
                if abs(distance - previous) > THRESHOLD:
                    last_motion = time.monotonic()

            previous = distance

        motion = time.monotonic() - last_motion < 3
        GPIO.output(LED, GPIO.HIGH if motion else GPIO.LOW)

        if distance is not None:
            print(f"Distance: {distance:.1f} cm | Motion: {motion}")

        time.sleep(0.2)

finally:
    GPIO.output(LED, GPIO.LOW)
    GPIO.cleanup()
