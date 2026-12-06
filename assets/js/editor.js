// assets/js/editor.js
import { apiFetch } from './api.js';
import { showToast, esc, nl2br, clearDocumentState } from './ui-utils.js';
import { logout } from './auth.js';

let currentSongId = localStorage.getItem('lyricai_current_song_id');
let allSongs = [];

// Навигационная ссылка Agent: пока перевода нет — приглушена, после Copy Lyrics
// становится визуально идентичной активной вкладке Editor.
//
// Активное состояние не описывается списком классов повторно: хелпер копирует
// className у самой вкладки Editor, поэтому стили не разъедутся, если вёрстку
// навбара поменяют. Список ниже — только для выключенного состояния.
const NAV_AGENT_BASE = ["px-3", "py-1.5", "transition-all", "duration-300"];
const NAV_AGENT_DISABLED = ["opacity-50", "pointer-events-none", "text-xs", "font-bold", "text-slate-500"];

export function setAgentNavState(elements, enabled) {
    const nav = elements.navAgent;
    if (!nav) return;

    if (enabled) {
        const editorTab = document.querySelector('nav a[href="index.html"]');
        nav.className = editorTab
            ? editorTab.className
            : [...NAV_AGENT_BASE, "bg-white", "dark:bg-slate-700", "shadow-sm", "rounded-lg",
               "text-xs", "font-black", "text-slate-900", "dark:text-slate-100"].join(" ");
    } else {
        nav.className = [...NAV_AGENT_BASE, ...NAV_AGENT_DISABLED].join(" ");
    }

    // Выключенная ссылка не должна попадать в обход с клавиатуры и объявляться
    // скринридером как доступная.
    nav.setAttribute("aria-disabled", enabled ? "false" : "true");
    nav.tabIndex = enabled ? 0 : -1;

    // cursor-not-allowed не ставим ни в одном состоянии: у активной <a href>
    // браузер сам показывает «руку», а выключенную перехватывает pointer-events.
    nav.classList.remove("cursor-not-allowed", "cursor-pointer");
}

export async function initEditor(elements) {
    // Session check and profile
    const user = await fetchProfileData(elements);
    if (user) {
        document.getElementById('user-name').textContent = `${user.first_name} ${user.last_name}`;
    }

    // Event Listeners
    elements.songTitle.oninput = (e) => {
        localStorage.setItem("lyricai_title", e.target.value);
    };

    elements.saveBtn.onclick = () => saveSong(elements);
    
    document.getElementById('logout-btn').onclick = () => logout();

    elements.analyzeBtn.onclick = () => analyzeLyrics(elements);
    
    elements.copyLyricsBtn.onclick = () => copyLyrics(elements);

    initRecordButton(elements);
    
    elements.reportBtn.onclick = () => generatePDF(elements);

    document.getElementById('new-song-sidebar-btn').onclick = () => { 
        resetEditor(elements); 
        toggleLibrary(elements, false); 
    };

    document.getElementById('toggle-library-btn').onclick = () => toggleLibrary(elements, true);
    document.getElementById('close-library-btn').onclick = () => toggleLibrary(elements, false);
    document.getElementById('library-overlay').onclick = () => toggleLibrary(elements, false);

    document.getElementById('library-search-input').oninput = (e) => {
        const query = e.target.value.toLowerCase();
        renderSongList(elements, allSongs.filter(s => s.title.toLowerCase().includes(query)));
    };

    // Load initial state
    if (currentSongId && currentSongId !== 'null' && currentSongId !== 'undefined') {
        console.log("[Editor] Found existing song ID:", currentSongId);
    }
    
    // Enable Agent link if we already have a translation
    if (localStorage.getItem("lyricai_translation")) {
        setAgentNavState(elements, true);
    }
}

