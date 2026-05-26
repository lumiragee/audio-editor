"""
Собственный парсер тегов ID3v2.

Реализует чтение тегов ID3v2.3 (наиболее распространённая версия)
напрямую с байтового уровня файла. Соответствует псевдокоду 2.1
и формуле (3) из главы 2 курсовой работы.

Запись тегов выполняется через библиотеку mutagen (см. mp3_file.py):
корректный writer ID3v2 требует учёта unsynchronization, padding
и согласования размеров в synchsafe-формате, что выходит за рамки
учебной задачи. Чтение реализовано самостоятельно.
"""
import struct
from typing import Optional

from core.metadata import CoverArt, Metadata


# --- Константы формата ID3v2 ---

ID3_SIGNATURE = b"ID3"   # сигнатура тега в первых 3 байтах файла
ID3_HEADER_SIZE = 10     # размер заголовка тега
FRAME_HEADER_SIZE = 10   # размер заголовка одного кадра (frame)

# Соответствие идентификаторов кадров и атрибутов Metadata.
# Источник: спецификация ID3v2.3 (id3.org), раздел "Declared frames".
FRAME_ID_MAP = {
    b"TIT2": "title",         # Title/songname/content description
    b"TPE1": "artist",        # Lead performer(s)/Soloist(s)
    b"TALB": "album",         # Album/Movie/Show title
    b"TYER": "year",          # Year (в ID3v2.3)
    b"TDRC": "year",          # Recording time (в ID3v2.4, обрабатываем тоже)
    b"TCON": "genre",         # Content type
    b"TRCK": "track_number",  # Track number/Position in set
    b"COMM": "comment",       # Comments
}

# Кадр APIC обрабатывается отдельно — у него особая структура
APIC_FRAME_ID = b"APIC"

# Коды кодировок строк (первый байт полезной нагрузки текстового кадра)
ENCODING_LATIN1 = 0x00
ENCODING_UTF16_BOM = 0x01
ENCODING_UTF16_BE = 0x02
ENCODING_UTF8 = 0x03


def decode_synchsafe(four_bytes: bytes) -> int:
    """
    Декодировать synchsafe-число из 4 байтов.

    Реализует формулу (3) из главы 2 курсовой работы:
        n = b₀·2²¹ + b₁·2¹⁴ + b₂·2⁷ + b₃

    Особенность synchsafe-формата: старший бит каждого байта
    всегда равен нулю, поэтому полезная информация — только
    7 младших бит каждого байта. Это позволяет надёжно отличать
    заголовок ID3v2 от заголовка MP3-кадра при потоковом чтении.

    :param four_bytes: 4 байта synchsafe-представления
    :return: декодированное целое число (0..2^28 - 1)
    """
    if len(four_bytes) != 4:
        raise ValueError(f"synchsafe-число должно быть 4 байта, получено {len(four_bytes)}")

    return (
        (four_bytes[0] << 21)
        | (four_bytes[1] << 14)
        | (four_bytes[2] << 7)
        | four_bytes[3]
    )


def decode_text_frame(payload: bytes) -> str:
    """
    Декодировать payload текстового кадра ID3v2.

    Структура payload текстового кадра:
        1 байт   код кодировки
        N байт   текст в указанной кодировке, опционально с null-терминатором

    :param payload: байты payload кадра (без 10-байтового заголовка)
    :return: декодированная строка
    """
    if len(payload) < 1:
        return ""

    encoding_byte = payload[0]
    text_bytes = payload[1:]

    if encoding_byte == ENCODING_LATIN1:
        # ISO-8859-1 — однобайтовая кодировка для латиницы
        # и большинства западноевропейских языков
        text_bytes = text_bytes.rstrip(b"\x00")
        return text_bytes.decode("latin-1", errors="replace")

    if encoding_byte == ENCODING_UTF16_BOM:
        # UTF-16 с маркером порядка байтов (Byte Order Mark) в первых 2 байтах:
        # FF FE — little-endian, FE FF — big-endian
        text_bytes = text_bytes.rstrip(b"\x00")
        if len(text_bytes) % 2 == 1:
            text_bytes += b"\x00"
        return text_bytes.decode("utf-16", errors="replace")

    if encoding_byte == ENCODING_UTF16_BE:
        # UTF-16 big-endian без BOM
        text_bytes = text_bytes.rstrip(b"\x00")
        if len(text_bytes) % 2 == 1:
            text_bytes += b"\x00"
        return text_bytes.decode("utf-16-be", errors="replace")

    if encoding_byte == ENCODING_UTF8:
        # UTF-8 (формально появилась только в ID3v2.4,
        # но многие современные программы пишут так и в v2.3)
        text_bytes = text_bytes.rstrip(b"\x00")
        return text_bytes.decode("utf-8", errors="replace")

    # Если код кодировки неизвестен — пробуем latin-1 как наименее
    # вероятный источник ошибок (он умеет декодировать любой байт)
    return text_bytes.rstrip(b"\x00").decode("latin-1", errors="replace")


