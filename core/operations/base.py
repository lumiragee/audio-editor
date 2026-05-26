"""
Базовый класс аудиооперации.

Все операции редактирования наследуются от AudioOperation и
реализуют метод apply(). Это позволяет единообразно применять
операции в пакетной обработке (этап 4) — BatchProcessor работает
с любыми операциями через общий интерфейс.
"""
from abc import ABC, abstractmethod

from core.audiofile import AudioFile


class AudioOperation(ABC):
    """
    Абстрактный базовый класс для всех операций над аудиофайлом.

    Каждый подкласс должен реализовать метод apply(), который принимает
    AudioFile, выполняет своё преобразование и возвращает изменённый
    AudioFile.

    По умолчанию операции модифицируют переданный объект in-place
    и возвращают ту же ссылку. Это упрощает построение цепочек:
        normalized = NormalizeOperation().apply(audio_file)
        # normalized — это тот же объект, что и audio_file
    """

    @abstractmethod
    def apply(self, audio_file: AudioFile) -> AudioFile:
        """
        Применить операцию к аудиофайлу.

        :param audio_file: исходный аудиофайл
        :return: модифицированный аудиофайл (как правило, тот же объект)
        """
        ...
