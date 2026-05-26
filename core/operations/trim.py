"""
Операция обрезки аудиофайла по таймкодам.

Реализует раздел 2.3.3 курсовой работы. Использует формулы:
- (1) — перевод таймкода в байтовое смещение
- (4) — размер кадра сэмпла (через свойство AudioFile.bytes_per_frame)
- (5) — выравнивание смещения на границу кадра

Архитектурно операция работает одинаково для всех форматов
(WAV, MP3, OGG), потому что во всех случаях AudioFile.samples
содержит уже декодированный PCM. Для WAV декодирование пустое
(сэмплы и так PCM), для MP3/OGG — выполняется при чтении через pydub.
"""
from core.audiofile import AudioFile
from core.operations.base import AudioOperation


class TrimOperation(AudioOperation):
    """
    Обрезка аудиофайла по таймкодам начала и конца.

    Пример использования:
        op = TrimOperation(t_start=10.0, t_end=30.0)
        op.apply(audio_file)
        # audio_file теперь содержит фрагмент с 10-й по 30-ю секунду
    """

    def __init__(self, t_start: float, t_end: float):
        """
        :param t_start: время начала фрагмента в секундах (>= 0)
        :param t_end: время конца фрагмента в секундах (> t_start)
        :raises ValueError: при некорректных значениях таймкодов
        """
        if t_start < 0:
            raise ValueError(f"t_start должен быть неотрицательным, получено {t_start}")
        if t_end <= t_start:
            raise ValueError(
                f"t_end должен быть больше t_start, получено "
                f"t_start={t_start}, t_end={t_end}"
            )
        self.t_start = t_start
        self.t_end = t_end

    def apply(self, audio_file: AudioFile) -> AudioFile:
        """
        Обрезать аудиофайл до заданного интервала.

        Алгоритм (раздел 2.3.3):
        1. Получить размер кадра сэмпла — формула (4).
        2. Перевести таймкоды в байтовые смещения — формула (1).
        3. Выровнять смещения на границу кадра — формула (5).
        4. Срезать массив сэмплов между выровненными смещениями.
        5. Пересчитать длительность.

        :param audio_file: исходный аудиофайл (модифицируется in-place)
        :return: тот же объект audio_file с обрезанными сэмплами
        """
        # Шаг 1: размер кадра в байтах (формула (4))
        bytes_per_frame = audio_file.bytes_per_frame

        # Шаг 2: байтовые смещения по формуле (1) из главы 1:
        #   offset = t · sample_rate · bytes_per_frame
        offset_start = int(self.t_start * audio_file.sample_rate * bytes_per_frame)
        offset_end = int(self.t_end * audio_file.sample_rate * bytes_per_frame)

        # Шаг 3: выравнивание на границу кадра по формуле (5):
        #   offset_aligned = ⌊offset / bytes_per_frame⌋ · bytes_per_frame
        # Без выравнивания произошла бы рассинхронизация каналов
        # (например, началось бы с правого канала вместо левого) —
        # на слух это даёт щелчок и заметное искажение.
        offset_start_aligned = (offset_start // bytes_per_frame) * bytes_per_frame
        offset_end_aligned = (offset_end // bytes_per_frame) * bytes_per_frame

        # Защита от выхода за границы массива сэмплов
        total_bytes = len(audio_file.samples)
        offset_start_aligned = min(offset_start_aligned, total_bytes)
        offset_end_aligned = min(offset_end_aligned, total_bytes)

        # Шаг 4: срез data-чанка между выровненными смещениями.
        # Срез байтов в Python создаёт новый объект bytes — это и
        # будет наш результат.
        audio_file.samples = audio_file.samples[offset_start_aligned:offset_end_aligned]

        # Шаг 5: пересчёт длительности
        new_frame_count = len(audio_file.samples) // bytes_per_frame
        audio_file.duration = new_frame_count / audio_file.sample_rate

        return audio_file
