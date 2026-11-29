// assets/js/ui-utils.js

/**
 * Экранирование текста для вставки в HTML.
 * Данные из БД и ответы LLM считаются недоверенными: без экранирования
 * название песни, вывод модели или текст ошибки становятся XSS-вектором.
 */
export function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    })[ch]);
}

/** Экранирует текст и превращает переводы строк в <br> (безопасный nl2br). */
export function nl2br(value) {
    return esc(value).replace(/\n/g, '<br>');
}

// --- Работа с localStorage ---
// Все ключи приложения начинаются с lyricai_. Тема — предпочтение интерфейса,
// а не данные пользователя, поэтому переживает выход из аккаунта.
const STORAGE_PREFIX = 'lyricai_';
const PERSISTENT_KEYS = new Set(['lyricai_theme']);

// Всё, что относится к открытому документу. Должно исчезать и при logout,
// и при «New Song»: иначе текст прошлой песни достаётся следующему человеку
// за тем же браузером (и подмешивается в Agent).
const DOCUMENT_KEYS = [
    'lyricai_title',
    'lyricai_original',
    'lyricai_translation',
    'lyricai_structure',
    'lyricai_mood',
    'lyricai_metaphors',
    'lyricai_refined',
    'lyricai_current_song_id',
    'lyricai_key',
    'lyricai_bpm',
    'lyricai_chords_verse',
    'lyricai_chords_chorus',
    'lyricai_targetLang',
    'lyricai_last_refined_method',
];

/** Полная очистка пользовательских данных (включая токен), кроме темы. */
export function clearUserData() {
    // Используем стандартный API Storage (length/key), а не Object.keys:
    // так поведение не зависит от того, как движок отдаёт ключи свойствами.
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i += 1) {
        const key = localStorage.key(i);
        if (key && key.startsWith(STORAGE_PREFIX) && !PERSISTENT_KEYS.has(key)) {
            toRemove.push(key);
        }
    }
    toRemove.forEach((key) => localStorage.removeItem(key));
}

/** Очистка данных текущего документа; токен и тема сохраняются. */
export function clearDocumentState() {
    DOCUMENT_KEYS.forEach((key) => localStorage.removeItem(key));
}

export function applyTheme() {
    const isDark = localStorage.getItem('lyricai_theme') === 'dark';
    document.documentElement.classList.toggle('dark', isDark);
}

export function toggleTheme() {
    const current = localStorage.getItem('lyricai_theme');
    localStorage.setItem('lyricai_theme', current === 'dark' ? 'light' : 'dark');
    applyTheme();
}

export function isAuthPage() {
    const path = window.location.pathname.toLowerCase();
    return path.includes('registration.html') || 
           path.endsWith('/registration') || 
           path.endsWith('/registration/');
}

export function showToast(message, type = 'info') {
    // Basic alert fallback for now, could be replaced with a nice UI toast
    console.log(`[${type.toUpperCase()}] ${message}`);
    if (type === 'error') {
        alert(`Error: ${message}`);
    } else {
        alert(message);
    }
}
