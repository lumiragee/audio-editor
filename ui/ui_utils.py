"""
Вспомогательные функции и константы для UI.

Содержит:
- константы внешнего вида (размеры окна, отступы, цветовая тема)
- форматирование длительности и размера файла для отображения
- список поддерживаемых форматов в виде для file-диалогов
"""
import os

# --- Внешний вид приложения ---

WINDOW_TITLE = "Audio Editor"
WINDOW_DEFAULT_WIDTH = 1100
WINDOW_DEFAULT_HEIGHT = 700
WINDOW_MIN_WIDTH = 900
WINDOW_MIN_HEIGHT = 600

# Тема customtkinter: "system" (по настройкам ОС), "light" или "dark"
APPEARANCE_MODE = "dark"
COLOR_THEME = "blue"

# Отступы внутри панелей и между ними
PADDING_LARGE = 12
PADDING_MEDIUM = 8
PADDING_SMALL = 4

# Размеры превью обложки в MetadataPanel
COVER_PREVIEW_SIZE = 180

# Расширения поддерживаемых файлов для диалогов открытия
SUPPORTED_EXTENSIONS = (".wav", ".mp3", ".ogg")


def format_duration(seconds: float) -> str:
    """
    Преобразовать длительность в секундах в строку вида MM:SS.

    :param seconds: длительность в секундах (может быть дробной)
    :return: строка формата "MM:SS"
    """
    if seconds is None or seconds < 0:
        return "00:00"
    total_seconds = int(round(seconds))
    minutes = total_seconds // 60
    remaining_seconds = total_seconds % 60
    return f"{minutes:02d}:{remaining_seconds:02d}"


def format_file_size(size_bytes: int) -> str:
    """
    Преобразовать размер файла в байтах в читаемую строку.

    :param size_bytes: размер файла в байтах
    :return: строка с указанием единиц измерения (Б, КБ, МБ)
    """
    if size_bytes < 1024:
        return f"{size_bytes} Б"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} КБ"
    return f"{size_bytes / (1024 * 1024):.1f} МБ"


def get_file_size(file_path: str) -> int:
    """
    Получить размер файла в байтах. Возвращает 0 при ошибке.

    :param file_path: путь к файлу
    :return: размер в байтах или 0, если файл недоступен
    """
    try:
        return os.path.getsize(file_path)
    except OSError:
        return 0


def get_short_filename(file_path: str, max_length: int = 50) -> str:
    """
    Получить короткое имя файла для отображения в UI.

    Если полное имя длиннее max_length, оно сокращается с многоточием
    в середине. Это нужно, чтобы интерфейс не «разъезжался» от длинных
    имён файлов из скачанной коллекции.

    :param file_path: путь к файлу
    :param max_length: максимальная длина результата
    :return: имя файла, при необходимости сокращённое
    """
    filename = os.path.basename(file_path)
    if len(filename) <= max_length:
        return filename

    # Сокращаем середину: оставляем начало и конец, в середине — "..."
    half = (max_length - 3) // 2
    return filename[:half] + "..." + filename[-half:]


# --- Типы файлов для диалогов open/save ---

OPEN_FILE_TYPES = [
    ("Аудиофайлы", "*.wav *.mp3 *.ogg"),
    ("WAV", "*.wav"),
    ("MP3", "*.mp3"),
    ("OGG Vorbis", "*.ogg"),
    ("Все файлы", "*.*"),
]

SAVE_FILE_TYPES_MP3 = [("MP3", "*.mp3")]
SAVE_FILE_TYPES_WAV = [("WAV", "*.wav")]
SAVE_FILE_TYPES_OGG = [("OGG Vorbis", "*.ogg")]
