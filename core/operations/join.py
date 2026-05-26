"""
Операции склейки аудиофайлов.

Содержит два класса операций:
- JoinOperation             — простая конкатенация без перехода
- CrossfadeJoinOperation    — склейка с плавным переходом (кроссфейдом)
                              по линейной модели или модели равной мощности

CrossfadeJoinOperation реализует раздел 2.3.4 курсовой работы:
псевдокод 2.3 и формулы (6)–(9).
"""
import array
import math
from typing import List

from core.audiofile import AudioFile
from core.operations.base import AudioOperation
from core.operations.pcm_utils import (
    array_to_samples,
    clamp_int16,
    samples_to_array,
    validate_compatible,
)

# Константы режимов кроссфейда
CROSSFADE_LINEAR = "linear"           # линейная модель (формулы 6, 7)
CROSSFADE_EQUAL_POWER = "equal_power" # модель равной мощности (формулы 8, 9)


class JoinOperation(AudioOperation):
    """
    Простая склейка нескольких аудиофайлов без перехода.

    Файлы конкатенируются последовательно: сэмплы первого файла,
    затем второго, и так далее. Все файлы должны иметь одинаковые
    параметры (частота, число каналов, разрядность).

    На стыках возможны щелчки, если значения сэмплов в конце одного
    файла и в начале следующего сильно различаются. Для плавного
    перехода используется CrossfadeJoinOperation.
    """

    def __init__(self, other_files: List[AudioFile]):
        """
        :param other_files: список файлов для добавления после основного.
                            Порядок в списке сохраняется при склейке.
        """
        if not other_files:
            raise ValueError("Список файлов для склейки не должен быть пустым")
        self.other_files = other_files

    def apply(self, first: AudioFile) -> AudioFile:
        """
        Склеить first с файлами из other_files.

        :param first: первый файл (модифицируется in-place)
        :return: тот же объект first с расширенными сэмплами
        """
        # Накапливаем сэмплы в bytearray — это эффективнее, чем
        # многократное создание новых bytes через конкатенацию.
        combined = bytearray(first.samples)

        for other in self.other_files:
            validate_compatible(first, other)
            combined.extend(other.samples)

        first.samples = bytes(combined)

        # Пересчитываем длительность по общему числу кадров
        total_frames = len(first.samples) // first.bytes_per_frame
        first.duration = total_frames / first.sample_rate

        return first


