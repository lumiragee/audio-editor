"""
Операция конвертации между форматами аудиофайлов.

Конвертация в данном приложении — это:
1. Прочитать исходный файл через соответствующий класс AudioFile.
2. Создать целевой объект AudioFile нужного формата, скопировать в него
   параметры звука, сэмплы и метаданные.
3. Записать через метод write() целевого формата.

Декодирование и кодирование сжатых форматов (MP3, OGG) выполняются
через pydub поверх FFmpeg — самостоятельная реализация MDCT и
психоакустической модели выходит за рамки учебной задачи. Однако
все настройки и связующая логика — собственные, как требует научрук.

Перенос метаданных между разными системами тегов (ID3v2 ↔ Vorbis
Comments ↔ RIFF INFO) выполняется автоматически: универсальный объект
Metadata содержит общий набор полей, а каждый класс AudioFile при
записи преобразует их в свою систему тегов.
"""
from core.audiofile import AudioFile
from core.operations.base import AudioOperation

# Поддерживаемые форматы — соответствуют расширениям файлов
FORMAT_WAV = "wav"
FORMAT_MP3 = "mp3"
FORMAT_OGG = "ogg"

SUPPORTED_FORMATS = (FORMAT_WAV, FORMAT_MP3, FORMAT_OGG)

# Сжатые форматы, к которым применим выбор битрейта.
# WAV — несжатый формат, битрейт к нему неприменим.
COMPRESSED_FORMATS = (FORMAT_MP3, FORMAT_OGG)

# Битрейт по умолчанию для сжатых форматов, кбит/с
DEFAULT_BITRATE_KBPS = 192


class ConvertOperation(AudioOperation):
    """
    Конвертация аудиофайла в другой формат с сохранением метаданных.

    В отличие от других операций, ConvertOperation не модифицирует
    переданный объект, а создаёт новый объект AudioFile целевого
    формата. Это естественно для конвертации: исходный файл и
    результат — разные сущности.

    Пример использования:
        # Конвертация WAV в MP3 с битрейтом 256 кбит/с
        op = ConvertOperation(
            target_format="mp3", output_path="result.mp3", bitrate=256,
        )
        result = op.apply(wav_file)
        result.write("result.mp3")
    """

    def __init__(
        self,
        target_format: str,
        output_path: str,
        bitrate: int = DEFAULT_BITRATE_KBPS,
    ):
        """
        :param target_format: формат назначения — "wav", "mp3" или "ogg"
        :param output_path: путь к результирующему файлу
        :param bitrate: битрейт для сжатых форматов (mp3, ogg) в кбит/с;
                        для wav игнорируется. По умолчанию 192 кбит/с.
        :raises ValueError: если формат не поддерживается или битрейт некорректен
        """
        target_format = target_format.lower()
        if target_format not in SUPPORTED_FORMATS:
            raise ValueError(
                f"Формат '{target_format}' не поддерживается. "
                f"Доступны: {', '.join(SUPPORTED_FORMATS)}"
            )
        if not isinstance(bitrate, int) or bitrate <= 0:
            raise ValueError(
                f"Битрейт должен быть положительным целым числом кбит/с, "
                f"получено {bitrate!r}"
            )

        self.target_format = target_format
        self.output_path = output_path
        self.bitrate = bitrate

    def apply(self, source: AudioFile) -> AudioFile:
        """
        Создать объект AudioFile целевого формата.

        Шаги:
        1. Создать новый объект класса, соответствующего target_format.
        2. Скопировать в него параметры звука и PCM-сэмплы из source.
        3. Перенести метаданные (унифицированный объект Metadata).
        4. Вернуть новый объект — запись на диск выполняется методом
           write() результата.

        :param source: исходный аудиофайл (должен быть прочитан до вызова)
        :return: новый объект AudioFile целевого формата, готовый к записи
        """
        # Локальный импорт, чтобы избежать циклической зависимости:
        # модули formats/*.py могут импортировать другие части core/
        from formats.mp3_file import Mp3File
        from formats.ogg_file import OggFile
        from formats.wav_file import WavFile

        # Шаг 1: создаём целевой объект нужного класса
        if self.target_format == FORMAT_WAV:
            target = WavFile(self.output_path)
        elif self.target_format == FORMAT_MP3:
            target = Mp3File(self.output_path)
        else:   # FORMAT_OGG
            target = OggFile(self.output_path)

        # Шаг 2: копируем параметры звука
        target.sample_rate = source.sample_rate
        target.channels = source.channels
        target.bits_per_sample = source.bits_per_sample
        target.duration = source.duration
        target.samples = source.samples

        # Шаг 3: переносим метаданные. Объект Metadata одинаков для всех
        # форматов, конкретная сериализация в систему тегов произойдёт
        # при вызове target.write() — там каждый класс знает, как
        # сохранить поля в свою систему (ID3v2, Vorbis Comments, RIFF INFO).
        target.metadata = source.metadata

        # Шаг 4: для сжатых форматов прокидываем выбранный битрейт в целевой
        # объект. Его прочитает метод write() при экспорте через pydub
        # (audio.export(..., bitrate=...)). Битрейт храним в pydub-формате
        # строки вида "192k". Для WAV (несжатый формат) битрейт неприменим
        # и атрибут не выставляется.
        if self.target_format in COMPRESSED_FORMATS:
            target.bitrate = f"{self.bitrate}k"

        return target


def detect_format(file_path: str) -> str:
    """
    Определить формат аудиофайла по расширению.

    :param file_path: путь к файлу
    :return: строка формата ("wav", "mp3", "ogg")
    :raises ValueError: если расширение не распознано
    """
    file_path_lower = file_path.lower()
    for fmt in SUPPORTED_FORMATS:
        if file_path_lower.endswith("." + fmt):
            return fmt
    raise ValueError(
        f"Не удалось определить формат файла '{file_path}'. "
        f"Поддерживаются: {', '.join('.' + f for f in SUPPORTED_FORMATS)}"
    )


def open_audio_file(file_path: str) -> AudioFile:
    """
    Открыть аудиофайл с автоматическим определением формата.

    Удобная функция-фабрика: определяет формат по расширению и
    создаёт объект подходящего класса с уже прочитанным файлом.

    :param file_path: путь к файлу
    :return: AudioFile с заполненными параметрами, сэмплами и метаданными
    :raises ValueError: если формат не определяется или не поддерживается
    """
    # Локальный импорт для избежания циклической зависимости
    from formats.mp3_file import Mp3File
    from formats.ogg_file import OggFile
    from formats.wav_file import WavFile

    fmt = detect_format(file_path)

    if fmt == FORMAT_WAV:
        audio = WavFile(file_path)
    elif fmt == FORMAT_MP3:
        audio = Mp3File(file_path)
    else:   # FORMAT_OGG
        audio = OggFile(file_path)

    audio.read()
    return audio
