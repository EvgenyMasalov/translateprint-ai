"""Пакет приложения LyricAI Studio.

Файл делает ``app`` обычным пакетом, а не implicit namespace package:
без него mypy видит один и тот же модуль под двумя именами
(``db_session`` и ``app.core.db_session``), а установка пакета невозможна.
"""
