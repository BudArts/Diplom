import sys
import time
from datetime import datetime
import pandas as pd
import numpy as np
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                               QPushButton, QLabel, QComboBox, QSpinBox,
                               QDoubleSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QGroupBox, QFileDialog, QMessageBox,
                               QStatusBar, QLineEdit, QTextEdit, QRadioButton,
                               QScrollArea, QApplication, QHeaderView)
from PySide6.QtCore import QTimer, Qt
import matplotlib
matplotlib.use('QtAgg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

USE_EMULATOR = True
if USE_EMULATOR:
    from emulator import EmulatorDevice as PowerTesterDevice
else:
    from device_comm import PowerTesterDevice

from report_generator import ReportGenerator

MODULES_DB = {
    "TEN 5-4823": {"name": "TEN 5-4823", "v_nom": 15, "i_nom": 165, "v_tolerance": 0.05, "polarity": "bipolar", "notes": "28% отказов"},
    "TEN 5-4813": {"name": "TEN 5-4813", "v_nom": 15, "i_nom": 330, "v_tolerance": 0.05, "polarity": "unipolar", "notes": "16% отказов"},
    "TEN 5-4811": {"name": "TEN 5-4811", "v_nom": 5, "i_nom": 1000, "v_tolerance": 0.05, "polarity": "unipolar", "notes": "8% отказов"},
    "TEN 10-4813": {"name": "TEN 10-4813", "v_nom": 15, "i_nom": 670, "v_tolerance": 0.05, "polarity": "unipolar", "notes": "12% отказов"},
    "TEN 3-4813": {"name": "TEN 3-4813", "v_nom": 15, "i_nom": 200, "v_tolerance": 0.05, "polarity": "unipolar", "notes": "4% отказов"},
    "VRB 4805 ZP-6WR3 (MORNSUN)": {"name": "VRB 4805 ZP-6WR3", "v_nom": 5, "i_nom": 1200, "v_tolerance": 0.03, "polarity": "unipolar", "notes": "Аналог"},
    "TMR 1-4811": {"name": "TMR 1-4811", "v_nom": 5, "i_nom": 200, "v_tolerance": 0.05, "polarity": "unipolar", "notes": "БС-ДПС-5"}
}

class TesterGUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.device = None
        self.is_running = False
        self.measurement_buffer = []
        self.profile_points = []
        self.profile_index = 0
        self.profile_start_time = 0
        self.current_test_name = ""
        self.current_module_ref = None
        self.last_conclusion = ""
        self.startup_time_value = None
        self.ripple_values = {1: [], 2: []}
        self.initUI()
        self.initTimers()

    def initUI(self):
        self.setWindowTitle("Система диагностики модулей питания (Климатическая камера + нагрузка)")
        self.setGeometry(100, 100, 1500, 900)
        self.setMinimumWidth(1200)
        self.setMaximumWidth(1800)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)

        # Панель подключения
        control_panel = QHBoxLayout()
        self.com_port_combo = QComboBox()
        self.refresh_ports_btn = QPushButton("Обновить порты")
        self.connect_btn = QPushButton("Подключиться")
        self.connect_btn.setStyleSheet("background-color: lightgreen")
        self.status_label = QLabel("Не подключено")
        control_panel.addWidget(QLabel("COM-порт:"))
        control_panel.addWidget(self.com_port_combo)
        control_panel.addWidget(self.refresh_ports_btn)
        control_panel.addWidget(self.connect_btn)
        control_panel.addWidget(self.status_label)
        control_panel.addStretch()

        # Выбор модуля
        module_group = QGroupBox("Выбор типа модуля")
        module_layout = QHBoxLayout()
        self.module_combo = QComboBox()
        self.module_combo.addItem("-- Выберите модуль --")
        for mod_name in MODULES_DB.keys():
            self.module_combo.addItem(mod_name)
        self.module_combo.currentIndexChanged.connect(self.on_module_selected)
        module_layout.addWidget(QLabel("Модуль:"))
        module_layout.addWidget(self.module_combo)
        self.power_btn = QPushButton("Подать питание на модуль")
        self.power_btn.setCheckable(True)
        self.power_btn.setChecked(False)
        module_layout.addWidget(self.power_btn)
        module_layout.addStretch()
        module_group.setLayout(module_layout)

        # Режим испытания
        mode_group = QGroupBox("Режим испытания")
        mode_layout = QHBoxLayout()
        self.static_radio = QRadioButton("Статический (постоянный ток)")
        self.profile_radio = QRadioButton("Динамический профиль")
        self.static_radio.setChecked(True)
        mode_layout.addWidget(self.static_radio)
        mode_layout.addWidget(self.profile_radio)
        mode_group.setLayout(mode_layout)

        # Статические параметры
        static_group = QGroupBox("Статические параметры")
        params_layout = QHBoxLayout()
        self.test_name_edit = QLineEdit()
        self.test_name_edit.setPlaceholderText("Название теста")
        params_layout.addWidget(QLabel("Название:"))
        params_layout.addWidget(self.test_name_edit)
        self.channel_combo = QComboBox()
        self.channel_combo.addItems(["Канал 1 (+15В)", "Канал 2 (-15В)", "Оба канала"])
        params_layout.addWidget(QLabel("Канал:"))
        params_layout.addWidget(self.channel_combo)
        self.current_spin = QSpinBox()
        self.current_spin.setRange(0, 1000)
        self.current_spin.setSuffix(" мА")
        self.current_spin.setValue(500)
        params_layout.addWidget(QLabel("Ток:"))
        params_layout.addWidget(self.current_spin)
        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.1, 3600)
        self.duration_spin.setSuffix(" сек")
        self.duration_spin.setValue(60)   # увеличенная длительность для появления скачков
        params_layout.addWidget(QLabel("Длительность:"))
        params_layout.addWidget(self.duration_spin)
        static_group.setLayout(params_layout)

        # Динамический профиль
        profile_group = QGroupBox("Динамический профиль")
        profile_layout = QVBoxLayout()
        self.profile_edit = QTextEdit()
        self.profile_edit.setPlainText("# Профиль: время(с), ток_канал1(мА), ток_канал2(мА)\n0,0,0\n10,500,0\n30,500,0\n31,0,0")
        self.profile_edit.setMaximumHeight(120)
        load_profile_btn = QPushButton("Загрузить из CSV")
        load_profile_btn.clicked.connect(self.load_profile_file)
        save_profile_btn = QPushButton("Сохранить профиль")
        save_profile_btn.clicked.connect(self.save_profile_file)
        profile_btns = QHBoxLayout()
        profile_btns.addWidget(load_profile_btn)
        profile_btns.addWidget(save_profile_btn)
        profile_layout.addWidget(self.profile_edit)
        profile_layout.addLayout(profile_btns)
        profile_group.setLayout(profile_layout)

        # Кнопки управления
        self.start_btn = QPushButton("Старт измерений")
        self.start_btn.setEnabled(False)
        self.stop_btn = QPushButton("Стоп (аварийный)")
        self.stop_btn.setEnabled(False)
        self.startup_test_btn = QPushButton("Тест холодного запуска")
        self.startup_test_btn.setEnabled(False)

        # Метка результата
        self.result_label = QLabel("Результат: не выполнено")
        self.result_label.setAlignment(Qt.AlignCenter)
        self.result_label.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 5px;")
        self.result_label.setMinimumHeight(50)

        reset_zoom_btn = QPushButton("Сбросить масштаб графиков")
        reset_zoom_btn.clicked.connect(self.reset_plot_zoom)

        # Климатическая камера
        temp_group = QGroupBox("Управление климатической камерой")
        temp_layout = QHBoxLayout()
        self.temp_setpoint = QDoubleSpinBox()
        self.temp_setpoint.setRange(-40, 85)
        self.temp_setpoint.setValue(25)
        self.temp_setpoint.setSuffix(" °C")
        self.set_temp_btn = QPushButton("Установить температуру")
        self.temp_status = QLabel("Текущая: -- °C")
        temp_layout.addWidget(QLabel("Заданная температура:"))
        temp_layout.addWidget(self.temp_setpoint)
        temp_layout.addWidget(self.set_temp_btn)
        temp_layout.addWidget(self.temp_status)
        temp_group.setLayout(temp_layout)

        # Вкладки
        self.tab_widget = QTabWidget()
        self.graph_tab = QWidget()
        graph_layout = QVBoxLayout(self.graph_tab)
        self.figure = Figure(figsize=(14, 8), dpi=100)
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumSize(900, 500)
        scroll_canvas = QScrollArea()
        scroll_canvas.setWidgetResizable(True)
        scroll_canvas.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_canvas.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_canvas.setWidget(self.canvas)
        graph_layout.addWidget(scroll_canvas)
        self.tab_widget.addTab(self.graph_tab, "Графики")

        self.data_tab = QWidget()
        data_layout = QVBoxLayout(self.data_tab)
        self.data_table = QTableWidget()
        self.data_table.setColumnCount(6)
        self.data_table.setHorizontalHeaderLabels(["Время (с)", "Канал", "Ток (мА)", "Напряжение (В)", "Темп.рад.(°C)", "Темп.камеры(°C)"])
        data_layout.addWidget(self.data_table)
        self.tab_widget.addTab(self.data_tab, "Таблица измерений")

        report_btn = QPushButton("Сформировать отчёт (PDF/Excel)")
        report_btn.clicked.connect(self.generate_report)

        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)

        # Сборка прокрутки
        scroll_layout.addLayout(control_panel)
        scroll_layout.addWidget(module_group)
        scroll_layout.addWidget(mode_group)
        scroll_layout.addWidget(static_group)
        scroll_layout.addWidget(profile_group)
        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.start_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addWidget(self.startup_test_btn)
        scroll_layout.addLayout(btn_layout)
        scroll_layout.addWidget(self.result_label)
        scroll_layout.addWidget(reset_zoom_btn)
        scroll_layout.addWidget(temp_group)
        scroll_layout.addWidget(self.tab_widget)
        scroll_layout.addWidget(report_btn)
        scroll_layout.addStretch()

        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll)

        # Сигналы
        self.refresh_ports_btn.clicked.connect(self.refresh_ports)
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.start_btn.clicked.connect(self.start_test)
        self.stop_btn.clicked.connect(self.stop_test)
        self.startup_test_btn.clicked.connect(self.startup_test)
        self.set_temp_btn.clicked.connect(self.set_temperature)
        self.power_btn.clicked.connect(self.on_power_toggle)
        self.static_radio.toggled.connect(self.on_test_mode_changed)
        self.profile_radio.toggled.connect(self.on_test_mode_changed)

        self.refresh_ports()
        self.on_test_mode_changed()

    def initTimers(self):
        self.plot_timer = QTimer()
        self.plot_timer.timeout.connect(self.update_plots)
        self.plot_timer.start(500)
        self.data_timer = None

    def on_test_mode_changed(self):
        is_static = self.static_radio.isChecked()
        self.current_spin.setEnabled(is_static)
        self.duration_spin.setEnabled(is_static)
        self.channel_combo.setEnabled(is_static)
        self.profile_edit.setEnabled(not is_static)

    def on_module_selected(self, index):
        if index <= 0:
            self.current_module_ref = None
            return
        mod_name = self.module_combo.currentText()
        mod = MODULES_DB[mod_name]
        self.current_spin.setValue(mod["i_nom"])
        if mod["polarity"] == "bipolar":
            self.channel_combo.setCurrentIndex(2)
        else:
            self.channel_combo.setCurrentIndex(0)
        self.duration_spin.setValue(60)
        self.statusBar.showMessage(f"Выбран {mod_name}: {mod['v_nom']} В, {mod['i_nom']} мА, {mod['notes']}", 5000)
        self.current_module_ref = mod
        if USE_EMULATOR and self.device is not None:
            v = mod["v_nom"]
            if mod["polarity"] == "bipolar":
                self.device.set_module_voltages(v, -v)
            else:
                self.device.set_module_voltages(v, 0.0)

    def refresh_ports(self):
        ports = PowerTesterDevice.list_ports()
        self.com_port_combo.clear()
        self.com_port_combo.addItems(ports)

    def toggle_connection(self):
        if self.device is None:
            port = self.com_port_combo.currentText()
            if not port and not USE_EMULATOR:
                QMessageBox.warning(self, "Ошибка", "Выберите COM-порт")
                return
            self.device = PowerTesterDevice()
            if self.device.connect(port):
                self.status_label.setText(f"Подключено к {port}")
                self.status_label.setStyleSheet("color: green")
                self.connect_btn.setText("Отключить")
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(True)
                self.startup_test_btn.setEnabled(True)
                if USE_EMULATOR and hasattr(self.device, 'is_faulty'):
                    if self.device.is_faulty:
                        self.statusBar.showMessage("Эмулятор: режим ПРЕДОТКАЗНЫЙ", 5000)
                    else:
                        self.statusBar.showMessage("Эмулятор: режим НОРМАЛЬНЫЙ", 5000)
                if self.current_module_ref:
                    v = self.current_module_ref["v_nom"]
                    if self.current_module_ref["polarity"] == "bipolar":
                        self.device.set_module_voltages(v, -v)
                    else:
                        self.device.set_module_voltages(v, 0.0)
            else:
                QMessageBox.critical(self, "Ошибка", "Не удалось связаться")
                self.device = None
        else:
            self.stop_test()
            self.device.disconnect()
            self.device = None
            self.status_label.setText("Не подключено")
            self.status_label.setStyleSheet("color: red")
            self.connect_btn.setText("Подключиться")
            self.start_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.startup_test_btn.setEnabled(False)

    def on_power_toggle(self, checked):
        if self.device:
            self.device.power_module(checked)
            self.statusBar.showMessage("Питание модуля " + ("включено" if checked else "выключено"), 2000)

    def load_profile_file(self):
        fname, _ = QFileDialog.getOpenFileName(self, "Загрузить профиль", "", "CSV files (*.csv);;Text files (*.txt)")
        if fname:
            with open(fname, 'r', encoding='utf-8') as f:
                self.profile_edit.setPlainText(f.read())

    def save_profile_file(self):
        fname, _ = QFileDialog.getSaveFileName(self, "Сохранить профиль", "", "CSV files (*.csv)")
        if fname:
            with open(fname, 'w', encoding='utf-8') as f:
                f.write(self.profile_edit.toPlainText())

    def parse_profile(self):
        lines = self.profile_edit.toPlainText().strip().splitlines()
        points = []
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.replace(',', ' ').split()
            if len(parts) >= 3:
                try:
                    t = float(parts[0])
                    i1 = int(float(parts[1]))
                    i2 = int(float(parts[2]))
                    points.append((t, i1, i2))
                except:
                    pass
        return sorted(points, key=lambda x: x[0])

    def start_test(self):
        if not self.device:
            QMessageBox.warning(self, "Предупреждение", "Устройство не подключено")
            return

        if USE_EMULATOR and hasattr(self.device, 'randomize_fault'):
            self.device.randomize_fault()
            self.statusBar.showMessage("Эмулятор: режим " + ("ПРЕДОТКАЗНЫЙ (будут скачки)" if self.device.is_faulty else "НОРМАЛЬНЫЙ"), 5000)

        if USE_EMULATOR and self.current_module_ref:
            v = self.current_module_ref["v_nom"]
            if self.current_module_ref["polarity"] == "bipolar":
                self.device.set_module_voltages(v, -v)
            else:
                self.device.set_module_voltages(v, 0.0)

        self.device.power_module(False)
        time.sleep(0.2)
        self.device.power_module(True)
        self.power_btn.setChecked(True)

        self.is_running = True
        self.measurement_buffer = []
        self.ripple_values = {1: [], 2: []}
        self.current_test_name = self.test_name_edit.text() or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.start_time = time.time()
        self.profile_index = 0
        self.profile_points = []

        self.result_label.setText("Измерения выполняются...")
        self.result_label.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 5px; background-color: #EEEEEE; color: black; border: 1px solid gray; border-radius: 5px;")
        self.statusBar.setStyleSheet("")

        if self.static_radio.isChecked():
            channel_mode = self.channel_combo.currentIndex()
            current_ma = self.current_spin.value()
            if channel_mode in [0, 2]:
                self.device.set_channel(1, current_ma, "CC")
            if channel_mode in [1, 2]:
                self.device.set_channel(2, current_ma, "CC")
            duration = self.duration_spin.value()
            if duration > 0:
                QTimer.singleShot(int(duration * 1000), self.stop_test)
        else:
            self.profile_points = self.parse_profile()
            if not self.profile_points:
                QMessageBox.warning(self, "Ошибка", "Профиль пуст")
                self.is_running = False
                return
            t0, i1, i2 = self.profile_points[0]
            if i1 >= 0:
                self.device.set_channel(1, i1, "CC" if i1>0 else "OFF")
            if i2 >= 0:
                self.device.set_channel(2, i2, "CC" if i2>0 else "OFF")
            self.profile_start_time = self.start_time
            self.profile_timer = QTimer()
            self.profile_timer.timeout.connect(self.update_profile)
            self.profile_timer.start(50)

        self.data_timer = QTimer()
        self.data_timer.timeout.connect(self.acquire_data)
        self.data_timer.start(100)
        self.statusBar.showMessage("Измерения запущены...")

    def update_profile(self):
        if not self.is_running or not self.profile_points:
            return
        now = time.time() - self.profile_start_time
        for idx in range(self.profile_index, len(self.profile_points)):
            t_target, i1, i2 = self.profile_points[idx]
            if now >= t_target:
                if i1 >= 0:
                    self.device.set_channel(1, i1, "CC" if i1>0 else "OFF")
                if i2 >= 0:
                    self.device.set_channel(2, i2, "CC" if i2>0 else "OFF")
                self.profile_index = idx + 1
            else:
                break
        if self.profile_index >= len(self.profile_points):
            self.stop_test()

    def acquire_data(self):
        if not self.is_running:
            return
        now = time.time() - self.start_time
        try:
            data = self.device.get_data()
            if data is None:
                return
            for ch in [1,2]:
                i = data[f'i{ch}']
                u = data[f'u{ch}']
                t_rad = data[f't{ch}']
                t_cam = data['t3']
                self.measurement_buffer.append({
                    'time': now, 'channel': ch,
                    'current_ma': i, 'voltage_mv': u,
                    'temp_rad': t_rad, 'temp_cam': t_cam
                })
                if ch not in self.ripple_values:
                    self.ripple_values[ch] = []
                self.ripple_values[ch].append(u)
                if len(self.ripple_values[ch]) > 50:
                    self.ripple_values[ch].pop(0)
            self.update_table()
        except Exception:
            pass

    def update_table(self):
        self.data_table.setRowCount(len(self.measurement_buffer))
        for row, rec in enumerate(self.measurement_buffer[-100:]):
            self.data_table.setItem(row, 0, QTableWidgetItem(f"{rec['time']:.2f}"))
            self.data_table.setItem(row, 1, QTableWidgetItem(str(rec['channel'])))
            self.data_table.setItem(row, 2, QTableWidgetItem(f"{rec['current_ma']:.1f}"))
            self.data_table.setItem(row, 3, QTableWidgetItem(f"{rec['voltage_mv']/1000:.3f}"))
            self.data_table.setItem(row, 4, QTableWidgetItem(f"{rec['temp_rad']:.1f}"))
            self.data_table.setItem(row, 5, QTableWidgetItem(f"{rec['temp_cam']:.1f}"))
        header = self.data_table.horizontalHeader()
        # Не вызываем resizeColumnsToContents, чтобы окно не расширялось
        for col in range(5):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.Stretch)

    def update_plots(self):
        if not self.measurement_buffer:
            return
        df = pd.DataFrame(self.measurement_buffer)
        if len(self.figure.axes) == 0:
            ax1 = self.figure.add_subplot(311)
            ax2 = self.figure.add_subplot(312)
            ax3 = self.figure.add_subplot(313)
        else:
            ax1, ax2, ax3 = self.figure.axes
            ax1.clear()
            ax2.clear()
            ax3.clear()
        for ch in df['channel'].unique():
            df_ch = df[df['channel'] == ch]
            ax1.plot(df_ch['time'], df_ch['current_ma'], label=f'Канал {ch} ток, мА')
            ax2.plot(df_ch['time'], df_ch['voltage_mv']/1000, label=f'Канал {ch} напряжение, В')
        ax3.plot(df['time'], df['temp_cam'], label='Температура камеры', color='blue')
        for ch in df['channel'].unique():
            df_ch = df[df['channel'] == ch]
            ax3.plot(df_ch['time'], df_ch['temp_rad'], label=f'Радиатор {ch}', linestyle='--')
        ax1.set_ylabel('Ток (мА)')
        ax1.legend()
        ax1.grid(True)
        ax2.set_ylabel('Напряжение (В)')
        ax2.legend()
        ax2.grid(True)
        ax3.set_xlabel('Время (с)')
        ax3.set_ylabel('Температура (°C)')
        ax3.legend()
        ax3.grid(True)
        self.figure.tight_layout()
        self.canvas.draw()

    def reset_plot_zoom(self):
        if self.measurement_buffer:
            self.update_plots()
        else:
            self.figure.clear()
            self.canvas.draw()

    def compute_ripple(self, voltage_list_mv):
        if len(voltage_list_mv) < 5:
            return 0.0
        recent = voltage_list_mv[-5:]
        return (max(recent) - min(recent)) / 1000.0

    def analyze_startup(self):
        if self.current_module_ref is None:
            return None
        v_nom = abs(self.current_module_ref['v_nom'])
        threshold = v_nom * 0.95
        for rec in self.measurement_buffer:
            if rec['current_ma'] > 0 and abs(rec['voltage_mv'] / 1000.0) >= threshold:
                return rec['time']
        return None

    def check_prefailure(self, df):
        if self.current_module_ref is None:
            return "Не выбран эталонный модуль для сравнения"

        # Исключаем переходный процесс (первые 2 секунды) для чистого анализа
        df_stable = df[df['time'] > 2.0]
        if df_stable.empty:
            return "Недостаточно данных для анализа (тест короче 2 секунд)"

        mod = self.current_module_ref
        v_nom = mod["v_nom"]
        v_tol = mod["v_tolerance"]
        v_min = v_nom * (1 - v_tol)
        v_max = v_nom * (1 + v_tol)

        active_channels = []
        for ch in df_stable['channel'].unique():
            if df_stable[df_stable['channel'] == ch]['current_ma'].mean() > 5:
                active_channels.append(ch)
        if not active_channels:
            return "Нет активных каналов для анализа"

        verdict = []
        for ch in active_channels:
            df_ch = df_stable[df_stable['channel'] == ch]
            v_mean = df_ch['voltage_mv'].mean() / 1000
            v_std = df_ch['voltage_mv'].std() / 1000
            v_min_actual = df_ch['voltage_mv'].min() / 1000
            v_max_actual = df_ch['voltage_mv'].max() / 1000

            if v_mean < v_min or v_mean > v_max:
                verdict.append(f"Канал {ch}: среднее напряжение {v_mean:.2f} В вне нормы ({v_min:.2f}-{v_max:.2f} В)")
            # Порог нестабильности – 2% от номинала
            if v_std > (v_nom * 0.02):
                verdict.append(f"Канал {ch}: нестабильность напряжения (σ={v_std:.3f} В) – возможны скачки")
            if v_min_actual < v_min * 0.95 or v_max_actual > v_max * 1.05:
                verdict.append(f"Канал {ch}: экстремальные значения напряжения {v_min_actual:.2f}-{v_max_actual:.2f} В")

            ripple = self.compute_ripple(self.ripple_values.get(ch, []))
            if ripple > 0.1:
                verdict.append(f"Канал {ch}: пульсации {ripple*1000:.1f} мВ превышают норму (100 мВ)")

            # Температурная зависимость (только для холодных условий)
            cold = df_ch[df_ch['temp_cam'] < 0]
            if not cold.empty:
                v_cold_mean = cold['voltage_mv'].mean() / 1000
                if abs(v_cold_mean - v_nom) / v_nom > v_tol * 1.2:
                    verdict.append(f"Канал {ch}: при низкой температуре напряжение {v_cold_mean:.2f} В – признак предотказа")

        # Анализ времени запуска (используем исходный df, не обрезанный)
        startup_time = self.analyze_startup()
        if startup_time is not None and startup_time > 3.0:
            verdict.append(f"Увеличенное время запуска: {startup_time:.1f} секунд (признак износа конденсаторов)")

        if not verdict:
            return "Модуль исправен, предотказных состояний не обнаружено"
        else:
            return "ПРЕДОТКАЗНОЕ СОСТОЯНИЕ: " + "; ".join(verdict)

    def stop_test(self):
        if not self.is_running:
            return
        self.is_running = False
        if hasattr(self, 'data_timer') and self.data_timer:
            self.data_timer.stop()
        if hasattr(self, 'profile_timer') and self.profile_timer:
            self.profile_timer.stop()
        if self.device:
            self.device.stop()
        if self.measurement_buffer:
            df = pd.DataFrame(self.measurement_buffer)
            conclusion = self.check_prefailure(df)
            self.last_conclusion = conclusion
            if "ПРЕДОТКАЗНОЕ" in conclusion:
                self.result_label.setText(f"⚠️ {conclusion}")
                self.result_label.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 5px; background-color: #FFEEEE; color: red; border: 1px solid red; border-radius: 5px;")
                self.statusBar.setStyleSheet("color: red; font-weight: bold;")
            else:
                self.result_label.setText(f"✅ {conclusion}")
                self.result_label.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 5px; background-color: #EEFFEE; color: green; border: 1px solid green; border-radius: 5px;")
                self.statusBar.setStyleSheet("color: green; font-weight: bold;")
            self.statusBar.showMessage(conclusion, 10000)
        else:
            self.last_conclusion = "Нет данных измерений"
            self.result_label.setText("❌ Нет данных измерений")
            self.result_label.setStyleSheet("font-size: 14pt; font-weight: bold; padding: 5px; background-color: #FFEEEE; color: red; border: 1px solid red; border-radius: 5px;")
        self.statusBar.showMessage("Измерения остановлены")

    def startup_test(self):
        if not self.device:
            QMessageBox.warning(self, "Ошибка", "Устройство не подключено")
            return
        if USE_EMULATOR and hasattr(self.device, 'randomize_fault'):
            self.device.randomize_fault()
            self.statusBar.showMessage("Эмулятор: режим " + ("ПРЕДОТКАЗНЫЙ" if self.device.is_faulty else "НОРМАЛЬНЫЙ"), 5000)
        self.device.power_module(False)
        time.sleep(1)
        self.device.power_module(True)
        self.power_btn.setChecked(True)
        self.measurement_buffer = []
        self.ripple_values = {1: [], 2: []}
        self.start_time = time.time()
        self.is_running = True
        self.data_timer = QTimer()
        self.data_timer.timeout.connect(self.acquire_data)
        self.data_timer.start(100)
        QTimer.singleShot(10000, self.stop_test)
        self.statusBar.showMessage("Тест холодного запуска выполняется...")

    def set_temperature(self):
        temp = self.temp_setpoint.value()
        self.temp_status.setText(f"Текущая: {temp:.1f} °C (имитация)")
        if USE_EMULATOR and hasattr(self.device, 'ambient_temp'):
            self.device.ambient_temp = temp

    def generate_report(self):
        if not self.measurement_buffer:
            QMessageBox.warning(self, "Нет данных", "Сначала выполните измерения")
            return
        df = pd.DataFrame(self.measurement_buffer)
        base_name = self.current_test_name
        excel_path = f"{base_name}_report.xlsx"
        pdf_path = f"{base_name}_report.pdf"
        ReportGenerator.generate_excel(df, excel_path)
        ReportGenerator.generate_pdf(df, pdf_path,
                                     test_name=self.current_test_name,
                                     module_info=self.current_module_ref,
                                     conclusion=self.last_conclusion,
                                     startup_time=self.analyze_startup())
        QMessageBox.information(self, "Отчёт", f"Отчёты сохранены:\n{excel_path}\n{pdf_path}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = TesterGUI()
    window.show()
    sys.exit(app.exec_())