(() => {
    const room = document.querySelector('.club-chat');
    const stream = room.querySelector('.club-chat-stream');
    const form = room.querySelector('.club-chat-form');
    let savingPin = false;
    room.addEventListener('submit', async event => {
        const pinForm = event.target.closest('.chat-pin-form');
        if (!pinForm) return;
        event.preventDefault();
        if (savingPin) return;
        savingPin = true;
        const submitter = event.submitter || pinForm.querySelector('button');
        const notice = room.querySelector('.chat-status');
        const body = new FormData(pinForm);
        body.set('action', submitter.value);
        submitter.disabled = true;
        try {
            const response = await fetch(pinForm.getAttribute('action'), {
                method: 'POST', body, headers: {Accept: 'application/json'},
            });
            if (response.redirected) throw new Error('Your session has expired. Please sign in again.');
            if (!response.ok) {
                const details = await response.json().catch(() => ({}));
                throw new Error(details.error || `Could not update the pin (HTTP ${response.status}). Please try again.`);
            }
            const result = await response.json();
            const pageResponse = await fetch(room.dataset.chatUrl);
            if (!pageResponse.ok || pageResponse.redirected) throw new Error('Pin saved, but the pinned messages could not refresh. Please reload.');
            const page = new DOMParser().parseFromString(await pageResponse.text(), 'text/html');
            const updated = page.querySelector('.club-chat-pins');
            if (!updated) throw new Error('Pin saved, but the pinned messages could not refresh. Please reload.');
            // Capture positions immediately before the DOM change, including nested page scrollers.
            const positions = [];
            for (let parent = room.parentElement; parent; parent = parent.parentElement) {
                positions.push([parent, parent.scrollLeft, parent.scrollTop]);
            }
            const pageX = window.scrollX, pageY = window.scrollY;
            const chatTop = stream.scrollTop;
            const pins = room.querySelector('.club-chat-pins');
            const pinLeft = pins.querySelector('.club-chat-pins-list').scrollLeft;
            pins.replaceWith(updated);
            updated.querySelector('.club-chat-pins-list').scrollLeft = pinLeft;
            stream.querySelectorAll(`[data-id="${result.id}"]`).forEach(message => {
                message.classList.toggle('is-pinned', result.is_pinned);
                const button = message.querySelector('.chat-pin-form button');
                if (button) {
                    button.value = result.is_pinned ? 'unpin' : 'pin';
                    button.title = result.is_pinned ? 'Unpin message' : 'Pin message';
                    button.setAttribute('aria-label', button.title);
                }
            });
            notice.textContent = '';
            stream.scrollTop = chatTop;
            for (const [element, left, top] of positions) element.scrollTo({left, top, behavior: 'instant'});
            window.scrollTo({left: pageX, top: pageY, behavior: 'instant'});
        } catch (error) { notice.textContent = error.message; }
        finally { savingPin = false; submitter.disabled = false; }
    });
    function revealMessage(message) {
        selectMessage(null);
        message.classList.add('selected');
        const messageRect = message.getBoundingClientRect();
        const streamRect = stream.getBoundingClientRect();
        stream.scrollTo({
            top: stream.scrollTop + messageRect.top - streamRect.top - stream.clientTop
                - (stream.clientHeight - messageRect.height) / 2,
            behavior: 'smooth',
        });
        message.focus({preventScroll: true});
    }
    let loadingHistory = false;
    async function goToOriginal(preview) {
        const id = preview.dataset.id;
        let original = stream.querySelector(`[data-id="${id}"]`);
        if (original) { revealMessage(original); return; }
        if (loadingHistory) return;
        loadingHistory = true;
        const notice = room.querySelector('.chat-status');
        notice.textContent = 'Loading earlier messages…';
        try {
            // Fetch earlier pages into this fixed-height stream; never navigate the club page.
            while (!original) {
                const first = stream.querySelector('[data-id]');
                const url = first && Number(first.dataset.id) > Number(id)
                    ? `${room.dataset.chatUrl}&before=${first.dataset.id}`
                    : `${room.dataset.chatUrl}&message=${encodeURIComponent(id)}`;
                const response = await fetch(url);
                if (!response.ok || response.redirected) throw new Error('Unable to load this message. Check your club membership.');
                const page = new DOMParser().parseFromString(await response.text(), 'text/html');
                const messages = Array.from(page.querySelectorAll('.club-chat-stream .club-chat-message'));
                const fresh = messages.filter(item => !stream.querySelector(`[data-id="${item.dataset.id}"]`));
                if (!fresh.length) throw new Error('This message is no longer available.');
                for (const message of fresh) {
                    const next = Array.from(stream.querySelectorAll('[data-id]')).find(item => Number(item.dataset.id) > Number(message.dataset.id));
                    stream.insertBefore(message, next || null);
                }
                original = stream.querySelector(`[data-id="${id}"]`);
            }
            notice.textContent = '';
            revealMessage(original);
        } catch (error) { notice.textContent = error.message; }
        finally { loadingHistory = false; }
    }
    function selectMessage(message) {
        const selected = message?.classList.contains('selected');
        room.querySelectorAll('.club-chat-message.selected').forEach(item => item.classList.remove('selected'));
        if (message && !selected) message.classList.add('selected');
    }
    document.addEventListener('click', event => {
        if (event.target.closest('.chat-pin-form')) return;
        const preview = event.target.closest('.club-chat-pins-list .club-chat-message');
        if (preview) { goToOriginal(preview); return; }
        if (event.target.closest('.chat-reactions')) return;
        selectMessage(event.target.closest('.club-chat-message'));
    });
    room.addEventListener('keydown', event => {
        if (event.key === 'Escape') selectMessage(null);
        if (['Enter', ' '].includes(event.key) && event.target.matches('.club-chat-message')) {
            event.preventDefault();
            if (event.target.closest('.club-chat-pins-list')) goToOriginal(event.target);
            else selectMessage(event.target);
        }
    });
    const target = stream.querySelector(`[data-id="${room.dataset.targetMessage}"]`);
    if (target) requestAnimationFrame(() => revealMessage(target));
    if (!form) return; // History still supports selecting messages and pin forms.
    const input = form.querySelector('[name=content]');
    const button = form.querySelector('button');
    const status = room.querySelector('.chat-status');
    const initial = JSON.parse(document.getElementById('club-chat-initial').textContent);
    let previousMessage = initial.length ? initial[initial.length - 1] : null;
    let lastId = initial.length ? initial[initial.length - 1].id : 0;
    let acknowledged = 0;
    let locked = false;
    let polling = false;
    let sending = false;

    async function checked(response) {
        if ([401, 403, 404].includes(response.status) || response.redirected) {
            locked = true;
            input.disabled = button.disabled = true;
            status.textContent = 'Chat is unavailable. Check your sign-in and club membership.';
            throw new Error(status.textContent);
        }
        if (!response.ok) {
            let data;
            try { data = await response.json(); } catch (_) { /* Server may return HTML. */ }
            throw new Error(data?.error || 'Unable to connect. Please try again.');
        }
        return response.json();
    }

    async function acknowledge() {
        if (document.hidden || locked || lastId <= acknowledged) return;
        // A page scrolled up to earlier messages has not read the latest messages.
        if (stream.scrollHeight - stream.scrollTop - stream.clientHeight > 40) return;
        const through = lastId;
        const body = new FormData();
        body.set('through', through);
        body.set('csrfmiddlewaretoken', form.querySelector('[name=csrfmiddlewaretoken]').value);
        await checked(await fetch(room.dataset.readUrl, {method: 'POST', body}));
        acknowledged = Math.max(acknowledged, through);
    }

    function pinForm(message, pinned) {
        const pin = document.createElement('form');
        pin.className = 'chat-pin-form';
        pin.method = 'post';
        pin.action = message.pin_url;
        pin.appendChild(form.querySelector('[name=csrfmiddlewaretoken]').cloneNode());
        const action = document.createElement('button');
        action.type = 'submit';
        action.name = 'action';
        action.value = pinned ? 'unpin' : 'pin';
        action.setAttribute('aria-label', pinned ? 'Unpin message' : 'Pin message');
        action.title = action.getAttribute('aria-label');
        action.appendChild(document.getElementById('chat-pin-icon').content.cloneNode(true));
        pin.appendChild(action);
        return pin;
    }

    let pinState = '';
    function updatePins(data) {
        const state = JSON.stringify([data.can_pin, data.pinned_messages, lastId]);
        if (state === pinState) return;
        pinState = state;
        const section = room.querySelector('.club-chat-pins');
        const list = section.querySelector('.club-chat-pins-list');
        const pinnedIds = new Set(data.pinned_messages.map(m => m.id));
        const scrollLeft = list.scrollLeft;
        list.replaceChildren();
        section.hidden = !pinnedIds.size;
        for (const message of data.pinned_messages) {
            const item = messageBubble(message);
            item.setAttribute('aria-label', `Message from ${message.sender}. Go to original message.`);
            item.querySelectorAll('.chat-reaction').forEach(button => { button.tabIndex = -1; });
            if (data.can_pin) {
                item.tabIndex = 0;
                item.appendChild(pinForm(message, true));
            }
            list.appendChild(item);
        }
        list.scrollLeft = scrollLeft;
        stream.querySelectorAll('[data-id]').forEach(bubble => {
            const id = Number(bubble.dataset.id);
            bubble.classList.toggle('is-pinned', pinnedIds.has(id));
            const pinUrl = pinUrls.get(id) || bubble.querySelector('.chat-pin-form')?.getAttribute('action');
            if (pinUrl) pinUrls.set(id, pinUrl);
            bubble.querySelector('.chat-pin-form')?.remove();
            if (data.can_pin) {
                bubble.tabIndex = 0;
                bubble.appendChild(pinForm({pin_url: pinUrls.get(id)}, pinnedIds.has(id)));
            } else {
                bubble.tabIndex = 0;
            }
        });
    }

    const pinUrls = new Map(initial.map(m => [m.id, m.pin_url]));
    function messageBubble(message) {
        const bubble = document.createElement('article');
        bubble.dataset.id = message.id;
        bubble.className = 'club-chat-message' + (message.sent ? ' own' : '') + (message.is_pinned ? ' is-pinned' : '');
        const indicator = document.createElement('span');
        indicator.className = 'chat-pin-indicator';
        indicator.title = 'Pinned message';
        indicator.setAttribute('aria-label', 'Pinned message');
        indicator.appendChild(document.getElementById('chat-pin-icon').content.cloneNode(true));
        bubble.appendChild(indicator);
        bubble.tabIndex = 0;
        bubble.setAttribute('aria-label', `Message from ${message.sender}. Select to react.`);
        const avatar = document.createElement('span');
        avatar.className = 'chat-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        if (message.avatar_url) {
            const img = document.createElement('img');
            img.src = message.avatar_url;
            img.alt = '';
            avatar.appendChild(img);
        } else avatar.textContent = message.initials;
        const body = document.createElement('div');
        body.className = 'chat-bubble-body';
        const meta = document.createElement('div');
        meta.className = 'chat-message-meta';
        const sender = document.createElement('strong');
        sender.textContent = message.sender;
        const time = document.createElement('time');
        time.dateTime = message.datetime;
        time.textContent = message.time;
        meta.append(sender, time);
        const content = document.createElement('p');
        content.textContent = message.content;
        body.append(meta, content);
        const reactions = document.createElement('div');
        reactions.className = 'chat-reactions';
        reactions.dataset.url = message.reaction_url;
        window.clubChatReactions.render(reactions, message.reactions);
        body.appendChild(reactions);
        bubble.append(avatar, body);
        return bubble;
    }

    function append(message) {
        if (message.id <= lastId) return;
        stream.querySelector('.chat-empty')?.remove();
        pinUrls.set(message.id, message.pin_url);
        const bubble = messageBubble(message);
        const elapsed = previousMessage ? Date.parse(message.datetime) - Date.parse(previousMessage.datetime) : -1;
        if (message.sender_id != null && previousMessage?.sender_id === message.sender_id && elapsed >= 0 && elapsed <= 120000) {
            bubble.classList.add('continuation');
        }
        stream.appendChild(bubble);
        previousMessage = message;
        lastId = message.id;
    }

    async function poll() {
        if (polling || locked || document.hidden) return;
        polling = true;
        try {
            let more;
            do {
                const atBottom = stream.scrollHeight - stream.scrollTop - stream.clientHeight < 40;
                const data = await checked(await fetch(`${room.dataset.pollUrl}?after=${lastId}`));
                data.messages.forEach(append);
                updatePins(data);
                if (atBottom) stream.scrollTop = stream.scrollHeight;
                more = data.has_more;
            } while (more && !document.hidden && !locked);
            await acknowledge();
            if (!sending) status.textContent = '';
        } catch (error) { status.textContent = error.message; }
        finally { polling = false; }
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (sending || locked || !input.value.trim()) return;
        sending = true;
        button.disabled = true;
        const draft = input.value;
        try {
            await checked(await fetch(form.action || window.location.href, {
                method: 'POST', body: new FormData(form), headers: {Accept: 'application/json'},
            }));
            if (input.value === draft) input.value = '';
            status.textContent = '';
            await poll();
        } catch (error) { status.textContent = error.message + ' Your draft has been kept.'; }
        finally { sending = false; button.disabled = locked; }
    });
    stream.scrollTop = stream.scrollHeight;
    stream.addEventListener('scroll', () => acknowledge().catch(error => { status.textContent = error.message; }));
    document.addEventListener('visibilitychange', poll);
    setInterval(poll, 3000);
    poll();
})();
