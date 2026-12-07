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

        // Branded calendar instead of the blue native picker, for the event date filter
        // (type=date) and the event form's start time (type=datetime-local, which adds a
        // time list). The original input becomes type=hidden and keeps its name and ISO value.
        function upgradeDate(input) {
            const withTime = input.type === 'datetime-local';
            // A hidden input skips the browser's required check, so date-only fields that
            // need one stay native; the time picker checks for itself on submit.
            if (input.disabled || (input.required && !withTime)) return;
            const required = input.required;
            const wrap = make('span', withTime ? 'altair-date-wrap has-time' : 'altair-date-wrap');
            const trigger = make('button', 'altair-date-trigger');
            trigger.type = 'button';
            if (input.id) {
                // Clicking the field's <label> opens the picker
                trigger.id = input.id;
                input.removeAttribute('id');
            }
            trigger.setAttribute('aria-haspopup', 'dialog');
            trigger.setAttribute('aria-expanded', 'false');
            if (input.getAttribute('aria-label')) trigger.setAttribute('aria-label', input.getAttribute('aria-label'));
            const label = make('span', 'altair-date-value');
            const mark = make('span', 'altair-date-icon', '▦');
            mark.setAttribute('aria-hidden', 'true');
            trigger.append(label, mark);
            const panel = make('div', withTime ? 'altair-date-panel has-time' : 'altair-date-panel');
            panel.id = `altair-date-dialog-${++sequence}`;
            panel.setAttribute('role', 'dialog');
            panel.setAttribute('aria-label', withTime ? 'Choose event date and time' : 'Choose event date');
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
            const calendar = make('div', 'altair-date-calendar');
            calendar.append(head, grid);
            const body = make('div', 'altair-date-body');
            body.append(calendar);
            const times = make('div', 'altair-time-list');
            if (withTime) {
                const column = make('div', 'altair-time-column');
                const timeTitle = make('strong', 'altair-time-title', 'Time');
                timeTitle.id = `${panel.id}-time`;
                times.setAttribute('role', 'group');
                times.setAttribute('aria-labelledby', timeTitle.id);
                column.append(timeTitle, times);
                body.append(column);
            }
            const footer = make('div', 'altair-date-footer');
            const clear = make('button', 'altair-date-clear', 'Clear');
            const today = make('button', 'altair-date-today', 'Today');
            const done = make('button', 'altair-date-today', 'Done');
            clear.type = today.type = done.type = 'button';
            if (withTime) footer.append(required ? make('span') : clear, done);
            else footer.append(clear, today);
            panel.append(body, footer);
            input.after(wrap);
            wrap.append(input, trigger, panel);
            input.type = 'hidden';
            let currentMonth;
            let currentYear;
            // The day and time picked so far; the input only gets a value once both are set.
            let pickedDay = '';
            let pickedTime = '';
            let committing = false;

            function parseDate(value) {
                const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || '');
                if (!match) return null;
                const [year, month, day] = match.slice(1).map(Number);
                const parsed = new Date(year, month - 1, day);
                return parsed.getFullYear() === year && parsed.getMonth() === month - 1 && parsed.getDate() === day ? parsed : null;
            }
            function parseTime(value) {
                const match = /T(\d{2}):(\d{2})/.exec(value || '');
                return match && Number(match[1]) < 24 && Number(match[2]) < 60 ? `${match[1]}:${match[2]}` : '';
            }
            function formatISO(date) {
                return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
            }
            function formatTime(time) {
                const [hours, minutes] = time.split(':').map(Number);
                return `${hours % 12 || 12}:${String(minutes).padStart(2, '0')} ${hours < 12 ? 'AM' : 'PM'}`;
            }
            // Earliest allowed day and time, from the input's min attribute (the event form sets it to now)
            const minDay = parseDate(input.min) ? formatISO(parseDate(input.min)) : '';
            const minTime = parseTime(input.min);
            function readInput() {
                const date = parseDate(input.value);
                pickedDay = date ? formatISO(date) : '';
                pickedTime = withTime ? parseTime(input.value) : '';
            }
            function display() {
                const date = parseDate(pickedDay);
                let text;
                if (!withTime) {
                    text = date
                        ? `${String(date.getMonth() + 1).padStart(2, '0')}/${String(date.getDate()).padStart(2, '0')}/${date.getFullYear()}`
                        : 'MM/DD/YYYY';
                } else if (date) {
                    text = `${date.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })} · ${pickedTime ? formatTime(pickedTime) : 'pick a time'}`;
                } else {
                    text = 'Choose a date and time';
                }
                label.textContent = text;
                trigger.classList.toggle('is-empty', !input.value);
            }
            function close() {
                panel.hidden = true;
                trigger.setAttribute('aria-expanded', 'false');
            }
            function commit() {
                const value = !pickedDay ? '' : !withTime ? pickedDay : pickedTime ? `${pickedDay}T${pickedTime}` : '';
                if (value !== input.value) {
                    input.value = value;
                    committing = true;
                    input.dispatchEvent(new Event('input', { bubbles: true }));
                    input.dispatchEvent(new Event('change', { bubbles: true }));
                    committing = false;
                }
                if (value) trigger.classList.remove('is-invalid');
                display();
            }
            function finish() {
                close();
                trigger.focus();
            }
            function isPastTime(time) {
                return Boolean(minTime) && pickedDay === minDay && time < minTime;
            }
            function pickDay(date) {
                pickedDay = date ? formatISO(date) : '';
                if (!withTime) {
                    commit();
                    finish();
                    return;
                }
                // Moving to today can make the chosen time past, so drop it
                if (pickedTime && isPastTime(pickedTime)) pickedTime = '';
                commit();
                renderMonth();
                renderTimes();
                (times.querySelector('.is-selected') || times.querySelector('.altair-time-option:not(:disabled)'))?.focus();
            }
            function pickTime(time) {
                pickedTime = time;
                commit();
                if (pickedDay) finish();
                else renderTimes();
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
                    cell.setAttribute('aria-pressed', String(iso === pickedDay));
                    if (iso === pickedDay) cell.classList.add('is-selected');
                    if (iso === todayISO) cell.classList.add('is-today');
                    if (minDay && iso < minDay) cell.disabled = true;
                    cell.addEventListener('click', () => pickDay(dateValue));
                    grid.appendChild(cell);
                }
            }
            function renderTimes() {
                if (!withTime) return;
                // Every 15 minutes, plus a saved time that falls between them
                const slots = [];
                for (let minutes = 0; minutes < 24 * 60; minutes += 15) {
                    slots.push(`${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`);
                }
                if (pickedTime && !slots.includes(pickedTime)) slots.push(pickedTime);
                slots.sort();
                times.replaceChildren(...slots.map((time) => {
                    const option = make('button', 'altair-time-option', formatTime(time));
                    option.type = 'button';
                    option.setAttribute('aria-pressed', String(time === pickedTime));
                    if (time === pickedTime) option.classList.add('is-selected');
                    if (isPastTime(time)) option.disabled = true;
                    option.dataset.time = time;
                    option.addEventListener('click', () => pickTime(time));
                    return option;
                }));
            }
            function open() {
                closeOthers(close);
                const selected = parseDate(pickedDay) || new Date();
                currentMonth = selected.getMonth();
                currentYear = selected.getFullYear();
                renderMonth();
                renderTimes();
                panel.hidden = false;
                trigger.setAttribute('aria-expanded', 'true');
                // Slide left when the field sits too far right for the panel to fit on screen
                panel.style.left = '';
                const overflow = panel.getBoundingClientRect().right - (document.documentElement.clientWidth - 16);
                if (overflow > 0) {
                    panel.style.left = `${-Math.min(overflow, Math.max(0, panel.getBoundingClientRect().left - 16))}px`;
                }
                if (withTime) {
                    // Start the time list at the chosen time, or midday
                    const anchor = times.querySelector('.is-selected') || times.querySelector('[data-time="12:00"]');
                    times.scrollTop = anchor.offsetTop - times.offsetTop - times.clientHeight / 2 + anchor.offsetHeight / 2;
                }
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
            clear.addEventListener('click', () => {
                pickedDay = pickedTime = '';
                commit();
                finish();
            });
            today.addEventListener('click', () => pickDay(new Date()));
            done.addEventListener('click', finish);
            panel.addEventListener('keydown', (event) => {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    finish();
                }
            });
            // Restored drafts set the hidden input directly
            input.addEventListener('change', () => {
                if (committing) return;
                readInput();
                display();
            });
            if (required) {
                input.form?.addEventListener('submit', (event) => {
                    if (input.value) return;
                    event.preventDefault();
                    trigger.classList.add('is-invalid');
                    open();
                });
            }
            registerCloser(close);
            readInput();
            display();
        }

        document.querySelectorAll('input.altair-date-input[type="date"], input[type="datetime-local"]').forEach(upgradeDate);
    });
})();