async function fetchProfileData(elements) {
    const response = await apiFetch('/me');
    if (response && response.ok) {
        const user = await response.json();
        document.getElementById('profile-first-name').value = user.first_name;
        document.getElementById('profile-last-name').value = user.last_name;
        document.getElementById('modal-user-email').textContent = user.email;
        document.getElementById('stat-total-songs').textContent = user.stats.total_songs;
        document.getElementById('modal-user-avatar').src = user.avatar_url || `https://ui-avatars.com/api/?name=${user.first_name}+${user.last_name}&background=B5EAD7`;
        
        const statusEl = document.getElementById('user-status-display');
        if (statusEl) {
            statusEl.textContent = user.contribution_level === 'Free' ? 'Standard Author' : `${user.contribution_level} Author`;
            statusEl.className = `text-xs font-black uppercase ${user.contribution_level === 'Free' ? 'text-slate-400' : 'text-primary'}`;
        }
        return user;
    }
    return null;
}

// --- Сохранение: сериализация, дедупликация, защита от «воскрешения» песни ---
// R1: два параллельных POST /songs для новой песни создавали дубликаты, потому
// что оба читали currentSongId = null. Теперь запросы идут строго по очереди,
// а id резолвится в момент выполнения — предыдущий запрос уже его проставил.
let saveChain = Promise.resolve();
let lastSavedKey = null;   // "<id>|<payload>" последнего успешного сохранения
let editGeneration = 0;    // растёт при загрузке/сбросе документа
let restoreBtnTimer = null;

function normalizeSongId(id) {
    return (!id || id === 'null' || id === 'undefined') ? null : id;
}

function buildSavePayload(elements) {
    return {
        title: elements.songTitle.value.trim() || 'Untitled',
        lyrics: elements.lyricsInput.value,
        structure: elements.analysis.innerText,
        metaphors: elements.metaphors.innerText,
        mood: elements.mood.innerText,
        translation: elements.poet.innerText,
        refined_lyrics: localStorage.getItem('lyricai_refined') || "",
        target_language: elements.targetLang.value,
        musical_key: localStorage.getItem("lyricai_key"),
        bpm: localStorage.getItem("lyricai_bpm"),
        chords_verse: localStorage.getItem("lyricai_chords_verse"),
        chords_chorus: localStorage.getItem("lyricai_chords_chorus")
    };
}

async function persistSong(payload, generation) {
    const songId = normalizeSongId(currentSongId);
    const fingerprint = `${songId || 'new'}|${JSON.stringify(payload)}`;

    // С момента прошлого успешного сохранения ничего не изменилось
    // (например, ручной «Save» сразу после автосохранения) — не шлём запрос.
    if (fingerprint === lastSavedKey) {
        console.log("[Editor] Save skipped: no changes since last save");
        return { skipped: true };
    }

    const response = await apiFetch('/songs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: songId, ...payload })
    });

    if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || `Save failed (${response.status})`);
    }

    const saved = await response.json();

    // Если документ не переключили, пока шёл запрос, — принимаем его id.
    // Иначе («New Song» или открыли другую песню) не «воскрешаем» старую.
    if (generation === editGeneration) {
        currentSongId = saved.id;
        localStorage.setItem('lyricai_current_song_id', saved.id);
        lastSavedKey = `${saved.id}|${JSON.stringify(payload)}`;
    } else {
        lastSavedKey = null;
        console.log("[Editor] Save finished for a previous document; id not adopted");
    }

    console.log("[Editor] Song saved:", saved.id);
    return { skipped: false, song: saved };
}

