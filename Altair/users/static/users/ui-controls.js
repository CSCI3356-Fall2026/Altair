/* Altair branded controls. Native inputs still supply form values to Django.
 * Custom select menus run only on desktop pointer devices; touch devices use
 * their accessible system pickers. No external JavaScript libraries needed.
 */
(() => {
    'use strict';
    const ready = (fn) => {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', fn, { once: true });
        } else {
            fn();
        }
    };

    ready(() => {
        const closeCallbacks = new Set();
        let sequence = 0;

        function registerCloser(closer) {
            closeCallbacks.add(closer);
        }

        function closeOthers(keep = null) {
            closeCallbacks.forEach((closer) => {
                if (closer !== keep) closer();
            });
        }

        document.addEventListener('pointerdown', (event) => {
            if (!event.target.closest('.altair-select-wrap, .altair-date-wrap')) {
                closeOthers();
            }
        });
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') closeOthers();
        });

        function make(tagName, className, textValue) {
            const element = document.createElement(tagName);
            if (className) element.className = className;
            if (textValue !== undefined) element.textContent = textValue;
            return element;
        }

        function upgradeSelect(select) {
            if (select.multiple || select.size > 1 || select.disabled ||
                select.dataset.nativeSelect !== undefined || !select.options.length) return;

            const wrap = make('span', 'altair-select-wrap');
            const button = make('button', 'altair-select-trigger');
            button.type = 'button';
            const label = make('span', 'altair-select-value');
            const chevron = make('span', 'altair-select-chevron', '▾');
            chevron.setAttribute('aria-hidden', 'true');
            button.append(label, chevron);
            const list = make('div', 'altair-select-menu');
            list.id = `altair-select-options-${++sequence}`;
            list.setAttribute('role', 'listbox');
            list.setAttribute('aria-label', select.getAttribute('aria-label') ||
                (select.id && document.querySelector(`label[for="${CSS.escape(select.id)}"]`)?.textContent.trim()) ||
                select.name || 'Choose an option');
            list.hidden = true;
            button.setAttribute('aria-haspopup', 'listbox');
            button.setAttribute('aria-controls', list.id);
            button.setAttribute('aria-expanded', 'false');
            button.setAttribute('aria-label', list.getAttribute('aria-label'));

            select.after(wrap);
            wrap.append(select, button, list);
            select.classList.add('altair-native-select');
            select.setAttribute('tabindex', '-1');
            select.setAttribute('aria-hidden', 'true');

            const entries = [];
            Array.from(select.children).forEach((child) => {
                if (child.tagName === 'OPTGROUP') {
                    list.appendChild(make('div', 'altair-select-group', child.label));
                }
                const options = child.tagName === 'OPTGROUP'
                    ? Array.from(child.children) : child.tagName === 'OPTION' ? [child] : [];
                options.forEach((option) => {
                    const entry = make('div', 'altair-select-option', option.textContent.trim());
                    entry.setAttribute('role', 'option');
                    entry.id = `${list.id}-option-${entries.length}`;
                    entry.dataset.index = String(option.index);
                    const disabled = option.disabled || Boolean(option.closest('optgroup')?.disabled);
                    if (disabled) {
                        entry.setAttribute('aria-disabled', 'true');
                    } else {
                        entry.addEventListener('click', () => choose(option.index));
                    }
                    list.appendChild(entry);
                    entries.push({ option, entry, disabled });
                });
            });

            let activeIndex = -1;
            const enabledIndices = entries.map((item, index) => item.disabled ? -1 : index).filter(i => i >= 0);
            function sync() {
                const selected = select.options[select.selectedIndex];
                label.textContent = selected?.textContent.trim() || 'Choose an option';
                entries.forEach(({ option, entry }) => {
                    const isSelected = option.selected;
                    entry.setAttribute('aria-selected', String(isSelected));
                    entry.classList.toggle('is-selected', isSelected);
                });
            }
            function close() {
                list.hidden = true;
                button.setAttribute('aria-expanded', 'false');
                button.removeAttribute('aria-activedescendant');
                activeIndex = -1;
                entries.forEach(({ entry }) => entry.classList.remove('is-active'));
            }
            function activate(index) {
                if (!entries[index] || entries[index].disabled) return;
                activeIndex = index;
                entries.forEach(({ entry }, i) => entry.classList.toggle('is-active', i === index));
                button.setAttribute('aria-activedescendant', entries[index].entry.id);
                entries[index].entry.scrollIntoView({ block: 'nearest' });
            }
            function open() {
                closeOthers(close);
                list.hidden = false;
                button.setAttribute('aria-expanded', 'true');
                const selected = entries.findIndex(item => item.option.selected && !item.disabled);
                activate(selected >= 0 ? selected : enabledIndices[0]);
            }
            function choose(index) {
                if (!entries[index] || entries[index].disabled) return;
                const old = select.value;
                select.selectedIndex = index;
                sync();
                close();
                button.focus();
                if (old !== select.value) {
                    select.dispatchEvent(new Event('input', { bubbles: true }));
                    select.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }
            button.addEventListener('click', () => list.hidden ? open() : close());
            button.addEventListener('keydown', (event) => {
                if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
                    event.preventDefault();
                    if (list.hidden) open();
                    if (!enabledIndices.length) return;
                    let position = enabledIndices.indexOf(activeIndex);
                    if (event.key === 'Home') position = 0;
                    else if (event.key === 'End') position = enabledIndices.length - 1;
                    else if (event.key === 'ArrowDown') position = Math.min(position + 1, enabledIndices.length - 1);
                    else position = Math.max(position - 1, 0);
                    activate(enabledIndices[position]);
                } else if ((event.key === 'Enter' || event.key === ' ') && !list.hidden) {
                    event.preventDefault();
                    choose(activeIndex);
                } else if (event.key === 'Escape' && !list.hidden) {
                    event.preventDefault();
                    close();
                } else if (event.key === 'Tab') {
                    close();
                }
            });
            // Django form validation may focus the native select when required.
            select.addEventListener('focus', () => button.focus());
            select.addEventListener('change', sync);
            select.addEventListener('invalid', () => button.focus());
            wrap.addEventListener('pointerdown', (event) => {
                if (event.target.closest('.altair-select-trigger')) closeOthers(close);
            });
            registerCloser(close);
            sync();
        }

        // Native <select><option> highlighting is controlled by Windows/browser.
        // This desktop listbox provides consistent maroon option hover/selection.
        if (window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 769px)').matches) {
            document.querySelectorAll('select').forEach(upgradeSelect);
        }

        // Date-only event filter: custom calendar instead of the blue native picker.
        // The original input becomes type=hidden and retains its ISO value/name.
        function upgradeDate(input) {
            if (input.disabled || input.required) return;
            const wrap = make('span', 'altair-date-wrap');
            const trigger = make('button', 'altair-date-trigger');
            trigger.type = 'button';
            trigger.setAttribute('aria-haspopup', 'dialog');
            trigger.setAttribute('aria-expanded', 'false');
            trigger.setAttribute('aria-label', input.getAttribute('aria-label') || 'Choose date');
            const label = make('span', 'altair-date-value');
            const mark = make('span', 'altair-date-icon', '▦');
            mark.setAttribute('aria-hidden', 'true');
            trigger.append(label, mark);
            const panel = make('div', 'altair-date-panel');
            panel.id = `altair-date-dialog-${++sequence}`;
            panel.setAttribute('role', 'dialog');
            panel.setAttribute('aria-label', 'Choose event date');
            panel.hidden = true;
            trigger.setAttribute('aria-controls', panel.id);
            const head = make('div', 'altair-date-head');
            const previous = make('button', 'altair-date-nav', '◀');
            previous.type = 'button';
            previous.setAttribute('aria-label', 'Previous month');
            const monthTitle = make('strong', 'altair-date-month');
            const next = make('button', 'altair-date-nav', '▶');
            next.type = 'button';
            next.setAttribute('aria-label', 'Next month');
            head.append(previous, monthTitle, next);
            const grid = make('div', 'altair-date-grid');
            const footer = make('div', 'altair-date-footer');
            const clear = make('button', 'altair-date-clear', 'Clear');
            const today = make('button', 'altair-date-today', 'Today');
            clear.type = today.type = 'button';
            footer.append(clear, today);
            panel.append(head, grid, footer);
            input.after(wrap);
            wrap.append(input, trigger, panel);
            input.type = 'hidden';
            let currentMonth;
            let currentYear;

            function parseDate(value) {
                const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
                if (!match) return null;
                const [year, month, day] = match.slice(1).map(Number);
                const parsed = new Date(year, month - 1, day);
                return parsed.getFullYear() === year && parsed.getMonth() === month - 1 && parsed.getDate() === day ? parsed : null;
            }
            function formatISO(date) {
                return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
            }
            function display() {
                const date = parseDate(input.value);
                label.textContent = date
                    ? `${String(date.getMonth() + 1).padStart(2, '0')}/${String(date.getDate()).padStart(2, '0')}/${date.getFullYear()}`
                    : 'MM/DD/YYYY';
                trigger.classList.toggle('is-empty', !date);
            }
            function close() {
                panel.hidden = true;
                trigger.setAttribute('aria-expanded', 'false');
            }
            function setDate(date) {
                input.value = date ? formatISO(date) : '';
                input.dispatchEvent(new Event('input', { bubbles: true }));
                input.dispatchEvent(new Event('change', { bubbles: true }));
                display();
                close();
                trigger.focus();
            }
            function renderMonth() {
                const date = new Date(currentYear, currentMonth, 1);
                monthTitle.textContent = date.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
                grid.replaceChildren();
                ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].forEach(d => grid.appendChild(make('span', 'altair-date-weekday', d)));
                const lead = date.getDay();
                for (let i = 0; i < lead; i++) grid.appendChild(make('span', 'altair-date-spacer'));
                const count = new Date(currentYear, currentMonth + 1, 0).getDate();
                const todayISO = formatISO(new Date());
                for (let day = 1; day <= count; day++) {
                    const dateValue = new Date(currentYear, currentMonth, day);
                    const iso = formatISO(dateValue);
                    const cell = make('button', 'altair-date-day', String(day));
                    cell.type = 'button';
                    cell.setAttribute('aria-label', dateValue.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' }));
                    cell.setAttribute('aria-pressed', String(iso === input.value));
                    if (iso === input.value) cell.classList.add('is-selected');
                    if (iso === todayISO) cell.classList.add('is-today');
                    cell.addEventListener('click', () => setDate(dateValue));
                    grid.appendChild(cell);
                }
            }
            function open() {
                closeOthers(close);
                const selected = parseDate(input.value) || new Date();
                currentMonth = selected.getMonth();
                currentYear = selected.getFullYear();
                renderMonth();
                panel.hidden = false;
                trigger.setAttribute('aria-expanded', 'true');
                previous.focus();
            }
            trigger.addEventListener('click', () => panel.hidden ? open() : close());
            trigger.addEventListener('keydown', (event) => {
                if (event.key === 'ArrowDown' && panel.hidden) {
                    event.preventDefault();
                    open();
                }
            });
            previous.addEventListener('click', () => {
                const d = new Date(currentYear, currentMonth - 1, 1);
                currentMonth = d.getMonth(); currentYear = d.getFullYear();
                renderMonth();
            });
            next.addEventListener('click', () => {
                const d = new Date(currentYear, currentMonth + 1, 1);
                currentMonth = d.getMonth(); currentYear = d.getFullYear();
                renderMonth();
            });
            clear.addEventListener('click', () => setDate(null));
            today.addEventListener('click', () => setDate(new Date()));
            panel.addEventListener('keydown', (event) => {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    close();
                    trigger.focus();
                }
            });
            registerCloser(close);
            display();
        }

        document.querySelectorAll('input.altair-date-input[type="date"]').forEach(upgradeDate);
    });
})();
