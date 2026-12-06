(() => {
    // Club chat and direct messages both mark their chat with the reactions poll URL.
    const room = document.querySelector('[data-reactions-url]');
    const token = document.querySelector('#chat-reaction-token input').value;
    const status = room.querySelector('.chat-status');
    const pending = new Set();
    function render(container, reactions) {
        const signature = JSON.stringify(reactions);
        if (container.dataset.state === signature) return;
        container.dataset.state = signature;
        // Keep existing buttons to preserve focus during polling.
        for (const reaction of reactions) {
            let button = Array.from(container.children).find(b => b.dataset.emoji === reaction.emoji);
            if (!button) {
                button = document.createElement('button');
                button.type = 'button';
                button.className = 'chat-reaction';
                button.dataset.emoji = reaction.emoji;
                container.appendChild(button);
            }
            if (container.closest('.club-chat-pins-list')) button.tabIndex = -1;
            button.classList.toggle('has-reactions', reaction.count > 0);
            button.setAttribute('aria-label', `${reaction.label}${reaction.count ? `, ${reaction.count} reactions` : ''}`);
            button.setAttribute('aria-pressed', String(reaction.mine));
            button.textContent = reaction.emoji + (reaction.count ? ` ${reaction.count}` : '');
        }
    }
    function update(message) {
        room.querySelectorAll(`.club-chat-message[data-id="${message.id}"] .chat-reactions`).forEach(container => render(container, message.reactions));
    }
    window.clubChatReactions = {render};
    room.addEventListener('click', async event => {
        const button = event.target.closest('.chat-reaction');
        if (!button || button.closest('.club-chat-pins-list')) return;
        const container = button.closest('.chat-reactions');
        const id = button.closest('[data-id]').dataset.id;
        if (pending.has(id)) return;
        pending.add(id);
        button.disabled = true;
        try {
            const body = new FormData();
            body.set('csrfmiddlewaretoken', token);
            body.set('emoji', button.dataset.emoji);
            body.set('action', button.getAttribute('aria-pressed') === 'true' ? 'remove' : 'add');
            const response = await fetch(container.dataset.url, {method: 'POST', body});
            if (!response.ok || response.redirected) throw new Error('Could not save your reaction. Check your connection and try again.');
            update(await response.json());
            status.textContent = '';
        } catch (error) { status.textContent = error.message; }
        finally { pending.delete(id); button.disabled = false; }
    });
    let refreshing = false;
    async function refresh() {
        if (document.hidden || refreshing) return;
        refreshing = true;
        try {
            const ids = [...new Set(Array.from(room.querySelectorAll('.club-chat-message[data-id]'), item => item.dataset.id))];
            for (let i = 0; i < ids.length; i += 100) {
                const response = await fetch(`${room.dataset.reactionsUrl}?ids=${ids.slice(i, i + 100).join(',')}`);
                if (!response.ok || response.redirected) return;
                const data = await response.json();
                data.messages.forEach(message => { if (!pending.has(String(message.id))) update(message); });
            }
        } catch (_) { /* Retry at the next interval without disturbing the chat. */ }
        finally { refreshing = false; }
    }
    setInterval(refresh, 3000);
    document.addEventListener('visibilitychange', refresh);
})();
