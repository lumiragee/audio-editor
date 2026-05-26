"""
Реализация работы с WAV-файлами.

Класс WavFile использует собственный парсер RIFF-контейнера,
без зависимости от стандартного модуля wave. Это соответствует
требованию реализовать парсинг заголовков и метаданных
самостоятельно (см. раздел 2.3.2 курсовой работы).

Поддерживается несжатый PCM с разрядностью 8, 16, 24 или 32 бита,
моно и стерео.
"""
import struct

from core.audiofile import AudioFile

# --- Константы формата RIFF/WAVE ---

RIFF_SIGNATURE = b"RIFF"     # сигнатура корневого чанка
WAVE_FORMAT = b"WAVE"        # тип формы для аудиофайлов
FMT_CHUNK_ID = b"fmt "       # чанк с параметрами формата (внимание: пробел в конце)
DATA_CHUNK_ID = b"data"      # чанк с PCM-сэмплами
LIST_CHUNK_ID = b"LIST"      # чанк-контейнер (для метаданных и др.)
INFO_FORMAT = b"INFO"        # тип LIST-чанка для метаданных

# Тип кодирования в fmt-чанке для несжатого PCM
WAV_FORMAT_PCM = 1

# Соответствие полей RIFF INFO и атрибутов Metadata.
# Источник идентификаторов: спецификация RIFF Multimedia Programming
# Interface and Data Specifications 1.0 (1991), таблица INFO chunks.
INFO_FIELD_MAP = {
    b"INAM": "title",
    b"IART": "artist",
    b"IPRD": "album",
    b"ICRD": "year",
    b"IGNR": "genre",
    b"ITRK": "track_number",
    b"ICMT": "comment",
}

# Обратное соответствие — используется при записи метаданных
METADATA_TO_INFO = {value: key for key, value in INFO_FIELD_MAP.items()}


