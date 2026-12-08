import RepkaPi.GPIO as GPIO
import time

TRIG = 11
ECHO = 13

GPIO.setmode(GPIO.BOARD)
GPIO.setup(ECHO, GPIO.IN)
GPIO.setup(TRIG, GPIO.OUT)

try:
    GPIO.output(TRIG, GPIO.LOW)
    time.sleep(0.5)

    while True:
        GPIO.output(TRIG, GPIO.HIGH)
        time.sleep(0.00005)
        GPIO.output(TRIG, GPIO.LOW)

        deadline = time.monotonic() + 0.04

        while not GPIO.input(ECHO):
            if time.monotonic() > deadline:
                break
        else:
            start = time.monotonic()
            deadline = start + 0.04

            while GPIO.input(ECHO):
                if time.monotonic() > deadline:
                    break
            else:
                duration = time.monotonic() - start
                distance = duration * 17150
                print(f"Distance: {distance:.1f} cm")
                time.sleep(0.5)
                continue

        print("ECHO timeout")
        time.sleep(0.5)

finally:
    GPIO.cleanup()
