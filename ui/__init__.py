"""
Графический интерфейс приложения на customtkinter.

Структура:
- main_window.py        — главное окно (MainWindow), компоновка панелей
- file_list_panel.py    — панель списка загруженных файлов
- metadata_panel.py     — панель редактирования метаданных
- operations_panel.py   — панель выбора и настройки операций
- dialogs.py            — модальные диалоги
- ui_utils.py           — вспомогательные функции и константы

Архитектура (см. раздел 2.2 курсовой работы): UI обращается
к контроллеру MainController (слой управления, реализован
в core/main_controller.py), который инкапсулирует доступ
к BatchProcessor и к открытию аудиофайлов.
"""
from ui.main_window import MainWindow

__all__ = ["MainWindow"]
