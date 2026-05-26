"""
Точка входа приложения Audio Editor.

Запуск:
    python main.py

Перед созданием главного окна проверяется наличие FFmpeg: без него
библиотека pydub не сможет декодировать MP3 и OGG. Если FFmpeg не
найден, приложение не запускается, а показывает понятное сообщение
с инструкцией по установке для текущей ОС.

Требования к окружению:
- Python 3.10+
- Установленные зависимости из requirements.txt
- FFmpeg в PATH (для работы с MP3 и OGG)
"""
import shutil
import sys
import tkinter as tk
from tkinter import messagebox

from ui import MainWindow


def is_ffmpeg_available() -> bool:
    """
    Проверить, доступен ли исполняемый файл FFmpeg.

    Поиск ведётся по системному PATH — тем же способом, каким
    FFmpeg ищет библиотека pydub.

    :return: True, если ffmpeg найден в PATH
    """
    return shutil.which("ffmpeg") is not None


def build_ffmpeg_install_message() -> str:
    """
    Собрать текст сообщения об отсутствии FFmpeg для текущей ОС.

    :return: готовый текст для messagebox с инструкцией по установке
    """
    header = (
        "FFmpeg не найден в PATH.\n\n"
        "FFmpeg необходим для чтения и записи форматов MP3 и OGG. "
        "Без него приложение не сможет работать со сжатым аудио.\n\n"
    )

    if sys.platform == "win32":
        instructions = (
            "Установка в Windows:\n"
            "1. Скачайте сборку с https://www.gyan.dev/ffmpeg/builds/\n"
            "2. Распакуйте архив в любую папку.\n"
            "3. Добавьте путь к подпапке bin в переменную среды PATH.\n"
            "4. Перезапустите приложение."
        )
    elif sys.platform == "darwin":
        instructions = (
            "Установка в macOS (через Homebrew):\n"
            "    brew install ffmpeg\n\n"
            "После установки перезапустите приложение."
        )
    else:
        instructions = (
            "Установка в Linux:\n"
            "    sudo apt install ffmpeg\n"
            "(или используйте пакетный менеджер вашего дистрибутива)\n\n"
            "После установки перезапустите приложение."
        )

    return header + instructions


def main() -> None:
    """Создать главное окно и запустить event loop tkinter."""
    # FFmpeg — внешняя зависимость (не Python-пакет). Без него pydub
    # выдаст непонятную пользователю ошибку при первой же попытке
    # открыть MP3. Поэтому проверяем заранее и при отсутствии
    # показываем понятную инструкцию вместо запуска приложения.
    if not is_ffmpeg_available():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Audio Editor — FFmpeg не найден",
            build_ffmpeg_install_message(),
        )
        root.destroy()
        return

    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