export function saveSong(elements, auto = false) {
    // Снимок содержимого делается сейчас: сохраняем то, что видел пользователь.
    const payload = buildSavePayload(elements);
    const generation = editGeneration;

    saveChain = saveChain
        .catch(() => {})   // ошибка предыдущего сохранения не рвёт очередь
        .then(() => persistSong(payload, generation));

    if (auto) {
        // Автосохранение не должно оставлять unhandled rejection и молчать об ошибке.
        return saveChain.catch((err) => {
            console.error("[Editor] Autosave Error:", err);
            showToast(`Autosave failed: ${err.message}`, "error");
            return null;
        });
    }

    const btn = elements.saveBtn;
    const originalHtml = btn.innerHTML;
    if (btn.disabled) {
        return Promise.resolve(null);   // повторный клик во время сохранения
    }
    if (restoreBtnTimer) {
        clearTimeout(restoreBtnTimer);
        restoreBtnTimer = null;
    }
    btn.disabled = true;
    btn.innerHTML = `<span class="material-symbols-outlined animate-spin">sync</span> Saving...`;

    return saveChain
        .then((result) => {
            if (result && result.skipped) {
                btn.innerHTML = originalHtml;
            } else {
                btn.innerHTML = `<span class="material-symbols-outlined text-green-500">check_circle</span> Saved`;
                restoreBtnTimer = setTimeout(() => {
                    btn.innerHTML = originalHtml;
                    restoreBtnTimer = null;
                }, 2000);
            }
        })
        .catch((err) => {
            console.error("[Editor] Save Error:", err);
            btn.innerHTML = originalHtml;
            showToast(err.message || "Save failed", "error");
        })
        .finally(() => {
            btn.disabled = false;
        });
}

function formatAIOutput(val, isHtml = true) {
    if (!val) return "";

    let text = "";   // исходный текст (нужен для localStorage)
    let html = "";   // уже безопасная разметка (только для ветки объекта)

    if (typeof val === 'string') {
        text = val;
    } else if (Array.isArray(val)) {
        text = val.map(item => (typeof item === 'object' ? JSON.stringify(item) : item)).join("\n");
    } else if (typeof val === 'object') {
        const commonKeys = ['text', 'content', 'output', 'lyrics', 'translation', 'result'];
        let found = false;
        for (let key of commonKeys) {
            if (val[key] && typeof val[key] === 'string') {
                text = val[key];
                found = true;
                break;
            }
        }
        if (!found) {
            const entries = Object.entries(val).map(([k, v]) => {
                const displayV = typeof v === 'object' ? JSON.stringify(v) : v;
                return { k, displayV: String(displayV ?? '') };
            });
            text = entries.map(({ k, displayV }) => `${k}: ${displayV}`).join("\n");
            if (isHtml) {
                // Экранируем значения, разметку <b> добавляем сами.
                html = entries.map(({ k, displayV }) => `<b>${esc(k)}:</b> ${esc(displayV)}`).join("<br>");
            }
        }
    } else {
        text = String(val);
    }

    if (!isHtml) return text;
    return html || nl2br(text);
}

async function analyzeLyrics(elements) {
    const text = elements.lyricsInput.value.trim();
    if (!text) return showToast("Enter lyrics!", "error");
    elements.analyzeBtn.disabled = true;
    elements.status.innerHTML = `<span class="flex h-2 w-2 rounded-full bg-blue-500 animate-pulse"></span> <span class="text-[10px] font-bold text-blue-500 uppercase">Processing</span>`;
    
    try {
        const response = await apiFetch('/webhook/analyze-lyrics', { 
            method: "POST", 
            headers: { "Content-Type": "application/json" }, 
            body: JSON.stringify({ chatInput: text, targetLanguage: elements.targetLang.value }) 
        });
        
        if (!response.ok) {
            const errBody = await response.json().catch(() => ({}));
            const detail = errBody.detail || `Analysis service error: ${response.status}`;
            throw new Error(response.status === 429 ? `Too many requests. ${detail}` : detail);
        }
        
        const data = await response.json();
        
        // Display formatted HTML
        elements.analysis.innerHTML = formatAIOutput(data.structure_output, true);
        elements.mood.innerHTML = formatAIOutput(data.mood_output, true);
        elements.metaphors.innerHTML = formatAIOutput(data.metaphors_output, true);
        elements.poet.innerHTML = formatAIOutput(data.poet_output, true);
        
        const music = data.musical_data || {};
        localStorage.setItem("lyricai_original", text);
        // Save clean strings to localStorage
        localStorage.setItem("lyricai_translation", formatAIOutput(data.poet_output, false));
        localStorage.setItem("lyricai_targetLang", elements.targetLang.value);
        localStorage.setItem("lyricai_structure", formatAIOutput(data.structure_output, false));
        localStorage.setItem("lyricai_mood", formatAIOutput(data.mood_output, false));
        localStorage.setItem("lyricai_metaphors", formatAIOutput(data.metaphors_output, false));
        localStorage.setItem("lyricai_key", music.key || "");
        localStorage.setItem("lyricai_bpm", music.bpm || "");
        localStorage.setItem("lyricai_chords_verse", music.chords_verse || "");
        localStorage.setItem("lyricai_chords_chorus", music.chords_chorus || "");

        setAgentNavState(elements, true);
        saveSong(elements, true);
    } catch (err) { showToast(err.message, "error"); } 
    finally { 
        elements.analyzeBtn.disabled = false; 
        elements.status.innerHTML = `<span class="flex h-2 w-2 rounded-full bg-green-500"></span> <span class="text-[10px] font-bold text-green-500 uppercase">Complete</span>`; 
    }
}

