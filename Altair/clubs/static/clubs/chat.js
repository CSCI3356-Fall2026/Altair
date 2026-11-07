(() => {
    const room = document.querySelector('.club-chat');
    const stream = room.querySelector('.club-chat-stream');
    const form = room.querySelector('form');
    const input = form.querySelector('[name=content]');
    const button = form.querySelector('button');
    const status = room.querySelector('.chat-status');
    const initial = JSON.parse(document.getElementById('club-chat-initial').textContent);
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

    function append(message) {
        if (message.id <= lastId) return;
        stream.querySelector('.chat-empty')?.remove();
        const bubble = document.createElement('article');
        bubble.className = 'club-chat-message' + (message.sent ? ' own' : '');
        const sender = document.createElement('strong');
        sender.textContent = message.sender;
        const content = document.createElement('p');
        content.textContent = message.content;
        const time = document.createElement('time');
        time.textContent = message.time;
        bubble.append(sender, content, time);
        stream.appendChild(bubble);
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
