#device_comm

import serial
import serial.tools.list_ports
import threading
import time
import logging
import re

class PowerTesterDevice:
    """Драйвер для реального нагрузочного устройства"""
    def __init__(self, port=None, baudrate=115200, timeout=1.0):
        self.ser = None
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.lock = threading.Lock()
        self.logger = logging.getLogger(__name__)

    def connect(self, port):
        """Подключение к устройству и проверка связи"""
        try:
            self.ser = serial.Serial(port, self.baudrate, timeout=self.timeout)
            # Очистка буфера
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
            # Проверка связи
            with self.lock:
                self.ser.write(b"IDN\n")
                response = self._read_line()
                if "LOADER" in response or "OK" in response:
                    self.port = port
                    return True
                else:
                    self.ser.close()
                    return False
        except Exception as e:
            self.logger.error(f"Connection error: {e}")
            return False

    def disconnect(self):
        """Отключение и сброс устройства"""
        if self.ser and self.ser.is_open:
            try:
                self.send_command("STOP")
                time.sleep(0.1)
            except:
                pass
            self.ser.close()

    def _read_line(self, timeout=None):
        """Чтение строки с таймаутом"""
        if timeout is not None:
            old_timeout = self.ser.timeout
            self.ser.timeout = timeout
        else:
            old_timeout = None
        try:
            line = self.ser.readline().decode('utf-8', errors='ignore').strip()
            return line
        finally:
            if old_timeout is not None:
                self.ser.timeout = old_timeout

    def send_command(self, cmd, expect_response=True, retries=2):
        """Отправка команды и получение ответа (если ожидается)"""
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise ConnectionError("Device not connected")
            for attempt in range(retries):
                self.ser.reset_input_buffer()
                self.ser.write((cmd + "\n").encode())
                self.logger.debug(f"Send: {cmd}")
                if expect_response:
                    resp = self._read_line()
                    self.logger.debug(f"Recv: {resp}")
                    if resp == "OK" or (cmd.startswith("GET") and resp):
                        return resp
                    # Повтор при пустом ответе
                    if not resp and attempt < retries - 1:
                        time.sleep(0.05)
                        continue
                else:
                    return None
            raise TimeoutError(f"No response to command: {cmd}")

    def set_channel(self, channel, current_ma, mode="CC"):
        """Установка тока для канала (1 или 2)"""
        if mode == "CC":
            cmd = f"SET,{channel},CC,{current_ma}"
        else:  # OFF
            cmd = f"SET,{channel},OFF,0"
        resp = self.send_command(cmd)
        return resp == "OK"

    def power_module(self, on_off):
        """Включение/выключение питания испытуемого модуля (команда POWER,1 или POWER,0)"""
        cmd = f"POWER,{1 if on_off else 0}"
        resp = self.send_command(cmd)
        return resp == "OK"

    def get_data(self):
        """
        Запрос всех данных одним пакетом.
        Ожидаемый формат: I1=523,U1=14980,T1=45.2,I2=498,U2=-15020,T2=46.5,T3=23.1,FLAGS=0
        Возвращает словарь с ключами: i1, u1, t1, i2, u2, t2, t3, flags
        """
        resp = self.send_command("DATA")
        if not resp:
            return None
        # Парсинг
        data = {}
        pairs = resp.split(',')
        for pair in pairs:
            if '=' in pair:
                key, val = pair.split('=')
                key_lower = key.lower()
                if key_lower.startswith('i'):
                    data[key_lower] = int(float(val))
                elif key_lower.startswith('u'):
                    data[key_lower] = int(float(val))
                elif key_lower.startswith('t'):
                    data[key_lower] = float(val)
                else:
                    data[key_lower] = val
        # Приводим к единому формату
        return {
            'i1': data.get('i1', 0),
            'u1': data.get('u1', 0),
            't1': data.get('t1', 0.0),
            'i2': data.get('i2', 0),
            'u2': data.get('u2', 0),
            't2': data.get('t2', 0.0),
            't3': data.get('t3', 0.0),
            'flags': int(data.get('flags', 0))
        }

    def start_profile(self, profile_name):
        """Запуск предварительно загруженного профиля (если поддерживается)"""
        resp = self.send_command(f"PROFILE,{profile_name}")
        return resp == "OK"

    def stop(self):
        """Аварийная остановка: сброс тока, размыкание реле"""
        self.send_command("STOP", expect_response=False)
        return True

    @staticmethod
    def list_ports():
        return [port.device for port in serial.tools.list_ports.comports()]