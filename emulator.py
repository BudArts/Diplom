import random
import time
import math

class EmulatorDevice:
    def __init__(self):
        self.enabled = {1: False, 2: False}
        self.set_currents = {1: 0, 2: 0}
        self.port = "EMULATOR"
        self.nominal_voltage = {1: 15.0, 2: -15.0}
        self.voltage_tolerance = 0.01
        self.ambient_temp = 25.0
        self.radiator_temp = {1: 25.0, 2: 25.0}
        self.thermal_resistance = 5.0
        self.thermal_time_constant = 30.0
        self.is_faulty = None
        self.fault_manifest_time = None
        self.power_on_time = None
        self._last_time = {1: 0, 2: 0}

    def set_module_voltages(self, v1, v2):
        self.nominal_voltage[1] = v1
        self.nominal_voltage[2] = v2

    def connect(self, port):
        print(f"Эмулятор: подключение к {port}")
        self.is_faulty = random.choice([True, False])
        print(f"Эмулятор: режим {'ПРЕДОТКАЗНЫЙ' if self.is_faulty else 'НОРМАЛЬНЫЙ'}")
        self.reset_state()
        return True

    def disconnect(self):
        print("Эмулятор: отключение")
        self.is_faulty = None
        self.fault_manifest_time = None
        self.power_on_time = None

    def reset_state(self):
        self.enabled = {1: False, 2: False}
        self.set_currents = {1: 0, 2: 0}
        self.radiator_temp = {1: self.ambient_temp, 2: self.ambient_temp}
        self.power_on_time = None
        self.fault_manifest_time = None
        self._last_time = {1: time.time(), 2: time.time()}

    def randomize_fault(self):
        self.is_faulty = random.choice([True, False])
        print(f"Эмулятор: новый режим {'ПРЕДОТКАЗНЫЙ' if self.is_faulty else 'НОРМАЛЬНЫЙ'}")
        self.reset_state()
        return self.is_faulty

    def set_channel(self, channel, current_ma, mode="CC"):
        if mode == "CC":
            self.enabled[channel] = True
            self.set_currents[channel] = current_ma
        else:
            self.enabled[channel] = False
            self.set_currents[channel] = 0
        print(f"Эмулятор: канал {channel}, ток={current_ma} мА")
        return True

    def power_module(self, on_off):
        if on_off:
            self.power_on_time = time.time()
            if self.is_faulty:
                delay = random.uniform(3, 10)   # скачки начнутся через 3-10 секунд
                self.fault_manifest_time = self.power_on_time + delay
                print(f"Эмулятор (предотказ): скачки через {delay:.1f} с")
            else:
                self.fault_manifest_time = None
            print("Эмулятор: питание ВКЛ")
        else:
            self.power_on_time = None
            self.fault_manifest_time = None
            print("Эмулятор: питание ВЫКЛ")
        return True

    def get_data(self):
        now = time.time()
        current_temp = self.ambient_temp
        data = {'i1':0,'u1':0,'t1':0,'i2':0,'u2':0,'t2':0,'t3':current_temp,'flags':0}
        fault_active = (self.is_faulty and self.fault_manifest_time is not None and
                        now > self.fault_manifest_time and self.power_on_time is not None)

        for ch in [1,2]:
            if not self.enabled.get(ch, False):
                data[f'i{ch}'] = 0
                if self.power_on_time is not None:
                    u_nom = abs(self.nominal_voltage[ch])
                    elapsed = now - self.power_on_time
                    startup_delay = 0.5 if current_temp >=0 else 2.0 + (0-current_temp)*0.1
                    if elapsed < startup_delay:
                        ratio = elapsed / startup_delay
                        u_out = u_nom * (1.0 - math.exp(-ratio*5))
                    else:
                        u_out = u_nom
                    if fault_active and random.random()<0.3:
                        u_out *= (1 + random.uniform(-0.5,0.5))
                    elif not fault_active:
                        u_out += random.uniform(-0.01*u_nom, 0.01*u_nom)
                    if self.nominal_voltage[ch] < 0:
                        u_out = -u_out
                    data[f'u{ch}'] = int(u_out*1000)
                else:
                    data[f'u{ch}'] = 0
                data[f't{ch}'] = self.radiator_temp[ch]
                continue

            set_i = self.set_currents[ch]
            if fault_active and random.random()<0.3:
                actual_i = int(set_i * (1 + random.uniform(-0.35,0.35)))
                actual_i = max(0, actual_i)
            else:
                actual_i = set_i
            data[f'i{ch}'] = actual_i
            i_a = actual_i/1000.0

            if self.power_on_time is not None:
                u_nom = abs(self.nominal_voltage[ch])
                elapsed = now - self.power_on_time
                startup_delay = 0.5 if current_temp>=0 else 2.0 + (0-current_temp)*0.1
                if elapsed < startup_delay:
                    ratio = elapsed / startup_delay
                    u_out = u_nom * (1.0 - math.exp(-ratio*5))
                else:
                    u_out = u_nom

                if fault_active:
                    u_out -= i_a * 0.35   # более заметное падение
                else:
                    u_out -= i_a * 0.01

                if fault_active:
                    if random.random()<0.3:
                        u_out *= (1 + random.uniform(-0.5,0.5))
                    if random.random()<0.02:
                        u_out *= random.uniform(0.3,0.7)
                else:
                    u_out += random.uniform(-0.005*u_nom, 0.005*u_nom)

                if self.nominal_voltage[ch] < 0:
                    u_out = -u_out
                data[f'u{ch}'] = int(u_out*1000)
            else:
                data[f'u{ch}'] = 0

            power_w = i_a * abs(data[f'u{ch}']/1000.0)
            dt = now - self._last_time.get(ch, now)
            if dt > 0.1:
                t_rad = self.radiator_temp[ch]
                t_new = t_rad + (power_w*self.thermal_resistance - (t_rad-current_temp))*dt/self.thermal_time_constant
                if fault_active and random.random()<0.15:
                    t_new += random.uniform(8,20)
                self.radiator_temp[ch] = max(current_temp, min(100, t_new))
                self._last_time[ch] = now
            data[f't{ch}'] = round(self.radiator_temp[ch],1)
            if self.radiator_temp[ch] > 85:
                data['flags'] |= (1 << (ch-1))
        return data

    def stop(self):
        self.enabled = {1:False,2:False}
        self.set_currents = {1:0,2:0}
        self.fault_manifest_time = None
        return True

    @staticmethod
    def list_ports():
        return ["EMULATOR"]