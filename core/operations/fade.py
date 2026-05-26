"""
Операция плавного нарастания (fade-in) и затухания (fade-out).

Реализует раздел 2.3.5 курсовой работы.
Использует формулы (10)–(12):
- (10) — общая форма: S'[i] = S[i] · γ(i)
- (11) — линейная огибающая: γ(i) = i / (N − 1)
- (12) — квадратичная огибающая: γ(i) = (i / (N − 1))²
"""
from core.audiofile import AudioFile
from core.operations.base import AudioOperation
from core.operations.pcm_utils import (
    array_to_samples,
    clamp_int16,
    samples_to_array,
)

# Константы направлений
FADE_IN = "in"        # плавное нарастание в начале трека
FADE_OUT = "out"      # плавное затухание в конце трека

# Константы типов огибающих
ENVELOPE_LINEAR = "linear"        # формула (11)
ENVELOPE_QUADRATIC = "quadratic"  # формула (12)


class FadeOperation(AudioOperation):
    """
    Плавное нарастание или затухание сэмплов.

    Применяется к начальному (fade-in) или конечному (fade-out)
    участку аудиофайла. Огибающая может быть линейной или
    квадратичной.

    Согласно курсовой работе (раздел 2.3.5), линейная огибающая
    используется по умолчанию для речи (диктофонные записи),
    квадратичная — для музыки. Здесь выбор остаётся за пользователем
    через параметр envelope.
    """

    def __init__(
        self,
        duration_seconds: float,
        direction: str = FADE_IN,
        envelope: str = ENVELOPE_LINEAR,
    ):
        """
        :param duration_seconds: длительность участка fade-операции в секундах
        :param direction: "in" (нарастание в начале) или "out" (затухание в конце)
        :param envelope: "linear" или "quadratic"
        :raises ValueError: при некорректных значениях параметров
        """
        if duration_seconds <= 0:
            raise ValueError(
                f"Длительность fade должна быть положительной, "
                f"получено {duration_seconds}"
            )
        if direction not in (FADE_IN, FADE_OUT):
            raise ValueError(
                f"direction должен быть '{FADE_IN}' или '{FADE_OUT}', "
                f"получено '{direction}'"
            )
        if envelope not in (ENVELOPE_LINEAR, ENVELOPE_QUADRATIC):
            raise ValueError(
                f"envelope должен быть '{ENVELOPE_LINEAR}' или "
                f"'{ENVELOPE_QUADRATIC}', получено '{envelope}'"
            )

        self.duration_seconds = duration_seconds
        self.direction = direction
        self.envelope = envelope

    def apply(self, audio_file: AudioFile) -> AudioFile:
        """
        Применить fade-in или fade-out к аудиофайлу.

        Алгоритм (раздел 2.3.5):
        1. Преобразовать байты сэмплов в массив int16.
        2. Определить число кадров для обработки (N) и стартовый кадр.
        3. Для каждого кадра в зоне fade-операции вычислить γ(i) и
           умножить сэмплы на него — формула (10).
        4. Записать результат обратно в audio_file.samples.

        :param audio_file: аудиофайл (модифицируется in-place)
        :return: тот же объект audio_file
        """
        channels = audio_file.channels
        samples = samples_to_array(audio_file.samples, audio_file.bits_per_sample)

        # Общее число кадров в файле
        total_frames = len(samples) // channels

        # Число кадров для fade-обработки (N в формулах)
        n_fade_frames = int(self.duration_seconds * audio_file.sample_rate)
        # Безопасное ограничение: fade не может быть длиннее всего файла
        n_fade_frames = min(n_fade_frames, total_frames)

        # Если обрабатывать нечего (фрагмент слишком короткий) — выходим
        if n_fade_frames < 2:
            return audio_file

        # Определяем стартовый кадр зоны обработки.
        # Для fade-in это начало файла, для fade-out — последние N кадров.
        if self.direction == FADE_IN:
            start_frame = 0
        else:  # FADE_OUT
            start_frame = total_frames - n_fade_frames

        # Шаг 3: применяем огибающую по формуле (10).
        # Для каждого кадра в зоне fade — умножаем сэмплы всех каналов
        # на одно и то же значение γ(i).
        for i in range(n_fade_frames):
            gamma = self._envelope(i, n_fade_frames)
            frame_idx = start_frame + i

            for ch in range(channels):
                element_idx = frame_idx * channels + ch
                # Формула (10): S'[i] = S[i] · γ(i)
                samples[element_idx] = clamp_int16(samples[element_idx] * gamma)

        # Шаг 4: записываем обратно
        audio_file.samples = array_to_samples(samples, audio_file.bits_per_sample)
        return audio_file

    def _envelope(self, i: int, n: int) -> float:
        """
        Вычислить значение огибающей γ(i).

        Для fade-in огибающая нарастает от 0 до 1 по индексу i.
        Для fade-out — по формулировке из курсовой работы, раздел 2.3.5:
        «огибающая инвертируется по индексу». То есть в первом кадре
        fade-out участка γ = 1, в последнем γ = 0.

        :param i: индекс кадра в зоне fade-операции (0..N−1)
        :param n: общая длительность fade-операции в кадрах
        :return: значение γ(i) в диапазоне [0, 1]
        """
        # Для fade-out инвертируем индекс — это даёт нужное направление
        # без необходимости отдельных формул для нарастания и затухания.
        if self.direction == FADE_OUT:
            effective_i = n - 1 - i
        else:
            effective_i = i

        # Нормированная позиция в [0, 1]
        ratio = effective_i / (n - 1)

        if self.envelope == ENVELOPE_LINEAR:
            # Формула (11): γ(i) = i / (N − 1)
            return ratio
        # Формула (12): γ(i) = (i / (N − 1))²
        return ratio * ratio