def decode_apic_frame(payload: bytes) -> Optional[CoverArt]:
    """
    Декодировать payload кадра APIC (обложки альбома).

    Структура payload кадра APIC:
        1 байт   код кодировки строки описания
        N байт   ASCII-строка MIME-типа, оканчивается 0x00
        1 байт   тип изображения (0x03 = передняя обложка)
        M байт   строка описания в указанной кодировке, оканчивается null
        K байт   бинарные данные изображения

    :param payload: байты payload кадра APIC
    :return: объект CoverArt или None, если payload некорректен
    """
    if len(payload) < 4:
        return None

    encoding_byte = payload[0]
    cursor = 1

    # Извлекаем MIME-тип — ASCII-строка до первого нулевого байта
    mime_end = payload.find(b"\x00", cursor)
    if mime_end == -1:
        return None
    mime_type = payload[cursor:mime_end].decode("ascii", errors="replace")
    cursor = mime_end + 1   # пропускаем сам null-терминатор

    # Тип изображения (нам не нужен, но пропустить надо — это 1 байт)
    if cursor >= len(payload):
        return None
    cursor += 1

    # Строка описания — кодировка та же, что у текстовых кадров.
    # Завершается null-терминатором (для UTF-16 это 2 нулевых байта,
    # для остальных — 1).
    if encoding_byte in (ENCODING_UTF16_BOM, ENCODING_UTF16_BE):
        # ищем двойной null (0x00 0x00) на чётной позиции
        desc_end = cursor
        while desc_end < len(payload) - 1:
            if payload[desc_end] == 0 and payload[desc_end + 1] == 0:
                break
            desc_end += 2
        image_start = desc_end + 2
    else:
        # ищем одиночный null 0x00
        desc_end = payload.find(b"\x00", cursor)
        if desc_end == -1:
            return None
        image_start = desc_end + 1

    if image_start >= len(payload):
        return None

    image_data = bytes(payload[image_start:])

    return CoverArt(
        mime_type=mime_type,
        data=image_data,
        description="",
    )


def parse_id3v2(file_path: str) -> Optional[Metadata]:
    """
    Прочитать и разобрать тег ID3v2 из MP3-файла.

    Реализует псевдокод 2.1 из главы 2 курсовой работы:
    проверяет наличие тега, извлекает поля заголовка
    (включая synchsafe-размер тега), проходит по последовательности
    кадров и декодирует поддерживаемые типы.

    :param file_path: путь к MP3-файлу
    :return: объект Metadata с заполненными полями
             или None, если тега ID3v2 в файле нет
    """
    with open(file_path, "rb") as f:
        # Читаем 10 байт заголовка тега
        header_buffer = f.read(ID3_HEADER_SIZE)

        # Шаг 1 псевдокода: проверка сигнатуры
        if len(header_buffer) < ID3_HEADER_SIZE or header_buffer[0:3] != ID3_SIGNATURE:
            return None   # тега ID3v2 в файле нет

        # Шаг 2 псевдокода: извлечение полей заголовка
        # version_major = header_buffer[3]   — не используется, но извлечь можно
        # version_minor = header_buffer[4]
        # flags = header_buffer[5]
        tag_size = decode_synchsafe(header_buffer[6:10])

        # Шаг 3 псевдокода: читаем весь payload тега
        payload_buffer = f.read(tag_size)

    return _parse_frames(payload_buffer, tag_size)


