import pandas as pd
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak, Image
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import matplotlib.pyplot as plt
import io
import os

# Регистрация шрифта с поддержой кириллицы (как раньше)
try:
    font_paths = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc"
    ]
    for path in font_paths:
        if os.path.exists(path):
            pdfmetrics.registerFont(TTFont('CyrillicFont', path))
            break
except:
    pass

class ReportGenerator:
    @staticmethod
    def generate_excel(df, filename):
        with pd.ExcelWriter(filename, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Измерения', index=False)
            if 'temp_rad' in df.columns:
                stats = df.groupby('channel').agg({
                    'current_ma': ['mean', 'std', 'min', 'max'],
                    'voltage_mv': ['mean', 'std', 'min', 'max'],
                    'temp_rad': ['mean', 'min', 'max'],
                    'temp_cam': ['mean', 'min', 'max']
                })
            else:
                stats = df.groupby('channel').agg({
                    'current_ma': ['mean', 'std', 'min', 'max'],
                    'voltage_mv': ['mean', 'std', 'min', 'max']
                })
            stats.to_excel(writer, sheet_name='Статистика')

    @staticmethod
    def generate_pdf(df, filename, test_name="Без имени", module_info=None, conclusion="", startup_time=None):
        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
        styles = getSampleStyleSheet()
        
        if 'CyrillicFont' in pdfmetrics._fonts:
            cyrillic_style = ParagraphStyle('CyrillicStyle', parent=styles['Normal'], fontName='CyrillicFont', fontSize=10)
            cyrillic_title = ParagraphStyle('CyrillicTitle', parent=styles['Title'], fontName='CyrillicFont', fontSize=16)
            cyrillic_heading = ParagraphStyle('CyrillicHeading', parent=styles['Heading2'], fontName='CyrillicFont', fontSize=12)
        else:
            cyrillic_style = styles['Normal']
            cyrillic_title = styles['Title']
            cyrillic_heading = styles['Heading2']

        story = []

        title = Paragraph(f"Отчёт об испытаниях модуля питания<br/>Тест: {test_name}", cyrillic_title)
        story.append(title)
        story.append(Spacer(1, 12))

        info = f"Дата: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}<br/>"
        info += f"Количество измерений: {len(df)}<br/>"
        story.append(Paragraph(info, cyrillic_style))

        if module_info:
            mod_text = f"Тип модуля: {module_info['name']}<br/>"
            mod_text += f"Номинальное напряжение: {module_info['v_nom']} В<br/>"
            mod_text += f"Номинальный ток: {module_info['i_nom']} мА<br/>"
            mod_text += f"Допустимое отклонение: ±{module_info['v_tolerance']*100}%<br/>"
            if 'notes' in module_info:
                mod_text += f"Примечание: {module_info['notes']}<br/>"
            story.append(Paragraph(mod_text, cyrillic_style))
            story.append(Spacer(1, 12))

        if startup_time is not None:
            story.append(Paragraph(f"Время выхода на режим (холодный запуск): {startup_time:.2f} секунд", cyrillic_style))
            story.append(Spacer(1, 12))

        story.append(Paragraph("Заключение по результатам испытаний", cyrillic_heading))
        verdict_color = "red" if "ПРЕДОТКАЗНОЕ" in conclusion else "green"
        story.append(Paragraph(f'<font color="{verdict_color}">{conclusion}</font>', cyrillic_style))
        story.append(Spacer(1, 12))

        # ---- ГЕНЕРАЦИЯ ГРАФИКОВ ВЫСОКОГО КАЧЕСТВА ----
        fig, axes = plt.subplots(3, 1, figsize=(12, 8), dpi=150)
        for ch in df['channel'].unique():
            df_ch = df[df['channel'] == ch]
            axes[0].plot(df_ch['time'], df_ch['current_ma'], label=f'Канал {ch}', linewidth=1.5)
            axes[1].plot(df_ch['time'], df_ch['voltage_mv']/1000, label=f'Канал {ch}', linewidth=1.5)
        if 'temp_cam' in df.columns:
            axes[2].plot(df['time'], df['temp_cam'], label='Температура камеры', color='blue', linewidth=1.5)
        if 'temp_rad' in df.columns:
            for ch in df['channel'].unique():
                df_ch = df[df['channel'] == ch]
                axes[2].plot(df_ch['time'], df_ch['temp_rad'], label=f'Радиатор {ch}', linestyle='--', linewidth=1.5)
        axes[0].set_ylabel('Ток (мА)')
        axes[1].set_ylabel('Напряжение (В)')
        axes[2].set_xlabel('Время (с)')
        axes[2].set_ylabel('Температура (°C)')
        for ax in axes:
            ax.legend()
            ax.grid(True, linestyle=':', alpha=0.7)
        plt.tight_layout()

        # Сохраняем график в BytesIO
        img_buf = io.BytesIO()
        plt.savefig(img_buf, format='png')
        plt.close(fig)
        img_buf.seek(0)
        
        # Вставляем изображение в PDF с помощью Image
        story.append(Paragraph("Графики измерений", cyrillic_heading))
        story.append(Spacer(1, 10))
        story.append(Image(img_buf, width=500, height=350))
        story.append(PageBreak())

        # Таблица с первыми 50 строками
        story.append(Paragraph("Таблица измерений (первые 50 строк)", cyrillic_heading))
        headers = ["Время,с", "Канал", "Ток,мА", "Напряжение,В"]
        if 'temp_rad' in df.columns:
            headers.extend(["Темп.рад,°C", "Темп.камеры,°C"])
        else:
            headers.extend(["Температура,°C"])
        
        table_data = [headers]
        for _, row in df.head(50).iterrows():
            row_data = [
                f"{row['time']:.2f}", str(row['channel']),
                f"{row['current_ma']:.1f}", f"{row['voltage_mv']/1000:.3f}"
            ]
            if 'temp_rad' in df.columns:
                row_data.append(f"{row['temp_rad']:.1f}")
                row_data.append(f"{row['temp_cam']:.1f}")
            else:
                row_data.append(f"{row.get('temp_c', 0):.1f}")
            table_data.append(row_data)
        
        col_widths = [50, 40, 50, 65, 55, 55]
        t = Table(table_data, repeatRows=1, colWidths=col_widths)
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.grey),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
            ('FONTNAME', (0,0), (-1,-1), 'CyrillicFont' if 'CyrillicFont' in pdfmetrics._fonts else 'Helvetica'),
            ('FONTSIZE', (0,0), (-1,-1), 7),
        ]))
        story.append(t)

        doc.build(story)