"""
Аудиооперации редактирования.

Каждая операция работает с PCM-сэмплами объекта AudioFile.
Соответствие алгоритмов разделам и формулам курсовой работы:
- TrimOperation             — раздел 2.3.3, формулы (1), (4), (5)
- JoinOperation             — раздел 2.3.4 (без кроссфейда)
- CrossfadeJoinOperation    — раздел 2.3.4, формулы (6)–(9)
- FadeOperation             — раздел 2.3.5, формулы (10)–(12)
- NormalizeOperation        — раздел 2.3.6, формулы (13)–(14)
- ConvertOperation          — конвертация между форматами

Все операции наследуются от AudioOperation (base.py) и реализуют
шаблонный метод apply(audio_file) -> AudioFile.
"""
from core.operations.base import AudioOperation
from core.operations.convert import ConvertOperation, detect_format, open_audio_file
from core.operations.fade import FadeOperation
from core.operations.join import CrossfadeJoinOperation, JoinOperation
from core.operations.normalize import NormalizeOperation
from core.operations.trim import TrimOperation

__all__ = [
    "AudioOperation",
    "ConvertOperation",
    "CrossfadeJoinOperation",
    "FadeOperation",
    "JoinOperation",
    "NormalizeOperation",
    "TrimOperation",
    "detect_format",
    "open_audio_file",
]
