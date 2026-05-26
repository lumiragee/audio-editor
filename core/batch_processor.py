"""
Менеджер пакетной обработки аудиофайлов.

BatchProcessor принимает список путей к файлам и список операций,
применяет их к каждому файлу и сохраняет результат на диск.
Обработка выполняется в фоновом потоке через стандартный модуль
threading — это обеспечивает неблокирующий интерфейс при долгих
операциях, как требует НФТ-3.

О прогрессе сообщается через коллбеки — функции, передаваемые
извне. Внешний код подписывается на события прогресса, ошибки
и завершения и обновляет своё состояние, не делая никаких
допущений о деталях обработки.

Архитектурно BatchProcessor — это менеджер пакетной обработки,
используемый слоем управления (классом MainController). Сам он
к слою управления не относится: слой управления инкапсулирует
вызовы BatchProcessor и предоставляет UI единый фасад работы
с ядром.
"""
import os
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional

from core.audiofile import AudioFile
from core.operations import AudioOperation, open_audio_file


# Типы коллбеков. Алиасы введены для читаемости и единообразия
# в сигнатурах методов.
ProgressCallback = Callable[[int, int, str], None]
ErrorCallback = Callable[[str, Exception], None]
CompleteCallback = Callable[[], None]


@dataclass
class BatchJob:
    """
    Описание одной задачи пакетной обработки.

    Каждая задача — это один входной файл + список операций + путь
    для сохранения. BatchProcessor получает список таких задач и
    выполняет их последовательно.
    """
    input_path: str                       # путь к исходному файлу
    output_path: str                      # путь для сохранения результата
    operations: List[AudioOperation]      # операции в порядке применения


class BatchProcessor:
    """
    Менеджер пакетной обработки.

    Использование (типичный сценарий из UI):
        processor = BatchProcessor()
        processor.set_progress_callback(on_progress)
        processor.set_error_callback(on_error)
        processor.set_complete_callback(on_complete)

        jobs = [BatchJob(...), BatchJob(...), ...]
        processor.start(jobs)
        # processor.start() возвращает управление сразу,
        # обработка идёт в фоне

        # Если надо прервать:
        processor.cancel()
    """

    def __init__(self):
        # Коллбеки уведомлений — все опциональны.
        # Если коллбек не задан, BatchProcessor просто выполнит работу
        # молча.
        self._progress_callback: Optional[ProgressCallback] = None
        self._error_callback: Optional[ErrorCallback] = None
        self._complete_callback: Optional[CompleteCallback] = None

        # Внутреннее состояние
        self._thread: Optional[threading.Thread] = None
        self._cancel_event = threading.Event()

    # --- Регистрация коллбеков ---

    def set_progress_callback(self, callback: ProgressCallback) -> None:
        """
        Установить коллбек прогресса.

        Коллбек получает три аргумента:
        - current: int — номер текущего файла (1-based)
        - total: int — общее число файлов
        - file_name: str — имя обрабатываемого файла без полного пути
        """
        self._progress_callback = callback

    def set_error_callback(self, callback: ErrorCallback) -> None:
        """
        Установить коллбек ошибки.

        Вызывается при ошибке обработки конкретного файла.
        Аргументы: имя файла и объект исключения.
        Обработка остальных файлов продолжается.
        """
        self._error_callback = callback

    def set_complete_callback(self, callback: CompleteCallback) -> None:
        """
        Установить коллбек завершения.

        Вызывается один раз, когда вся пакетная задача завершилась
        (успешно или с ошибками). Аргументов нет.
        """
        self._complete_callback = callback

    # --- Управление обработкой ---

    def start(self, jobs: List[BatchJob]) -> None:
        """
        Запустить пакетную обработку в фоновом потоке.

        Метод не блокирует вызывающий поток — обработка идёт асинхронно.
        Уведомления о ходе работы приходят через коллбеки.

        :param jobs: список задач для обработки
        :raises RuntimeError: если уже запущена другая пакетная задача
        """
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError(
                "Пакетная обработка уже запущена. Дождитесь её завершения "
                "или вызовите cancel()."
            )

        self._cancel_event.clear()

        # Поток запускается через стандартный механизм threading.Thread.
        # daemon=True означает, что поток не помешает завершению программы,
        # если основной поток закрылся.
        self._thread = threading.Thread(
            target=self._run,
            args=(jobs,),
            daemon=True,
        )
        self._thread.start()

    def cancel(self) -> None:
        """
        Запросить отмену текущей пакетной обработки.

        Отмена происходит после завершения обработки текущего файла —
        мгновенно прервать операцию в середине нельзя без риска
        повредить выходной файл. После отмены вызывается коллбек
        завершения, как и при штатном окончании работы.
        """
        self._cancel_event.set()

    def is_running(self) -> bool:
        """Проверить, идёт ли в данный момент обработка."""
        return self._thread is not None and self._thread.is_alive()

    def wait(self) -> None:
        """
        Заблокировать вызывающий поток до завершения обработки.

        Полезно для тестов и сценариев без UI, где нужно дождаться
        результата перед продолжением.
        """
        if self._thread is not None:
            self._thread.join()

    # --- Внутренняя реализация (выполняется в фоновом потоке) ---

    def _run(self, jobs: List[BatchJob]) -> None:
        """
        Основной цикл обработки. Выполняется в фоновом потоке.
        """
        total = len(jobs)

        for idx, job in enumerate(jobs, start=1):
            # Проверка флага отмены перед каждым файлом
            if self._cancel_event.is_set():
                break

            file_name = os.path.basename(job.input_path)
            self._notify_progress(idx, total, file_name)

            try:
                self._process_one(job)
            except Exception as error:
                # Ошибка обработки одного файла не должна остановить
                # всю пакетную задачу — сообщаем через коллбек и идём дальше.
                self._notify_error(file_name, error)

        self._notify_complete()

    def _process_one(self, job: BatchJob) -> None:
        """
        Обработать одну задачу: открыть файл, применить операции, сохранить.

        :param job: описание задачи
        """
        # Открываем файл — формат определяется автоматически по расширению
        audio: AudioFile = open_audio_file(job.input_path)

        # Применяем все операции по порядку.
        # Каждая операция возвращает AudioFile — обычно тот же объект
        # (модифицированный in-place), но ConvertOperation возвращает
        # новый объект другого формата.
        for operation in job.operations:
            audio = operation.apply(audio)

        # Сохраняем результат на диск
        audio.write(job.output_path)

    # --- Безопасные вызовы коллбеков ---

    def _notify_progress(self, current: int, total: int, file_name: str) -> None:
        """Вызвать коллбек прогресса, если он задан."""
        if self._progress_callback is not None:
            try:
                self._progress_callback(current, total, file_name)
            except Exception:
                # Ошибка в коллбеке UI не должна ломать обработку
                pass

    def _notify_error(self, file_name: str, error: Exception) -> None:
        """Вызвать коллбек ошибки, если он задан."""
        if self._error_callback is not None:
            try:
                self._error_callback(file_name, error)
            except Exception:
                pass

    def _notify_complete(self) -> None:
        """Вызвать коллбек завершения, если он задан."""
        if self._complete_callback is not None:
            try:
                self._complete_callback()
            except Exception:
                pass
