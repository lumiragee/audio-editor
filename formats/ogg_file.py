"""
Реализация работы с OGG Vorbis-файлами.

Класс OggFile использует:
- собственный парсер Vorbis Comments (core.parsers.vorbis_parser)
  для чтения метаданных;
- библиотеку pydub для декодирования и кодирования звуковой части;
- библиотеку mutagen для записи метаданных в OGG-контейнер.
"""
from pydub import AudioSegment

from core.audiofile import AudioFile
from core.parsers.vorbis_parser import parse_vorbis_comments


class OggFile(AudioFile):
    """
    Аудиофайл формата OGG Vorbis.
    """

    def __init__(self, path: str):
        super().__init__(path)
        self.format = "OGG"
        self.bits_per_sample = 16   # стандартная разрядность декодированного PCM

    def read(self) -> None:
        """
        Прочитать OGG Vorbis-файл.

        1. Прочитать метаданные собственным парсером Vorbis Comments.
        2. Декодировать звук через pydub в PCM-сэмплы.
        3. Сохранить параметры и сэмплы в self.
        """
        parsed_metadata = parse_vorbis_comments(self.path)
        if parsed_metadata is not None:
            self.metadata = parsed_metadata

        # pydub.AudioSegment.from_ogg() декодирует через FFmpeg
        audio = AudioSegment.from_ogg(self.path)

        self.sample_rate = audio.frame_rate
        self.channels = audio.channels
        self.bits_per_sample = audio.sample_width * 8
        self.duration = len(audio) / 1000.0
        self.samples = audio.raw_data

    def write(self, output_path: str) -> None:
        """
        Записать OGG Vorbis-файл.

        :param output_path: путь для сохранения
        """
        # Сохраняем звук через pydub
        audio = AudioSegment(
            data=self.samples,
            sample_width=self.bits_per_sample // 8,
            frame_rate=self.sample_rate,
            channels=self.channels,
        )
        audio.export(output_path, format="ogg", codec="libvorbis")

        # Записываем метаданные через mutagen
        self._write_metadata(output_path)

    def _write_metadata(self, output_path: str) -> None:
        """
        Записать Vorbis Comments в OGG-файл через mutagen.

        :param output_path: путь к уже сохранённому OGG-файлу
        """
        from mutagen.oggvorbis import OggVorbis

        ogg = OggVorbis(output_path)

        # Очищаем существующие комментарии
        ogg.delete()
        ogg.clear()

        # Имена полей в Vorbis Comments — в верхнем регистре по соглашению
        if self.metadata.title:
            ogg["TITLE"] = self.metadata.title
        if self.metadata.artist:
            ogg["ARTIST"] = self.metadata.artist
        if self.metadata.album:
            ogg["ALBUM"] = self.metadata.album
        if self.metadata.year:
            ogg["DATE"] = self.metadata.year
        if self.metadata.genre:
            ogg["GENRE"] = self.metadata.genre
        if self.metadata.track_number:
            ogg["TRACKNUMBER"] = self.metadata.track_number
        if self.metadata.comment:
            ogg["COMMENT"] = self.metadata.comment

        # Обложка в OGG — отдельная сложная тема (METADATA_BLOCK_PICTURE
        # в Base64). Здесь пропускаем; при необходимости можно добавить.

        ogg.save()
