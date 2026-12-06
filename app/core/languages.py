"""Единый список языков перевода.

Ключ — значение, которое уходит в промпт как target_language и хранится в
localStorage; значение — подпись для выпадающего списка.

Тот же список продублирован в разметке (index.html), чтобы выпадающий список
работал без обращения к API. Бэкенд — источник истины: если разметку обновят,
а этот файл нет, запрос получит 422 вместо молчаливой отправки неизвестного
языка в модель.
"""

SUPPORTED_LANGUAGES: dict[str, str] = {
    # Базовый набор
    "English": "English",
    "English Slang": "English Slang",
    "American English": "American English",
    "Russian": "Russian (Русский)",
    "German": "German (Deutsch)",
    "French": "French (Français)",
    "Spanish": "Spanish (Español)",
    "Italian": "Italian (Italiano)",
    "Portuguese": "Portuguese (Português)",
    "Chinese": "Chinese (中文)",
    "Japanese": "Japanese (日本語)",
    "Korean": "Korean (한국어)",
    "Arabic": "Arabic (العربية)",
    "Turkish": "Turkish (Türkçe)",
    "Dutch": "Dutch (Nederlands)",
    "Swedish": "Swedish (Svenska)",
    "Norwegian": "Norwegian (Norsk)",
    "Polish": "Polish (Polski)",
    "Ukrainian": "Ukrainian (Українська)",
    # Расширение набора
    "Armenian": "Armenian (հայերէն / հայերեն)",
    "Basque": "Basque (euskara)",
    "Belarusian": "Belarusian",
    "Bengali": "Bengali (Bangla)",
    "Bulgarian": "Bulgarian (български)",
    "Burmese": "Burmese (Myanmar)",
    "Catalan": "Catalan (català)",
    "Czech": "Czech (český)",
    "Danish": "Danish (dansk)",
    "Estonian": "Estonian (eesti)",
    "Finnish": "Finnish (suomi)",
    "Georgian": "Georgian (kartuli)",
    "Haitian Creole": "Haitian Creole (kreyòl ayisyen)",
    "Hausa": "Hausa (Harshen)",
    "Hebrew": "Hebrew (Ivrit)",
    "Hindi": "Hindi (Hindī)",
    "Hungarian": "Hungarian (magyar)",
    "Icelandic": "Icelandic (íslenska)",
    "Irish": "Irish (Irish Gaelic)",
    "Jamaican Patois": "Jamaican Patois (Patwa, Jamiekan)",
    "Kazakh": "Kazakh (qazaqşa)",
    "Khmer": "Khmer (Cambodian)",
    "Latvian": "Latvian (latviešu)",
    "Lithuanian": "Lithuanian (lietuvių)",
    "Modern Greek": "Modern Greek (Νέα Ελληνικά)",
    "Persian": "Persian (Farsi)",
    "Romanian": "Romanian (română)",
    "Scottish Gaelic": "Scottish Gaelic (Gàidhlig)",
    "Serbian": "Serbian (srpski)",
    "Slovak": "Slovak (slovenský)",
    "Slovenian": "Slovenian (slovenščina)",
    "Swahili": "Swahili (Kiswahili)",
    "Tatar": "Tatar (tatarça / تاتارچا, تاتار تلی)",
    "Thai": "Thai (Phasa Thai)",
    "Vietnamese": "Vietnamese (tiếng Việt)",
    "Yiddish": "Yiddish (yidish)",
}

LANGUAGE_VALUES = frozenset(SUPPORTED_LANGUAGES)