async function copyLyrics(elements) {
    const text = elements.poet.innerText;
    if (!text || text.includes("Awaiting")) return;

    // При отказе в доступе к буферу (нет разрешения, небезопасный контекст)
    // промис отклоняется: без catch это unhandled rejection, а интерфейс
    // радостно показывал «COPIED!», хотя ничего не скопировано.
    try {
        await navigator.clipboard.writeText(text);
    } catch (err) {
        console.error("[Editor] Clipboard error:", err);
        showToast(`Copy failed: ${err.message}`, "error");
        return;
    }

    // Sync for agent
    localStorage.setItem("lyricai_title", elements.songTitle.value || "Untitled");
    localStorage.setItem("lyricai_original", elements.lyricsInput.value);
    localStorage.setItem("lyricai_translation", text);
    setAgentNavState(elements, true);

    const originalHtml = elements.copyLyricsBtn.innerHTML;
    elements.copyLyricsBtn.innerHTML = `<span class="material-symbols-outlined text-green-500 text-sm">check</span> COPIED!`;
    setTimeout(() => elements.copyLyricsBtn.innerHTML = originalHtml, 2000);
}

function toggleLibrary(elements, show) {
    elements.librarySidebar.classList.toggle('-translate-x-full', !show);
    elements.libraryOverlay.classList.toggle('hidden', !show);
    if (show) fetchSongs(elements);
}

async function fetchSongs(elements) {
    const container = document.getElementById('song-list-container');
    try {
        const response = await apiFetch('/songs');
        if (!response || !response.ok) {
            throw new Error(`HTTP ${response ? response.status : 'network'}`);
        }
        allSongs = await response.json();
        renderSongList(elements, allSongs);
    } catch (err) {
        // Раньше промис отклонялся без обработки и сайдбар навсегда
        // оставался с надписью «Loading...».
        console.error("[Editor] Library load failed:", err);
        allSongs = [];
        if (container) {
            container.innerHTML = `<div class="text-center py-10 text-slate-400 italic text-sm">Could not load songs. Check your connection and reopen the library.</div>`;
        }
        showToast(`Library: ${err.message}`, "error");
    }
}

function renderSongList(elements, songs) {
    const container = document.getElementById('song-list-container');

    // Данные из БД экранируются, а обработчики навешиваются делегированием:
    // inline onclick="...'${s.id}'" был XSS-вектором и ломался на кавычке в id.
    container.innerHTML = songs.map(s => `
        <div class="group p-4 rounded-2xl hover:bg-white dark:hover:bg-slate-800 transition-all cursor-pointer border border-transparent hover:border-slate-100 dark:hover:border-slate-700">
            <div class="flex justify-between items-start mb-1" data-action="open" data-song-id="${esc(s.id)}">
                <h4 class="font-bold text-slate-800 dark:text-slate-200 truncate pr-4">${esc(s.title)}</h4>
                <span class="text-[9px] font-black text-slate-400 uppercase">${esc(new Date(s.updated_at).toLocaleDateString())}</span>
            </div>
            <div class="flex justify-between items-center">
                <p class="text-[10px] text-slate-400 truncate flex-1" data-action="open" data-song-id="${esc(s.id)}">${esc((s.lyrics || '').slice(0, 60))}...</p>
                <button data-action="delete" data-song-id="${esc(s.id)}" class="opacity-0 group-hover:opacity-100 p-1 hover:text-red-500 transition-all">
                    <span class="material-symbols-outlined text-sm">delete</span>
                </button>
            </div>
        </div>
    `).join('');

    container.onclick = (event) => {
        const node = event.target instanceof Element ? event.target : null;
        const target = node && node.closest('[data-action]');
        if (!target) return;
        event.stopPropagation();

        const id = target.dataset.songId;
        if (!id) return;
        if (target.dataset.action === 'open') loadSong(elements, id);
        if (target.dataset.action === 'delete') deleteSong(elements, id);
    };
}

