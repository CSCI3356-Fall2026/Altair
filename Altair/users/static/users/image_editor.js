(() => {
    const form = document.querySelector('.profile-form, .club-form, [data-photo-editor]');
    const dialog = document.querySelector('#image-editor');
    const stage = dialog.querySelector('.crop-stage');
    const image = stage.querySelector('img');
    const slider = dialog.querySelector('#image-zoom');
    const apply = dialog.querySelector('#crop-apply');
    const status = dialog.querySelector('#crop-status');
    const picker = document.createElement('input');
    picker.type = 'file'; picker.accept = 'image/jpeg,image/png,image/webp';
    let active, draft, dirty = false, saving = false, scale = 1, left = 0, top = 0, ready = false, loadID = 0;
    const urls = new Set(), pointers = new Map();
    const cards = JSON.parse(document.querySelector('#image-editor-data').textContent).map(info => {
        const element = form.querySelector(`[data-image-field="${info.name}"]`);
        const card = { ...info, element, state: { source: info.source, url: info.url, crop: null, file: null, removed: false }, undo: null };
        card.state.crop = Object.keys(info.crop).length ? info.crop : null;
        element.querySelector('[data-action="choose"]').onclick = () => { active = card; choose(); };
        element.querySelector('[data-action="adjust"]').onclick = () => { active = card; open({ ...card.state }); };
        element.querySelector('[data-action="remove"]').onclick = () => {
            card.undo = { ...card.state }; card.state = { ...card.state, removed: true }; dirty = true; update(card);
        };
        element.querySelector('[data-action="undo"]').onclick = () => { card.state = card.undo; card.undo = null; dirty = true; update(card); };
        return card;
    });
    function choose() { picker.value = ''; picker.click(); }
    picker.onchange = () => {
        const file = picker.files[0];
        if (!file) return;
        let error = '';
        if (!['image/jpeg','image/png','image/webp'].includes(file.type)) error = 'Choose a JPG, PNG, or WebP image.';
        const limit = active.maxMB || 10;
        if (file.size > limit * 1024 * 1024) error = `Choose an image under ${limit} MB.`;
        if (error) { (dialog.open ? status : active.element.querySelector('.image-status')).textContent = error; return; }
        const source = URL.createObjectURL(file); urls.add(source);
        open({ source, url: source, crop: null, file, removed: false });
    };
    function open(state) {
        draft = state; ready = false; apply.disabled = true; image.style.visibility = 'hidden';
        pointers.clear(); stage.classList.toggle('banner', active.banner); stage.classList.toggle('square', !!active.square);
        stage.classList.toggle('landscape', !!active.ratio);
        stage.style.aspectRatio = active.ratio || '';
        dialog.querySelector('h2').textContent = `Adjust ${active.title.toLowerCase()}`;
        apply.textContent = active.banner ? 'Use banner' : active.square ? 'Use logo' : 'Use photo';
        status.textContent = 'Loading image…';
        if (!dialog.open) dialog.showModal();
        const id = ++loadID;
        const loader = new Image();
        loader.onload = () => {
            if (id !== loadID || !dialog.open) return;
            image.src = state.source;
            draft.nw = loader.naturalWidth; draft.nh = loader.naturalHeight;
            ready = true; image.style.visibility = 'visible';
            const base = baseScale();
            if (state.crop) {
                scale = stage.clientWidth / (state.crop.width * draft.nw);
                slider.value = Math.max(1, Math.min(5, scale / base));
                scale = base * Number(slider.value);
                left = -state.crop.x * draft.nw * scale; top = -state.crop.y * draft.nh * scale;
            } else reset();
            paint(); apply.disabled = false;
            status.textContent = Math.min(draft.nw, draft.nh) < 300 ? 'This image is small and may look soft.' : '';
            stage.focus();
        };
        loader.onerror = () => { if (id === loadID) status.textContent = 'We could not load this image. Choose another image.'; };
        loader.src = state.source;
    }
    function baseScale() { return Math.max(stage.clientWidth / draft.nw, stage.clientHeight / draft.nh); }
    function paint() {
        if (!ready) return;
        left = Math.min(0, Math.max(stage.clientWidth - draft.nw * scale, left));
        top = Math.min(0, Math.max(stage.clientHeight - draft.nh * scale, top));
        Object.assign(image.style, { width: `${draft.nw * scale}px`, height: `${draft.nh * scale}px`, left: `${left}px`, top: `${top}px` });
    }
    function reset() {
        if (!ready) return;
        slider.value = 1; scale = baseScale();
        left = (stage.clientWidth-draft.nw*scale)/2; top = (stage.clientHeight-draft.nh*scale)/2; paint();
    }
    function zoom(value) {
        if (!ready) return;
        slider.value = Math.min(5, Math.max(1, value));
        const next = baseScale() * Number(slider.value), cx = stage.clientWidth/2, cy = stage.clientHeight/2;
        left = cx - (cx-left) * next/scale; top = cy - (cy-top) * next/scale; scale = next; paint();
    }
    slider.oninput = () => zoom(Number(slider.value));
    dialog.querySelectorAll('[data-zoom]').forEach(button => button.onclick = () => zoom(Number(slider.value)+Number(button.dataset.zoom)));
    dialog.querySelector('#crop-reset').onclick = reset;
    dialog.querySelector('#crop-replace').onclick = choose;
    dialog.querySelector('#crop-cancel').onclick = () => dialog.close();
    dialog.addEventListener('close', () => { ++loadID; pointers.clear(); active?.element.querySelector('[data-action="choose"]').focus(); });
    stage.onpointerdown = event => { if (!ready) return; stage.classList.add('moving'); stage.setPointerCapture(event.pointerId); pointers.set(event.pointerId, {x:event.clientX,y:event.clientY}); };
    stage.onpointermove = event => {
        if (!pointers.has(event.pointerId)) return;
        const old = pointers.get(event.pointerId), other = [...pointers.entries()].find(([id]) => id !== event.pointerId)?.[1];
        if (other) {
            const before = Math.hypot(old.x-other.x,old.y-other.y), after = Math.hypot(event.clientX-other.x,event.clientY-other.y);
            if (before) zoom(Number(slider.value)*after/before);
        } else { left += event.clientX-old.x; top += event.clientY-old.y; paint(); }
        pointers.set(event.pointerId, {x:event.clientX,y:event.clientY});
    };
    stage.onpointerup = stage.onpointercancel = event => { pointers.delete(event.pointerId); if (!pointers.size) stage.classList.remove('moving'); };
    stage.onkeydown = event => {
        const moves = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
        if (!moves[event.key] || !ready) return;
        event.preventDefault(); const step = event.shiftKey ? 20 : 4;
        left += moves[event.key][0]*step; top += moves[event.key][1]*step; paint();
    };
    new ResizeObserver(() => {
        if (!ready || !dialog.open) return;
        const oldScale = scale; scale = baseScale()*Number(slider.value);
        left *= scale/oldScale; top *= scale/oldScale; paint();
    }).observe(stage);
    apply.onclick = () => {
        if (!ready) return;
        draft.crop = {x:-left/(draft.nw*scale),y:-top/(draft.nh*scale),width:stage.clientWidth/(draft.nw*scale),height:stage.clientHeight/(draft.nh*scale)};
        active.state = { ...draft, removed:false, edited:true }; active.undo = null; dirty = true; update(active); dialog.close();
    };
    function update(card) {
        const state = card.state, exists = !!state.source && !state.removed;
        const input = card.element.querySelector('input[type="file"]'), transfer = new DataTransfer();
        if (state.file && !state.removed) transfer.items.add(state.file);
        input.files = transfer.files;
        card.element.querySelector('input[type="checkbox"]').checked = state.removed;
        card.element.querySelector('input[type="hidden"]').value = state.edited && !state.removed ? JSON.stringify(state.crop) : '';
        card.element.querySelector('[data-action="choose"]').textContent = exists ? 'Replace' : (card.banner ? 'Choose banner' : card.square ? 'Choose logo' : 'Choose photo');
        ['adjust','remove'].forEach(action => card.element.querySelector(`[data-action="${action}"]`).hidden = !exists);
        card.element.querySelector('[data-action="undo"]').hidden = !card.undo;
        card.element.querySelector('.image-status').textContent = state.removed ? 'Image removed. Save changes to apply.' : state.edited ? 'Unsaved changes' : '';
        const fieldPreview = card.element.querySelector('.image-preview');
        const fieldPreviewShell = card.element.querySelector('.image-preview-shell');
        if (fieldPreviewShell) fieldPreviewShell.hidden = !exists;
        if (fieldPreview) {
            fieldPreview.hidden = !exists;
            if (exists) fieldPreview.src = state.edited ? state.source : state.url;
        }
        const preview = document.querySelector(card.banner ? '#preview-banner' : '#preview-photo');
        [preview, card.ratio && fieldPreview].filter(Boolean).forEach(img => {
            img.hidden = !exists;
            if (!exists) return;
            img.parentElement.style.position = 'relative'; img.parentElement.style.overflow = 'hidden';
            if (state.edited && state.crop) {
                const c = state.crop; img.src = state.source;
                Object.assign(img.style, {position:'absolute',maxWidth:'none',width:`${100/c.width}%`,height:`${100/c.height}%`,left:`${-100*c.x/c.width}%`,top:`${-100*c.y/c.height}%`,objectFit:'fill',borderRadius:'0'});
            } else { img.src = state.url; img.removeAttribute('style'); }
        });
    }
    cards.forEach(update);
    form.addEventListener('input', () => { dirty = true; });
    form.addEventListener('change', () => { dirty = true; });
    window.addEventListener('beforeunload', event => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });
    form.addEventListener('submit', async event => {
        event.preventDefault(); if (saving) return;
        saving = true;
        const button = form.querySelector('[type="submit"]'), errors = document.querySelector('#editor-form-errors');
        button.disabled = true; errors.replaceChildren();
        try {
            const response = await fetch(form.action || location.href, {method:'POST',body:new FormData(form),headers:{'X-Image-Editor':'1'}});
            const data = await response.json();
            if (response.ok && data.redirect) { dirty = false; location.assign(data.redirect); return; }
            for (const [field, messages] of Object.entries(data.errors || {})) {
                const p = document.createElement('p'); p.textContent = `${field.replaceAll('_',' ')}: ${messages.map(m => m.message).join(' ')}`; errors.append(p);
            }
            if (!errors.childNodes.length) throw new Error();
            errors.focus();
        } catch { errors.textContent = 'Your changes have not been confirmed saved. Check your connection and try again; your image edits are still here.'; errors.focus(); }
        finally { saving = false; button.disabled = false; }
    });
    window.addEventListener('pagehide', () => urls.forEach(url => URL.revokeObjectURL(url)));
})();
