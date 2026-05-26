"""
Операция нормализации громкости.

Реализует раздел 2.3.6 курсовой работы.
Использует формулы:
- (13) — поиск пика: p = max(|S[i]|), i = 0..N−1
- (14) — масштабирование: S'[i] = S[i] · (T / p)
"""
from core.audiofile import AudioFile
from core.operations.base import AudioOperation
from core.operations.pcm_utils import (
    DEFAULT_NORMALIZE_TARGET_RATIO,
    INT16_MAX,
    array_to_samples,
    clamp_int16,
    samples_to_array,
)


class NormalizeOperation(AudioOperation):
    """
    Пиковая нормализация громкости.

    Масштабирует сэмплы так, чтобы их максимальное абсолютное значение
    совпадало с целевым пиковым уровнем. Это выравнивает воспринимаемую
    громкость файлов: после нормализации все треки звучат примерно
    одинаково громко.

    Альтернативная стратегия — RMS-нормализация по среднеквадратичному
    значению — реализуется как расширение (см. перспективы развития).
    """

    def __init__(self, target_ratio: float = DEFAULT_NORMALIZE_TARGET_RATIO):
        """
        :param target_ratio: целевое пиковое значение как доля от полной
            шкалы int16. Значение 0.95 (по умолчанию) оставляет небольшой
            запас на возможный клиппинг при повторном кодировании в MP3 или
            OGG, где интерполяция может слегка увеличить пиковую амплитуду.
        :raises ValueError: если target_ratio вне диапазона (0, 1]
        """
        if not (0 < target_ratio <= 1.0):
            raise ValueError(
                f"target_ratio должен быть в диапазоне (0, 1], "
                f"получено {target_ratio}"
            )
        self.target_ratio = target_ratio

    def apply(self, audio_file: AudioFile) -> AudioFile:
        """
        Применить пиковую нормализацию.

        Алгоритм (раздел 2.3.6) состоит из двух последовательных проходов
        по массиву сэмплов:
        1. Поиск максимального абсолютного значения — формула (13).
        2. Масштабирование всех сэмплов на коэффициент T/p — формула (14).

        Если файл состоит из тишины (peak = 0), нормализация
        пропускается — иначе деление на ноль.

        :param audio_file: аудиофайл (модифицируется in-place)
        :return: тот же объект audio_file
        """
        samples = samples_to_array(audio_file.samples, audio_file.bits_per_sample)

        # Проход 1: поиск пика по формуле (13).
        # Используется встроенная функция max() с generator expression —
        # это эквивалент поэлементного цикла, но реализован на C и
        # работает в разы быстрее.
        peak = max(abs(sample) for sample in samples)

        # Особый случай: полная тишина — масштабирование не нужно
        if peak == 0:
            return audio_file

        # Целевое пиковое значение в единицах int16
        target = self.target_ratio * INT16_MAX

        # Коэффициент масштабирования
        scale = target / peak

        # Проход 2: масштабирование по формуле (14).
        # Здесь именно поэлементный цикл — array.array не поддерживает
        # векторное умножение «из коробки», без подключения numpy.
        for i in range(len(samples)):
            # Формула (14): S'[i] = S[i] · (T / p)
            samples[i] = clamp_int16(samples[i] * scale)

        audio_file.samples = array_to_samples(samples, audio_file.bits_per_sample)
        return audio_file
