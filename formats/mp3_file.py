"""
Реализация работы с MP3-файлами.

Класс Mp3File использует:
- собственный парсер ID3v2 (модуль core.parsers.id3v2_parser)
  для чтения метаданных — соответствует разделу 2.3.1 курсовой;
- библиотеку pydub (поверх FFmpeg) для декодирования и кодирования
  звуковой части — декодирование MP3 требует обратного MDCT и
  психоакустической модели, что выходит за рамки учебной задачи;
- библиотеку mutagen для записи тегов ID3v2 — корректный writer
  требует unsynchronization, padding и согласования synchsafe-размеров.
"""
from io import BytesIO

from pydub import AudioSegment

from core.audiofile import AudioFile
from core.parsers.id3v2_parser import parse_id3v2


class Mp3File(AudioFile):
    """
    Аудиофайл формата MP3.

    Хранит декодированные PCM-сэмплы в self.samples — это позволяет
    единообразно применять аудиооперации (обрезка, склейка, fade
    и т.д., см. этап 3) ко всем форматам.
    """

    def __init__(self, path: str):
        super().__init__(path)
        self.format = "MP3"
        # MP3 декодируется в PCM int16, формат стандартный для всех
        # сжатых аудио. Конкретные параметры выяснятся при чтении.
        self.bits_per_sample = 16

    def read(self) -> None:
        """
        Прочитать MP3-файл.

        Шаги:
        1. Прочитать метаданные собственным парсером ID3v2.
        2. Декодировать звук через pydub в PCM-сэмплы int16.
        3. Сохранить параметры звука и сами сэмплы в self.
        """
        # Метаданные читаем собственным парсером
        parsed_metadata = parse_id3v2(self.path)
        if parsed_metadata is not None:
            self.metadata = parsed_metadata

        # Звук декодируем через pydub. AudioSegment.from_mp3() вызывает
        # FFmpeg, который преобразует сжатый MP3 в PCM. Результат —
        # массив сэмплов в стандартном виде int16 little-endian.
        audio = AudioSegment.from_mp3(self.path)

        self.sample_rate = audio.frame_rate
        self.channels = audio.channels
        self.bits_per_sample = audio.sample_width * 8   # sample_width в байтах
        self.duration = len(audio) / 1000.0              # pydub возвращает в мс
        self.samples = audio.raw_data                     # сырые PCM-байты

    def write(self, output_path: str) -> None:
        """
        Записать MP3-файл.

        Шаги:
        1. Сформировать pydub.AudioSegment из текущих сэмплов.
        2. Экспортировать в MP3 через FFmpeg с заданным битрейтом
           (по умолчанию 192 kbps).
        3. Записать метаданные через mutagen, наложив тег ID3v2.3
           поверх получившегося MP3.

        :param output_path: путь для сохранения
        """
        # Шаг 1-2: собираем AudioSegment из PCM и сохраняем как MP3.
        # Битрейт берётся из атрибута self.bitrate (его выставляет
        # ConvertOperation в формате pydub, например "256k"); если атрибут
        # не задан — используем 192k по умолчанию.
        audio = AudioSegment(
            data=self.samples,
            sample_width=self.bits_per_sample // 8,
            frame_rate=self.sample_rate,
            channels=self.channels,
        )
        audio.export(
            output_path,
            format="mp3",
            bitrate=getattr(self, "bitrate", "192k"),
        )

        # Шаг 3: накладываем теги через mutagen
        # mutagen используется только на запись, так как корректный
        # writer ID3v2 требует низкоуровневых деталей формата
        # (unsynchronization, padding, synchsafe-кодирование размеров).
        # На чтение используется собственный парсер (см. read()).
        self._write_metadata(output_path)

    def _write_metadata(self, output_path: str) -> None:
        """
        Записать теги ID3v2 в MP3-файл через mutagen.

        :param output_path: путь к уже сохранённому MP3-файлу
        """
        from mutagen.id3 import (
            ID3,
            ID3NoHeaderError,
            TIT2,
            TPE1,
            TALB,
            TYER,
            TCON,
            TRCK,
            COMM,
            APIC,
        )

        # Открываем или создаём ID3-тег в файле
        try:
            tag = ID3(output_path)
        except ID3NoHeaderError:
            tag = ID3()

        # Удаляем все существующие фреймы — будем писать заново
        tag.clear()

        # Текстовые поля. encoding=3 = UTF-8 (поддерживает кириллицу).
        if self.metadata.title:
            tag.add(TIT2(encoding=3, text=self.metadata.title))
        if self.metadata.artist:
            tag.add(TPE1(encoding=3, text=self.metadata.artist))
        if self.metadata.album:
            tag.add(TALB(encoding=3, text=self.metadata.album))
        if self.metadata.year:
            tag.add(TYER(encoding=3, text=self.metadata.year))
        if self.metadata.genre:
            tag.add(TCON(encoding=3, text=self.metadata.genre))
        if self.metadata.track_number:
            tag.add(TRCK(encoding=3, text=self.metadata.track_number))
        if self.metadata.comment:
            tag.add(COMM(encoding=3, lang="rus", desc="", text=self.metadata.comment))

        # Обложка (если есть)
        if self.metadata.cover_art is not None:
            tag.add(APIC(
                encoding=3,
                mime=self.metadata.cover_art.mime_type,
                type=3,   # 3 = передняя обложка
                desc=self.metadata.cover_art.description,
                data=self.metadata.cover_art.data,
            ))

        # Сохраняем как ID3v2.3 (наиболее совместимая версия)
        tag.save(output_path, v2_version=3)