class WavFile(AudioFile):
    """
    Аудиофайл формата WAV (RIFF/WAVE).

    Реализует чтение и запись напрямую через парсер RIFF-чанков,
    без использования внешних библиотек для работы с форматом.
    """

    def __init__(self, path: str):
        super().__init__(path)
        self.format = "WAV"

    # --- Чтение ---

    def read(self) -> None:
        """
        Прочитать WAV-файл с диска.

        Заполняет параметры (sample_rate, channels, bits_per_sample),
        сэмплы и метаданные. Если файл не является корректным RIFF/WAVE
        или содержит сжатый формат, поднимается ValueError.
        """
        with open(self.path, "rb") as f:
            data = f.read()

        self._parse_riff(data)

    def _parse_riff(self, data: bytes) -> None:
        """
        Разобрать байты файла как RIFF-контейнер.

        Реализация соответствует псевдокоду 2.2 из курсовой работы.

        :param data: содержимое файла
        :raises ValueError: если файл не является корректным RIFF/WAVE
        """
        # Проверка размера
        if len(data) < 12:
            raise ValueError("Файл слишком короткий для RIFF-заголовка")

        # Проверка сигнатуры RIFF
        if data[0:4] != RIFF_SIGNATURE:
            raise ValueError(
                f"Неверная сигнатура RIFF: ожидалось {RIFF_SIGNATURE!r}, "
                f"получено {data[0:4]!r}"
            )

        # Проверка типа формы — должно быть WAVE
        if data[8:12] != WAVE_FORMAT:
            raise ValueError(
                f"Не WAVE-формат: ожидалось {WAVE_FORMAT!r}, "
                f"получено {data[8:12]!r}"
            )

        # Поле размера в байтах [4:8] не используется напрямую —
        # идём по чанкам до конца файла, что надёжнее (некоторые
        # WAV-файлы имеют некорректное значение размера).
        cursor = 12  # пропускаем 12 байт RIFF-заголовка

        while cursor < len(data) - 8:
            # Заголовок чанка: 4 байта ID + 4 байта размера (little-endian)
            chunk_id = data[cursor:cursor + 4]
            chunk_size = struct.unpack("<I", data[cursor + 4:cursor + 8])[0]

            payload_start = cursor + 8
            payload_end = payload_start + chunk_size

            # Защита от некорректных размеров чанков
            if payload_end > len(data):
                break

            payload = data[payload_start:payload_end]

            if chunk_id == FMT_CHUNK_ID:
                self._parse_fmt_chunk(payload)
            elif chunk_id == DATA_CHUNK_ID:
                self.samples = bytes(payload)
            elif chunk_id == LIST_CHUNK_ID and len(payload) >= 4 and payload[0:4] == INFO_FORMAT:
                self._parse_list_info(payload[4:])
            # Остальные чанки (bext, JUNK, fact и др.) пропускаем

            # Сдвиг к следующему чанку с учётом выравнивания на чётное
            # смещение — обязательное требование RIFF
            cursor = payload_end + (chunk_size % 2)

        # Вычисляем длительность по числу сэмплов
        if self.bytes_per_frame > 0:
            num_frames = len(self.samples) // self.bytes_per_frame
            self.duration = num_frames / self.sample_rate if self.sample_rate else 0.0

    def _parse_fmt_chunk(self, payload: bytes) -> None:
        """
        Разобрать содержимое fmt-чанка.

        Формат fmt-чанка для PCM (минимум 16 байт):
            uint16  audio_format       (для PCM = 1)
            uint16  num_channels
            uint32  sample_rate
            uint32  byte_rate
            uint16  block_align
            uint16  bits_per_sample

        :param payload: байты payload fmt-чанка
        :raises ValueError: если формат не PCM или payload слишком короткий
        """
        if len(payload) < 16:
            raise ValueError("fmt-чанк короче 16 байт — некорректный WAV")

        audio_format = struct.unpack("<H", payload[0:2])[0]
        if audio_format != WAV_FORMAT_PCM:
            raise ValueError(
                f"Поддерживается только несжатый PCM (audio_format=1), "
                f"в файле audio_format={audio_format}"
            )

        self.channels = struct.unpack("<H", payload[2:4])[0]
        self.sample_rate = struct.unpack("<I", payload[4:8])[0]
        # byte_rate (8:12) и block_align (12:14) пропускаем —
        # они вычислимы из остальных полей
        self.bits_per_sample = struct.unpack("<H", payload[14:16])[0]

    def _parse_list_info(self, payload: bytes) -> None:
        """
        Разобрать LIST INFO-чанк с метаданными.

        После 4-байтового идентификатора 'INFO' идут вложенные подчанки:
            4 байта  идентификатор поля (INAM, IART, ...)
            4 байта  размер payload
            N байт   текстовая строка с null-терминатором

        Стандарт RIFF предписывает ASCII или Latin-1, но многие
        современные программы пишут в UTF-8. Парсер пробует UTF-8
        и при ошибке откатывается на Latin-1.

        :param payload: байты payload LIST-чанка после идентификатора 'INFO'
        """
        cursor = 0
        while cursor < len(payload) - 8:
            field_id = payload[cursor:cursor + 4]
            field_size = struct.unpack("<I", payload[cursor + 4:cursor + 8])[0]
            field_data = payload[cursor + 8:cursor + 8 + field_size]

            # Удаляем null-терминатор и декодируем
            text_bytes = field_data.rstrip(b"\x00")
            try:
                text = text_bytes.decode("utf-8")
            except UnicodeDecodeError:
                text = text_bytes.decode("latin-1", errors="replace")

            if field_id in INFO_FIELD_MAP:
                attr_name = INFO_FIELD_MAP[field_id]
                setattr(self.metadata, attr_name, text)

            # Выравнивание на чётное смещение
            cursor += 8 + field_size + (field_size % 2)

    # --- Запись ---

    def write(self, output_path: str) -> None:
        """
        Записать WAV-файл на диск.

        Формирует RIFF-контейнер с fmt-, опциональным LIST INFO-
        и data-чанками. Размер RIFF в заголовке пересчитывается
        автоматически.

        :param output_path: путь для сохранения
        """
        # Собираем чанки в порядке: fmt → LIST INFO (если есть) → data
        fmt_chunk = self._build_fmt_chunk()
        list_info_chunk = self._build_list_info_chunk()
        data_chunk = self._build_data_chunk()

        # Тело RIFF: 'WAVE' + все чанки
        body = WAVE_FORMAT + fmt_chunk + list_info_chunk + data_chunk

        # Размер RIFF — длина тела (поле size показывает,
        # сколько байт идёт после самого поля size)
        riff_size = len(body)

        # Заголовок RIFF: 'RIFF' (4 байта) + размер (4 байта)
        header = RIFF_SIGNATURE + struct.pack("<I", riff_size)

        with open(output_path, "wb") as f:
            f.write(header + body)

    def _build_fmt_chunk(self) -> bytes:
        """
        Сформировать fmt-чанк из параметров файла.

        :return: байты fmt-чанка с заголовком и payload
        """
        bytes_per_sample = self.bits_per_sample // 8
        byte_rate = self.sample_rate * self.channels * bytes_per_sample
        block_align = self.channels * bytes_per_sample

        payload = struct.pack(
            "<HHIIHH",
            WAV_FORMAT_PCM,         # audio_format
            self.channels,          # num_channels
            self.sample_rate,       # sample_rate
            byte_rate,              # byte_rate
            block_align,            # block_align
            self.bits_per_sample,   # bits_per_sample
        )

        return FMT_CHUNK_ID + struct.pack("<I", len(payload)) + payload

    def _build_list_info_chunk(self) -> bytes:
        """
        Сформировать LIST INFO-чанк из метаданных.

        :return: байты LIST-чанка или пустой bytes, если нет данных
                 для записи в LIST INFO
        """
        if self.metadata.is_empty():
            return b""

        # Собираем подчанки для каждого непустого текстового поля
        subchunks = b""
        for attr_name, info_id in METADATA_TO_INFO.items():
            value = getattr(self.metadata, attr_name, "")
            if not value:
                continue

            # Кодируем в UTF-8 с null-терминатором.
            # UTF-8 — расширение стандарта, но поддерживается
            # большинством современных программ.
            encoded = value.encode("utf-8") + b"\x00"
            subchunks += info_id + struct.pack("<I", len(encoded)) + encoded

            # Выравнивание подчанка на чётное смещение
            if len(encoded) % 2 == 1:
                subchunks += b"\x00"

        # Если ни одно текстовое поле не заполнено (например, есть
        # только обложка) — LIST INFO не пишем
        if not subchunks:
            return b""

        # Завершаем формирование LIST-чанка
        payload = INFO_FORMAT + subchunks
        return LIST_CHUNK_ID + struct.pack("<I", len(payload)) + payload

    def _build_data_chunk(self) -> bytes:
        """
        Сформировать data-чанк с массивом сэмплов.

        :return: байты data-чанка с заголовком, payload
                 и опциональным выравнивающим байтом
        """
        chunk = DATA_CHUNK_ID + struct.pack("<I", len(self.samples)) + self.samples

        # Выравнивание на чётное смещение
        if len(self.samples) % 2 == 1:
            chunk += b"\x00"

        return chunk