async function loadSong(elements, id) {
    try {
        const response = await apiFetch(`/songs/${id}`);
        if (!response || !response.ok) {
            throw new Error(`Не удалось открыть песню (HTTP ${response ? response.status : 'network'})`);
        }
        const song = await response.json();
        currentSongId = song.id;
        localStorage.setItem('lyricai_current_song_id', song.id);
        editGeneration += 1;   // документ сменился: старые сохранения не должны перетирать его id
        lastSavedKey = null;
        elements.songTitle.value = song.title;
        elements.lyricsInput.value = song.lyrics;
        elements.analysis.innerHTML = nl2br(song.structure || "Awaiting scan...");
        elements.mood.innerHTML = nl2br(song.mood || "Waiting...");
        elements.metaphors.innerHTML = nl2br(song.metaphors || "Awaiting...");
        elements.poet.innerHTML = nl2br(song.translation || "Awaiting...");
        elements.targetLang.value = song.target_language || "English";

        // LocalStorage sync
        localStorage.setItem("lyricai_title", song.title);
        localStorage.setItem("lyricai_original", song.lyrics);
        localStorage.setItem("lyricai_translation", song.translation || "");
        localStorage.setItem("lyricai_structure", song.structure || "");
        localStorage.setItem("lyricai_mood", song.mood || "");
        localStorage.setItem("lyricai_metaphors", song.metaphors || "");
        localStorage.setItem("lyricai_key", song.musical_key || "");
        localStorage.setItem("lyricai_bpm", song.bpm || "");
        localStorage.setItem("lyricai_chords_verse", song.chords_verse || "");
        localStorage.setItem("lyricai_chords_chorus", song.chords_chorus || "");

        toggleLibrary(elements, false);
        if (song.lyrics) setAgentNavState(elements, true);
    } catch (err) {
        console.error("[Editor] Load song failed:", err);
        showToast(err.message, "error");
    }
}

async function deleteSong(elements, id) {
    if (!confirm('Delete this song?')) return;
    try {
        const response = await apiFetch(`/songs/${id}`, { method: 'DELETE' });
        if (!response || !response.ok) {
            throw new Error(`Не удалось удалить песню (HTTP ${response ? response.status : 'network'})`);
        }
        if (currentSongId === id) resetEditor(elements);
        fetchSongs(elements);
    } catch (err) {
        console.error("[Editor] Delete failed:", err);
        showToast(err.message, "error");
    }
}

function resetEditor(elements) {
    currentSongId = null;
    editGeneration += 1;   // новый документ: незавершённые сохранения не должны его «воскрешать»
    lastSavedKey = null;
    // Чистим все данные документа, а не два ключа: иначе текст прошлой песни
    // остаётся в localStorage и подмешивается в Agent для новой песни.
    clearDocumentState();
    elements.songTitle.value = '';
    elements.lyricsInput.value = '';
    elements.analysis.innerHTML = 'Awaiting scan...';
    elements.mood.innerHTML = 'Waiting...';
    elements.metaphors.innerHTML = 'Awaiting AI creative...';
    elements.poet.innerHTML = 'Awaiting AI creative generation...';
    setAgentNavState(elements, false);
}

