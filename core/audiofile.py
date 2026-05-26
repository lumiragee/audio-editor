"""
Базовый класс аудиофайла.

Определяет общий интерфейс для всех поддерживаемых форматов
(WAV, MP3, OGG). Конкретные реализации находятся в пакете formats/.
"""
from abc import ABC, abstractmethod

from core.metadata import Metadata


class AudioFile(ABC):
    """
    Абстрактный базовый класс аудиофайла.

    Унифицирует доступ к параметрам звука, к сэмплам и к метаданным
    независимо от конкретного формата хранения. Конкретные форматы
    (WavFile, Mp3File, OggFile) переопределяют методы read() и write()
    под свою специфику.
    """

    def __init__(self, path: str):
        """
        :param path: путь к аудиофайлу на диске
        """
        self.path: str = path
        self.format: str = ""              # имя формата ('WAV', 'MP3', 'OGG')
        self.duration: float = 0.0         # длительность, с
        self.sample_rate: int = 0          # частота дискретизации, Гц
        self.channels: int = 0             # число каналов (1 — моно, 2 — стерео)
        self.bits_per_sample: int = 0      # разрядность сэмпла, бит
        self.metadata: Metadata = Metadata()
        self.samples: bytes = b""          # сырые байты PCM-сэмплов

    @abstractmethod
    def read(self) -> None:
        """
        Прочитать файл с диска и заполнить все поля объекта.

        Конкретная реализация зависит от формата и определяется в
        подклассах. После вызова метода поля sample_rate, channels,
        bits_per_sample, duration, samples и metadata должны быть
        корректно заполнены.
        """
        ...

    @abstractmethod
    def write(self, output_path: str) -> None:
        """
        Записать содержимое объекта в файл.

        :param output_path: путь для сохранения
        """
        ...

    @property
    def bytes_per_frame(self) -> int:
        """
        Размер одного кадра сэмпла в байтах.

        Соответствует формуле (4) из главы 2 курсовой работы:
            B = c · (b / 8)
        где c — число каналов, b — разрядность сэмпла в битах.

        Кадр — это набор сэмплов всех каналов, относящихся к одному
        моменту времени. Для стерео 16 бит размер кадра равен 4 байта.
        """
        return self.channels * (self.bits_per_sample // 8)

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"path='{self.path}', "
            f"format='{self.format}', "
            f"duration={self.duration:.2f}s, "
            f"sample_rate={self.sample_rate}Hz, "
            f"channels={self.channels})"
        )
