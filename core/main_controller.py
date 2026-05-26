"""
Слой управления приложением Audio Editor.

Модуль содержит класс MainController — единую точку входа для слоя
представления (пакет ui/) в ядро приложения. Графический интерфейс
обращается только к контроллеру и не работает напрямую ни с
BatchProcessor, ни с функцией open_audio_file, ни с реализациями
форматов из пакета formats/.

Архитектурно модуль соответствует слою управления (контроллеров)
из раздела 2.2.1 курсовой работы — промежуточному звену между
слоем представления (ui/) и слоем предметной области (core/).
"""
from typing import List

from core.audiofile import AudioFile
from core.batch_processor import (
    BatchJob,
    BatchProcessor,
    CompleteCallback,
    ErrorCallback,
    ProgressCallback,
)
from core.operations import AudioOperation, open_audio_file

# BatchJob реэкспортируется из этого модуля, чтобы слой представления
# мог формировать задачи пакетной обработки, не импортируя напрямую
# core.batch_processor (UI работает с ядром только через контроллер).
__all__ = ["MainController", "BatchJob"]


class MainController:
    """
    Контроллер приложения — слой управления из раздела 2.2.1 курсовой.

    MainController инкапсулирует всё взаимодействие слоя представления
    с ядром: открытие аудиофайлов, сохранение метаданных, применение
    операций и пакетную обработку. Графический интерфейс вызывает
    только публичные методы контроллера и не знает, какой класс
    открывает файл и как устроена фоновая обработка.

    Внутри контроллер держит единственный экземпляр BatchProcessor и
    создаёт его сам. UI не создаёт BatchProcessor напрямую — доступ
    к фоновой обработке возможен только через методы apply_operation()
    и batch_process().
    """

    def __init__(self) -> None:
        # Единственный на всё приложение менеджер пакетной обработки.
        # Контроллер владеет им единолично; наружу BatchProcessor
        # не отдаётся.
        self._processor: BatchProcessor = BatchProcessor()

    # ------------------------------------------------------------------
    # Операции с одиночным файлом (синхронные)
    # ------------------------------------------------------------------

    def open_file(self, path: str) -> AudioFile:
        """
        Открыть аудиофайл с автоматическим определением формата.

        Формат (WAV, MP3, OGG) определяется по расширению, файл
        читается с диска, и возвращается готовый объект AudioFile
        с заполненными параметрами звука, сэмплами и метаданными.

        :param path: путь к аудиофайлу на диске
        :return: прочитанный объект AudioFile
        :raises ValueError: если формат файла не поддерживается
        """
        return open_audio_file(path)

    def save_metadata(self, audio_file: AudioFile) -> None:
        """
        Сохранить аудиофайл вместе с отредактированными метаданными.

        Запись выполняется по текущему пути файла (audio_file.path).
        Метод write() конкретного формата сериализует универсальный
        объект Metadata в свою систему тегов: ID3v2 для MP3, Vorbis
        Comments для OGG, RIFF INFO для WAV.

        :param audio_file: аудиофайл с актуальными метаданными
        """
        audio_file.write(audio_file.path)

    # ------------------------------------------------------------------
    # Фоновая обработка (асинхронная, через BatchProcessor)
    # ------------------------------------------------------------------

    def apply_operation(
        self,
        audio_file: AudioFile,
        operation: AudioOperation,
        output_path: str,
        on_progress: ProgressCallback,
        on_error: ErrorCallback,
        on_complete: CompleteCallback,
    ) -> None:
        """
        Применить одну операцию к одному файлу в фоновом потоке.

        Это частный случай пакетной обработки с одной задачей.
        Операция применяется к файлу на диске по пути audio_file.path
        (BatchProcessor открывает файл заново в фоновом потоке),
        результат записывается в output_path.

        Метод не блокирует вызывающий поток. О ходе работы сообщается
        через коллбеки; прогресс измеряется в файлах (для одной
        операции это всегда «1 из 1»), а не в процентах.

        :param audio_file: исходный аудиофайл (используется его путь)
        :param operation: операция редактирования
        :param output_path: путь для сохранения результата
        :param on_progress: коллбек прогресса (current, total, file_name)
        :param on_error: коллбек ошибки (file_name, exception)
        :param on_complete: коллбек завершения (без аргументов)
        :raises RuntimeError: если фоновая обработка уже идёт
        """
        job = BatchJob(
            input_path=audio_file.path,
            output_path=output_path,
            operations=[operation],
        )
        self.batch_process([job], on_progress, on_error, on_complete)

    def batch_process(
        self,
        jobs: List[BatchJob],
        on_progress: ProgressCallback,
        on_error: ErrorCallback,
        on_complete: CompleteCallback,
    ) -> None:
        """
        Применить пакет операций к списку файлов в фоновом потоке.

        Каждая задача BatchJob описывает один входной файл, набор
        операций и путь для сохранения. Задачи выполняются
        последовательно в фоновом потоке; метод возвращает
        управление сразу.

        Коллбеки вызываются из фонового потока — слой представления
        обязан сам переносить обновление виджетов в свой главный
        поток (для tkinter — через метод after()).

        :param jobs: список задач пакетной обработки
        :param on_progress: коллбек прогресса (current, total, file_name)
        :param on_error: коллбек ошибки (file_name, exception)
        :param on_complete: коллбек завершения (без аргументов)
        :raises RuntimeError: если фоновая обработка уже идёт
        """
        self._processor.set_progress_callback(on_progress)
        self._processor.set_error_callback(on_error)
        self._processor.set_complete_callback(on_complete)
        self._processor.start(jobs)

    # ------------------------------------------------------------------
    # Состояние фоновой обработки
    # ------------------------------------------------------------------

    def is_busy(self) -> bool:
        """
        Проверить, идёт ли сейчас фоновая обработка.

        :return: True, если BatchProcessor выполняет пакет задач
        """
        return self._processor.is_running()

    def cancel(self) -> None:
        """
        Запросить отмену текущей фоновой обработки.

        Отмена срабатывает после завершения обработки текущего файла:
        прервать запись файла в середине нельзя без риска повредить
        результат. Если обработка не идёт — вызов ничего не делает.
        """
        self._processor.cancel()
