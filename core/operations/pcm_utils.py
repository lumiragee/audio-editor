"""
Вспомогательные функции для работы с PCM-сэмплами.

PCM-сэмплы в AudioFile.samples хранятся как сырые байты (bytes).
Чтобы выполнять математические операции (умножение, поиск пика и т.д.),
байты надо преобразовать в массив целых чисел, обработать, преобразовать
обратно. Этот модуль реализует такие преобразования.

Поддерживается только 16-битный PCM — наиболее распространённый формат:
- WAV по умолчанию хранит 16-битный signed little-endian
- pydub при декодировании MP3 и OGG возвращает 16-битный PCM

Файлы с другой разрядностью на этапе аудиоопераций отвергаются явной
ошибкой — это позволяет избежать непредсказуемого поведения и
сообщает пользователю о причине.
"""
import array

from core.audiofile import AudioFile

# Границы для int16 — диапазон значений 16-битного signed PCM
INT16_MIN = -32768
INT16_MAX = 32767

# Стандартное целевое значение для нормализации (0.95 от полной шкалы).
# Запас 5% оставляется на возможный клиппинг при повторном кодировании
# через MP3/OGG, где интерполяция может слегка увеличить пиковую амплитуду.
DEFAULT_NORMALIZE_TARGET_RATIO = 0.95


def samples_to_array(samples_bytes: bytes, bits_per_sample: int) -> array.array:
    """
    Преобразовать сырые PCM-байты в массив целых чисел.

    :param samples_bytes: байты PCM из AudioFile.samples
    :param bits_per_sample: разрядность сэмпла (поддерживается только 16)
    :return: array.array из int16 значений
    :raises NotImplementedError: если разрядность не 16 бит
    """
    if bits_per_sample != 16:
        raise NotImplementedError(
            f"Аудиооперации поддерживают только 16-битный PCM, "
            f"файл имеет {bits_per_sample}-битную разрядность"
        )

    # Формат 'h' = signed short = int16 little-endian.
    # frombytes интерпретирует пары байт как одно знаковое 16-битное
    # число в порядке байт текущей системы (на x86/x64 это little-endian,
    # что совпадает с форматом WAV).
    samples_array = array.array("h")
    samples_array.frombytes(samples_bytes)
    return samples_array


def array_to_samples(samples_array: array.array, bits_per_sample: int) -> bytes:
    """
    Преобразовать массив целых чисел обратно в PCM-байты.

    :param samples_array: массив значений int16
    :param bits_per_sample: разрядность сэмпла (поддерживается только 16)
    :return: байты PCM, готовые для записи в AudioFile.samples
    """
    if bits_per_sample != 16:
        raise NotImplementedError(
            f"Аудиооперации поддерживают только 16-битный PCM, "
            f"запрошена разрядность {bits_per_sample}-бит"
        )
    return samples_array.tobytes()


def clamp_int16(value: float) -> int:
    """
    Ограничить значение диапазоном int16 и преобразовать в целое.

    Используется после операций, которые могут вывести значение за
    пределы 16-битного диапазона (умножение, сложение). Без ограничения
    при обратной конвертации в bytes произойдёт переполнение и слышимые
    щелчки.

    :param value: вещественное число — результат математической операции
    :return: целое число в диапазоне [-32768, 32767]
    """
    if value > INT16_MAX:
        return INT16_MAX
    if value < INT16_MIN:
        return INT16_MIN
    return int(value)


def validate_compatible(file_a: AudioFile, file_b: AudioFile) -> None:
    """
    Проверить совместимость параметров двух аудиофайлов.

    Используется операциями склейки: чтобы объединять или накладывать
    сэмплы, оба файла должны иметь одинаковые параметры. Иначе
    результат был бы искажён по скорости и тональности.

    :param file_a: первый файл
    :param file_b: второй файл
    :raises ValueError: при несовпадении хотя бы одного из параметров
    """
    if file_a.sample_rate != file_b.sample_rate:
        raise ValueError(
            f"Частоты дискретизации не совпадают: "
            f"{file_a.sample_rate} Гц и {file_b.sample_rate} Гц"
        )
    if file_a.channels != file_b.channels:
        raise ValueError(
            f"Количества каналов не совпадают: "
            f"{file_a.channels} и {file_b.channels}"
        )
    if file_a.bits_per_sample != file_b.bits_per_sample:
        raise ValueError(
            f"Разрядности сэмплов не совпадают: "
            f"{file_a.bits_per_sample} бит и {file_b.bits_per_sample} бит"
        )
