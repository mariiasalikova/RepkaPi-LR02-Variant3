"""Repka Pi 3: BOARD digital outputs, hardware PWM0 on pin 33."""
from pathlib import Path
import RepkaPi.GPIO as GPIO

def init_gpio():
    model=Path('/proc/device-tree/model').read_bytes().decode(errors='replace').lower()
    if 'repka' not in model or '3' not in model:
        raise RuntimeError('Unexpected board model: '+model)
    if not Path('/sys/class/pwm/pwmchip0/npwm').exists():
        raise RuntimeError('PWM0 unavailable; configure pinout 5 and reboot')
    if Path('/sys/class/pwm/pwmchip0/pwm0').exists():
        raise RuntimeError('PWM0 already exported; ask lab staff to check ownership')
    GPIO.setboard(GPIO.REPKAPI3)
    GPIO.setmode(GPIO.BOARD)

class DigitalOutput:
    def __init__(self,pin):
        self.pin=pin
        GPIO.setup(pin,GPIO.OUT,initial=GPIO.LOW)
    @property
    def value(self): return GPIO.input(self.pin)
    @value.setter
    def value(self,v): GPIO.output(self.pin,GPIO.HIGH if v else GPIO.LOW)
    def close(self):
        try: self.value=0
        finally: GPIO.cleanup(self.pin)

class Servo:
    def __init__(self):
        self.pwm=GPIO.PWM_A(0,0,50,7.5)
        try: self.pwm.start_pwm()
        except Exception:
            self.pwm.pwm_close(); raise
        self._angle=0
    @property
    def angle(self): return self._angle
    @angle.setter
    def angle(self,a):
        a=max(-45,min(45,float(a)))
        self.pwm.duty_cycle(7.5+a/36)
        self._angle=a
    def close(self):
        try: self.pwm.stop_pwm()
        finally: self.pwm.pwm_close()
