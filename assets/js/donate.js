// assets/js/donate.js
// Модальное окно поддержки проекта в тестовом режиме.
// Деньги не списываются: бэкенд записывает факт вклада (status="test") и
// отдаёт настоящий прогресс кампании, поэтому счётчик общий для всех.
import { apiFetch } from './api.js';
import { showToast } from './ui-utils.js';

const SELECTED_CLASSES = ['border-primary', 'ring-2', 'ring-primary/30'];

export function initDonation(elements) {
    const modal = elements.donationModal;
    const card = elements.donationCard;
    const openBtn = elements.donateBtn;
    const paymentZone = elements.paymentZone;
    const successZone = elements.successZone;

    if (!modal || !card || !openBtn || !paymentZone || !successZone) return;
    if (modal.dataset.wired === '1') return;
    modal.dataset.wired = '1';

    const overlay = document.getElementById('donation-overlay');
    const closeBtn = document.getElementById('close-donation-btn');
    const processBtn = document.getElementById('process-donation-btn');
    const finishBtn = document.getElementById('donation-finish-btn');
    const tiers = Array.from(modal.querySelectorAll('[data-tier]'));

    let selected = null;
    let busy = false;
    let hideTimer = null;

    // --- Прогресс кампании ---------------------------------------------------
    function applySummary(summary) {
        if (!summary) return;
        const raised = document.getElementById('donation-raised');
        const goal = document.getElementById('donation-goal');
        const fill = document.getElementById('donation-progress-fill');
        const backers = document.getElementById('donation-backers');

        if (raised) raised.textContent = `$${summary.raised_usd}`;
        if (goal) goal.textContent = `$${summary.goal_usd}`;
        if (fill) fill.style.width = `${summary.percent}%`;
        if (backers) {
            backers.textContent = summary.backers === 1
                ? '1 contribution'
                : `${summary.backers} contributions`;
        }
    }

    async function refreshSummary() {
        try {
            const response = await apiFetch('/monetize/donations/summary');
            if (response && response.ok) applySummary(await response.json());
        } catch (err) {
            // Прогресс — украшение: без него окно остаётся рабочим.
            console.warn('[Donate] summary failed:', err);
        }
    }

    // --- Выбор тарифа --------------------------------------------------------
    function selectTier(node) {
        tiers.forEach((tier) => {
            tier.classList.remove(...SELECTED_CLASSES);
            tier.setAttribute('aria-pressed', 'false');
        });
        node.classList.add(...SELECTED_CLASSES);
        node.setAttribute('aria-pressed', 'true');

        selected = { tier: node.dataset.tier, amount: Number(node.dataset.amount) };
        if (processBtn) processBtn.textContent = `CONTRIBUTE $${selected.amount}`;
    }

    // --- Окно ---------------------------------------------------------------
    function open() {
        clearTimeout(hideTimer);
        modal.classList.remove('hidden');
        document.body.classList.add('overflow-hidden');

        requestAnimationFrame(() => {
            card.classList.remove('scale-95', 'opacity-0');
            card.classList.add('scale-100', 'opacity-100');
        });

        paymentZone.classList.remove('hidden');
        successZone.classList.add('hidden');
        if (processBtn) {
            processBtn.disabled = false;
            processBtn.textContent = selected ? `CONTRIBUTE $${selected.amount}` : 'COMPLETE CONTRIBUTION';
        }

        refreshSummary();
        if (closeBtn) closeBtn.focus();
    }

    function close() {
        card.classList.add('scale-95', 'opacity-0');
        card.classList.remove('scale-100', 'opacity-100');

        hideTimer = setTimeout(() => {
            modal.classList.add('hidden');
            document.body.classList.remove('overflow-hidden');
            if (openBtn) openBtn.focus();
        }, 220);
    }

    // --- Вклад --------------------------------------------------------------
    async function contribute() {
        if (busy) return;
        if (!selected) {
            showToast('Choose a support tier first.', 'error');
            return;
        }

        busy = true;
        const previousLabel = processBtn ? processBtn.textContent : '';
        if (processBtn) {
            processBtn.disabled = true;
            processBtn.textContent = 'PROCESSING…';
        }

        try {
            const response = await apiFetch('/monetize/donations', {
                method: 'POST',
                body: JSON.stringify({ tier: selected.tier, amount_usd: selected.amount }),
            });

            if (!response.ok) {
                const error = await response.json().catch(() => ({}));
                throw new Error(error.detail || 'Donation failed.');
            }

            const data = await response.json();
            applySummary(data.summary);

            paymentZone.classList.add('hidden');
            successZone.classList.remove('hidden');
            launchConfetti();
            showToast(`Thank you! $${data.donation.amount_usd} recorded.`, 'success');
        } catch (err) {
            showToast(err.message || 'Donation failed.', 'error');
            if (processBtn) processBtn.textContent = previousLabel;
        } finally {
            busy = false;
            if (processBtn) processBtn.disabled = false;
        }
    }

    // --- Конфетти ------------------------------------------------------------
    function launchConfetti() {
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

        const colors = ['#B5EAD7', '#FFB7B2', '#E2F0CB', '#FBBF24', '#818CF8'];
        const particles = 40;

        for (let i = 0; i < particles; i++) {
            const node = document.createElement('span');
            const size = 6 + Math.random() * 6;
            node.style.cssText = `
                position: fixed; z-index: 200; pointer-events: none;
                left: ${Math.random() * window.innerWidth}px;
                top: ${-20 - Math.random() * 120}px;
                width: ${size}px; height: ${size}px;
                border-radius: ${Math.random() > 0.5 ? '50%' : '2px'};
                background: ${colors[Math.floor(Math.random() * colors.length)]};
                transition: transform 1.4s cubic-bezier(.25,.46,.45,.94), opacity 1.4s ease-out;
            `;
            document.body.appendChild(node);

            requestAnimationFrame(() => {
                node.style.transform =
                    `translate(${(Math.random() * 200 - 100).toFixed(0)}px, ${window.innerHeight + 60}px) rotate(${(Math.random() * 720 - 360).toFixed(0)}deg)`;
                node.style.opacity = '0';
            });

            setTimeout(() => node.remove(), 1600);
        }
    }

    // --- Слушатели -----------------------------------------------------------
    openBtn.addEventListener('click', open);
    if (closeBtn) closeBtn.addEventListener('click', close);
    if (overlay) overlay.addEventListener('click', close);
    if (finishBtn) finishBtn.addEventListener('click', close);
    if (processBtn) processBtn.addEventListener('click', contribute);

    tiers.forEach((tier) => {
        tier.addEventListener('click', () => selectTier(tier));
        tier.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                selectTier(tier);
            }
        });
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !modal.classList.contains('hidden')) close();
    });

    // Тариф по умолчанию — «Artist», как самый популярный.
    const defaultTier = tiers.find((tier) => tier.dataset.tier === 'Artist') || tiers[0];
    if (defaultTier) selectTier(defaultTier);
}
