(() => {
    const room = document.querySelector('.club-chat');
    const stream = room.querySelector('.club-chat-stream');
    const form = room.querySelector('.club-chat-form');
    function selectMessage(message) {
        const selected = message?.classList.contains('selected');
        room.querySelectorAll('.club-chat-message.selected').forEach(item => item.classList.remove('selected'));
        if (message && !selected) message.classList.add('selected');
    }
    document.addEventListener('click', event => {
        if (event.target.closest('.chat-pin-form, .chat-reactions')) return;
        selectMessage(event.target.closest('.club-chat-message'));
    });
    room.addEventListener('keydown', event => {
        if (event.key === 'Escape') selectMessage(null);
        if (['Enter', ' '].includes(event.key) && event.target.matches('.club-chat-message')) {
            event.preventDefault();
            selectMessage(event.target);
        }
    });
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
        list.replaceChildren();
        section.hidden = !pinnedIds.size;
        for (const message of data.pinned_messages) {
            const item = messageBubble(message);
            if (data.can_pin) {
                item.tabIndex = 0;
                item.appendChild(pinForm(message, true));
            }
            list.appendChild(item);
        }
        stream.querySelectorAll('[data-id]').forEach(bubble => {
            const id = Number(bubble.dataset.id);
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
        bubble.className = 'club-chat-message' + (message.sent ? ' own' : '');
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