def _parse_frames(payload_buffer: bytes, tag_size: int) -> Metadata:
    """
    Разобрать последовательность кадров тега.

    :param payload_buffer: байты тела тега (без 10-байтового заголовка)
    :param tag_size: размер тела тега, извлечённый из заголовка
    :return: заполненный объект Metadata
    """
    metadata = Metadata()
    cursor = 0

    # Шаг 4 псевдокода: проходим по всем кадрам
    while cursor + FRAME_HEADER_SIZE <= tag_size:
        # Заголовок текущего кадра — 10 байт
        frame_header = payload_buffer[cursor:cursor + FRAME_HEADER_SIZE]

        # Если первые 4 байта нулевые — кончились кадры, дальше padding
        if frame_header[0:4] == b"\x00\x00\x00\x00":
            break

        # Идентификатор кадра — 4 ASCII-символа (например, "TIT2")
        frame_id = frame_header[0:4]

        # Размер payload в ID3v2.3 — обычное big-endian число
        # (в ID3v2.4 — synchsafe, но мы концентрируемся на v2.3)
        frame_size = struct.unpack(">I", frame_header[4:8])[0]

        # frame_flags = frame_header[8:10] — флаги кадра, не используем

        # Защита от некорректных размеров
        if frame_size < 0 or cursor + FRAME_HEADER_SIZE + frame_size > tag_size:
            break

        # Извлекаем payload кадра
        frame_payload = payload_buffer[
            cursor + FRAME_HEADER_SIZE
            : cursor + FRAME_HEADER_SIZE + frame_size
        ]

        # Обрабатываем кадр по типу
        _process_frame(metadata, frame_id, frame_payload)

        # Сдвигаемся к следующему кадру
        cursor += FRAME_HEADER_SIZE + frame_size

    return metadata


def _process_frame(metadata: Metadata, frame_id: bytes, payload: bytes) -> None:
    """
    Обработать один кадр и заполнить соответствующее поле метаданных.

    :param metadata: объект Metadata, который заполняем
    :param frame_id: 4-байтовый идентификатор кадра
    :param payload: полезная нагрузка кадра
    """
    if frame_id == APIC_FRAME_ID:
        # Обложка альбома — особая структура
        cover = decode_apic_frame(payload)
        if cover is not None:
            metadata.cover_art = cover
        return

    if frame_id == b"COMM":
        # COMM имеет более сложную структуру:
        # 1 байт кодировки, 3 байта языка (например, "eng"),
        # короткое описание (null-terminated), полный текст комментария.
        # Для простоты извлекаем только текст после первого null,
        # отступив на 4 байта (кодировка + язык).
        if len(payload) < 4:
            return
        # Пропускаем кодировку и язык, далее ищем null-терминатор
        # короткого описания
        encoding_byte = payload[0]
        text_part = payload[4:]
        if encoding_byte in (ENCODING_UTF16_BOM, ENCODING_UTF16_BE):
            null_idx = _find_double_null(text_part)
            if null_idx == -1:
                return
            comment_payload = bytes([encoding_byte]) + text_part[null_idx + 2:]
        else:
            null_idx = text_part.find(b"\x00")
            if null_idx == -1:
                return
            comment_payload = bytes([encoding_byte]) + text_part[null_idx + 1:]
        metadata.comment = decode_text_frame(comment_payload)
        return

    if frame_id in FRAME_ID_MAP:
        # Обычный текстовый кадр — декодируем как строку
        attr_name = FRAME_ID_MAP[frame_id]
        text = decode_text_frame(payload)
        setattr(metadata, attr_name, text)


def _find_double_null(data: bytes) -> int:
    """
    Найти позицию двойного нулевого байта (0x00 0x00) на чётной позиции.

    Используется для поиска конца UTF-16-строки в кадрах ID3v2.

    :param data: байтовый массив для поиска
    :return: индекс начала двойного нуля или -1, если не найдено
    """
    i = 0
    while i < len(data) - 1:
        if data[i] == 0 and data[i + 1] == 0:
            return i
        i += 2
    return -1