async function generatePDF(elements) {
    const songTitle = elements.songTitle.value.trim() || "Untitled Song";
    const originalHtml = elements.reportBtn.innerHTML;
    elements.reportBtn.disabled = true;
    elements.reportBtn.innerHTML = `<span class="material-symbols-outlined text-xl animate-spin">sync</span> <span>Wait...</span>`;

    document.getElementById('pdf-song-title').textContent = songTitle;
    document.getElementById('pdf-date').textContent = new Date().toLocaleDateString();
    document.getElementById('pdf-original-lyrics').textContent = elements.lyricsInput.value;
    document.getElementById('pdf-translation').textContent = elements.poet.innerText;
    document.getElementById('pdf-mood').textContent = elements.mood.innerText;
    document.getElementById('pdf-structure').textContent = elements.analysis.innerText;
    document.getElementById('pdf-metaphors').textContent = elements.metaphors.innerText;
    
    document.getElementById('pdf-key').textContent = localStorage.getItem("lyricai_key") || "---";
    document.getElementById('pdf-bpm').textContent = (localStorage.getItem("lyricai_bpm") || "0") + " BPM";
    document.getElementById('pdf-chords-verse').textContent = localStorage.getItem("lyricai_chords_verse") || "---";
    document.getElementById('pdf-chords-chorus').textContent = localStorage.getItem("lyricai_chords_chorus") || "---";
    
    const opt = {
        margin: 10,
        filename: `${songTitle.replace(/\s+/g, '_')}_Report.pdf`,
        image: { type: 'jpeg', quality: 0.98 },
        html2canvas: { scale: 2, useCORS: true },
        jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' }
    };

    try { 
        await html2pdf().from(document.getElementById('pdf-template').innerHTML).set(opt).save(); 
    } catch (err) { 
        showToast('PDF export failed.', "error"); 
    }
    
    elements.reportBtn.innerHTML = originalHtml;
    elements.reportBtn.disabled = false;
}

// --- Запись речи (push-to-talk) -------------------------------------------
// Кнопка Record работает по удержанию: pointerdown начинает запись,
// отпускание останавливает и отправляет аудио на /webhook/transcribe.
// Распознаёт провайдер (whisper-large-v3-turbo), текст вставляется в каретку.
const STT_MAX_RECORD_MS = 60_000;   // защита от «забыл отпустить»
const STT_MIN_RECORD_MS = 600;      // короче — случайный клик, не отправляем