class CrossfadeJoinOperation(AudioOperation):
    """
    Склейка аудиофайлов с плавным переходом (кроссфейдом).

    Реализует псевдокод 2.3 из раздела 2.3.4 курсовой работы.
    На стыке двух треков их сэмплы накладываются: конец первого
    затухает по огибающей α, начало второго нарастает по огибающей β.

    Поддерживаются две модели огибающих:
    - "linear" — линейная (формулы (6), (7) из курсовой);
      α(j) + β(j) = 1, подходит для коррелированных сигналов
      (например, продолжение одной мелодии).
    - "equal_power" — равной мощности (формулы (8), (9));
      α²(j) + β²(j) = 1, подходит для некоррелированных источников
      (например, разные подкасты, разные альбомы).
    """

    def __init__(
        self,
        other_files: List[AudioFile],
        crossfade_seconds: float = 1.0,
        mode: str = CROSSFADE_LINEAR,
    ):
        """
        :param other_files: список файлов для добавления после основного
        :param crossfade_seconds: длительность зоны кроссфейда в секундах
        :param mode: модель огибающих, "linear" или "equal_power"
        :raises ValueError: при некорректных параметрах
        """
        if not other_files:
            raise ValueError("Список файлов для склейки не должен быть пустым")
        if crossfade_seconds <= 0:
            raise ValueError(
                f"Длительность кроссфейда должна быть положительной, "
                f"получено {crossfade_seconds}"
            )
        if mode not in (CROSSFADE_LINEAR, CROSSFADE_EQUAL_POWER):
            raise ValueError(
                f"mode должен быть '{CROSSFADE_LINEAR}' или "
                f"'{CROSSFADE_EQUAL_POWER}', получено '{mode}'"
            )

        self.other_files = other_files
        self.crossfade_seconds = crossfade_seconds
        self.mode = mode

    def apply(self, first: AudioFile) -> AudioFile:
        """
        Склеить first с файлами из other_files, накладывая кроссфейд.

        Кроссфейд применяется последовательно: сначала между first и
        other_files[0], потом между результатом и other_files[1], и так
        далее.

        :param first: первый файл (модифицируется in-place)
        :return: тот же объект first с расширенными сэмплами
        """
        for other in self.other_files:
            validate_compatible(first, other)
            self._crossfade_two(first, other)
        return first

    def _crossfade_two(self, file_a: AudioFile, file_b: AudioFile) -> None:
        """
        Применить кроссфейд между двумя файлами; результат записывается
        в file_a (in-place).

        Реализация псевдокода 2.3:
        1. Создать массив C размера N_A + N_B − K кадров.
        2. Скопировать в начало C первые (N_A − K) кадров из A.
        3. В зону перекрытия записать смесь A и B с весами α, β.
        4. Скопировать в конец C оставшиеся (N_B − K) кадров из B.
        5. Сохранить результат в file_a.

        В коде индексация ведётся не по кадрам, а по элементам массива
        int16. Для стерео каждый кадр — это два элемента (L и R),
        поэтому индекс элемента = индекс_кадра * channels + номер_канала.
        """
        channels = file_a.channels

        # Преобразуем сырые байты в массивы int16 для математических операций
        samples_a = samples_to_array(file_a.samples, file_a.bits_per_sample)
        samples_b = samples_to_array(file_b.samples, file_b.bits_per_sample)

        # Размеры в кадрах (а не в элементах массива)
        n_a_frames = len(samples_a) // channels
        n_b_frames = len(samples_b) // channels

        # Длительность кроссфейда в кадрах
        k_frames = int(self.crossfade_seconds * file_a.sample_rate)
        # Защита: K не может быть больше длины любого из треков
        k_frames = min(k_frames, n_a_frames, n_b_frames)
        if k_frames <= 0:
            # Если кроссфейд не помещается — деградируем до простой склейки
            file_a.samples = file_a.samples + file_b.samples
            total_frames = len(file_a.samples) // file_a.bytes_per_frame
            file_a.duration = total_frames / file_a.sample_rate
            return

        # Шаг 1: создаём массив C для результата
        result_frames = n_a_frames + n_b_frames - k_frames
        result_elements = result_frames * channels
        # Создание array.array нужной длины, заполненного нулями
        result_samples = array.array("h", [0] * result_elements)

        # Шаг 2: начало A без последних K кадров — копируем как есть.
        # Используем срез массива (это быстрее, чем поэлементный цикл).
        head_end = (n_a_frames - k_frames) * channels
        result_samples[:head_end] = samples_a[:head_end]

        # Шаг 3: зона перекрытия — наложение с весовыми огибающими.
        # Для каждого кадра j (j ∈ [0, K)) вычисляем α(j) и β(j),
        # затем для каждого канала пересчитываем результирующий сэмпл.
        for j_frame in range(k_frames):
            alpha = self._alpha(j_frame, k_frames)
            beta = self._beta(j_frame, k_frames)

            # Кадр в массиве A: позиция начинается с (N_A - K + j_frame)
            a_frame_idx = n_a_frames - k_frames + j_frame
            # Кадр в массиве B: позиция j_frame
            b_frame_idx = j_frame
            # Тот же кадр в результирующем массиве
            r_frame_idx = a_frame_idx

            for ch in range(channels):
                a_sample = samples_a[a_frame_idx * channels + ch]
                b_sample = samples_b[b_frame_idx * channels + ch]
                # Формула наложения из псевдокода 2.3:
                # C[i] = A[i] · α(j) + B[j] · β(j)
                mixed = a_sample * alpha + b_sample * beta
                result_samples[r_frame_idx * channels + ch] = clamp_int16(mixed)

        # Шаг 4: остаток B после первых K кадров — копируем как есть.
        b_tail_start_in_b = k_frames * channels
        b_tail_start_in_result = (n_a_frames) * channels   # после зоны перекрытия
        result_samples[b_tail_start_in_result:] = samples_b[b_tail_start_in_b:]

        # Шаг 5: сохраняем результат
        file_a.samples = array_to_samples(result_samples, file_a.bits_per_sample)
        file_a.duration = result_frames / file_a.sample_rate

    def _alpha(self, j: int, k: int) -> float:
        """
        Вычислить значение огибающей α(j) для затухания первого трека.

        :param j: индекс кадра в зоне перекрытия (0..K−1)
        :param k: общая длительность кроссфейда в кадрах
        :return: коэффициент усиления в диапазоне [0, 1]
        """
        if self.mode == CROSSFADE_LINEAR:
            # Формула (6): α(j) = 1 − j / K
            return 1.0 - j / k
        # Формула (8): α(j) = cos(j · π / (2K))
        return math.cos((j * math.pi) / (2 * k))

    def _beta(self, j: int, k: int) -> float:
        """
        Вычислить значение огибающей β(j) для нарастания второго трека.

        :param j: индекс кадра в зоне перекрытия (0..K−1)
        :param k: общая длительность кроссфейда в кадрах
        :return: коэффициент усиления в диапазоне [0, 1]
        """
        if self.mode == CROSSFADE_LINEAR:
            # Формула (7): β(j) = j / K
            return j / k
        # Формула (9): β(j) = sin(j · π / (2K))
        return math.sin((j * math.pi) / (2 * k))
