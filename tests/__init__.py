# Пакет тестов.
#
# Файл нужен, чтобы `python -m unittest tests.test_edge_cases` находил именно
# локальный пакет: без __init__.py Python подхватывает одноимённый пакет
# `tests` из site-packages (у него зависимость от pytest) и падает с
# ModuleNotFoundError.