export function initRecordButton(elements) {
    const btn = elements.recordBtn;
    const input = elements.lyricsInput;
    if (!btn || !input || btn.dataset.recordReady === '1') return;
    btn.dataset.recordReady = '1';

    const label = btn.querySelector('#record-label');
    const icon = btn.querySelector('#record-icon');

    let recorder = null;
    let stream = null;
    let chunks = [];
    let startedAt = 0;
    let maxTimer = null;
    let busy = false;
    let releaseRequested = false;

    function setState(state) {
        btn.classList.remove('text-slate-400', 'hover:text-slate-600', 'text-red-500', 'text-primary');
        if (state === 'recording') {
            btn.classList.add('text-red-500');
            label.textContent = 'Recording…';
            icon.textContent = 'stop_circle';
        } else if (state === 'transcribing') {
            btn.classList.add('text-primary');
            label.textContent = 'Transcribing…';
            icon.textContent = 'hourglass_top';
        } else {
            btn.classList.add('text-slate-400', 'hover:text-slate-600');
            label.textContent = 'Record';
            icon.textContent = 'mic';
        }
    }

    function releaseMic() {
        clearTimeout(maxTimer);
        maxTimer = null;
        if (stream) {
            stream.getTracks().forEach((track) => track.stop());
            stream = null;
        }
        recorder = null;
        chunks = [];
    }

    async function startRecording() {
        if (busy || recorder) return;
        releaseRequested = false;

        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
            showToast('Recording is not supported in this browser.', 'error');
            return;
        }

        try {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (err) {
            const denied = err && err.name === 'NotAllowedError';
            showToast(denied
                ? 'Microphone access denied. Allow it in the browser settings.'
                : 'Could not access the microphone.', 'error');
            releaseMic();
            return;
        }

        const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
        const mime = candidates.find((type) => window.MediaRecorder.isTypeSupported(type)) || '';
        recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
        chunks = [];
        startedAt = Date.now();

        recorder.ondataavailable = (event) => {
            if (event.data && event.data.size > 0) chunks.push(event.data);
        };

        recorder.onstop = () => {
            const duration = Date.now() - startedAt;
            const type = (chunks[0] && chunks[0].type || mime || 'audio/webm').split(';')[0];
            const blob = new Blob(chunks, { type });
            releaseMic();

            if (duration < STT_MIN_RECORD_MS) {
                setState('idle');
                return;
            }
            if (!blob.size) {
                setState('idle');
                showToast('Nothing was recorded.', 'error');
                return;
            }
            transcribe(blob, duration);
        };

        recorder.start();
        setState('recording');
        maxTimer = setTimeout(() => stopRecording(), STT_MAX_RECORD_MS);

        // Кнопку отпустили, пока браузер запрашивал микрофон: не начинаем
        // «запись в пустоту», иначе она шла бы до таймаута.
        if (releaseRequested) stopRecording();
    }

    function stopRecording() {
        if (!recorder) {
            releaseRequested = true;
            return;
        }
        if (recorder.state === 'recording') {
            try {
                recorder.stop();
            } catch (err) {
                releaseMic();
                setState('idle');
            }
        }
    }

    function insertText(text) {
        const start = input.selectionStart ?? input.value.length;
        const end = input.selectionEnd ?? input.value.length;
        const before = input.value.slice(0, start);
        const after = input.value.slice(end);
        const prefix = before.length > 0 && !before.endsWith('\n') ? '\n' : '';
        const inserted = prefix + text;
        input.value = before + inserted + after;
        const caret = (before + inserted).length;
        input.setSelectionRange(caret, caret);
        // Событие input нужно, чтобы сработало автосохранение черновика.
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
    }

    async function transcribe(blob, duration) {
        busy = true;
        setState('transcribing');
        try {
            const bytes = new Uint8Array(await blob.arrayBuffer());
            let binary = '';
            const CHUNK = 0x8000;
            for (let i = 0; i < bytes.length; i += CHUNK) {
                binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
            }

            const response = await apiFetch('/webhook/transcribe', {
                method: 'POST',
                body: JSON.stringify({
                    audio_base64: btoa(binary),
                    mime_type: blob.type || 'audio/webm',
                }),
            });

            if (!response.ok) {
                const data = await response.json().catch(() => ({}));
                throw new Error(data.detail || 'Transcription failed.');
            }

            const { text } = await response.json();
            if (!text) {
                showToast('No speech recognised.', 'error');
                return;
            }

            insertText(text);
            showToast(`Inserted ${Math.round(duration / 1000)}s of speech.`, 'success');
        } catch (err) {
            showToast(err.message || 'Transcription failed.', 'error');
        } finally {
            busy = false;
            setState('idle');
        }
    }

    btn.addEventListener('pointerdown', (event) => {
        if (event.button !== 0) return;              // только левая кнопка
        event.preventDefault();                      // не выделяем текст кнопки
        if (btn.setPointerCapture) btn.setPointerCapture(event.pointerId);
        startRecording();
    });
    btn.addEventListener('pointerup', stopRecording);
    btn.addEventListener('pointercancel', stopRecording);
    btn.addEventListener('lostpointercapture', stopRecording);

    // Клавиатура: Space/Enter удерживают запись так же, как мышь.
    btn.addEventListener('keydown', (event) => {
        if ((event.code === 'Space' || event.code === 'Enter') && !event.repeat) {
            event.preventDefault();
            startRecording();
        }
    });
    btn.addEventListener('keyup', (event) => {
        if (event.code === 'Space' || event.code === 'Enter') {
            event.preventDefault();
            stopRecording();
        }
    });
}
