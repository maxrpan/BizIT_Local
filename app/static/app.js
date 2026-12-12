'use strict';
const root=document.querySelector('#root');let me=null,chats=[],deals=[],active=null,view='chat',authMode='login',poll=null,health=null;
const el=(tag,attrs={},...children)=>{const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==='class')n.className=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else n.setAttribute(k,v)}for(const c of children.flat())if(c!=null)n.append(c instanceof Node?c:document.createTextNode(String(c)));return n};
const btn=(label,fn,cls='')=>el('button',{class:cls,type:'button',onclick:fn},label);const txt=(t)=>el('p',{},t);const brand=()=>el('div',{class:'brand'},'BizIT');
async function api(path,method='GET',data){let r=await fetch('/api'+path,{method,headers:{'Content-Type':'application/json','X-BizIT-Request':'1'},body:data===undefined?undefined:JSON.stringify(data)});if(r.status===204)return;let j=await r.json();if(!r.ok)throw Error((typeof j.detail==='string'?j.detail:JSON.stringify(j.detail))+(r.headers.get('X-Request-ID')?' · ID: '+r.headers.get('X-Request-ID'):''));return j}
function showError(e){const n=document.querySelector('#error');if(n)n.textContent=e.message;else alert(e.message)}
function wrap(fn){return async()=>{try{await fn()}catch(e){showError(e)}}}
const themeKey = 'bizit-theme';
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
function applyTheme() {
    document.documentElement.dataset.theme = preference(themeKey) || (systemTheme.matches ? 'dark' : 'light');
}
applyTheme();
systemTheme.addEventListener('change', applyTheme);

const iconPaths = {
    file:'M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10z M13 3v7h7 M8 14h8 M8 17h5',
    mic:'M9 10V6a3 3 0 1 1 6 0v4a3 3 0 1 1-6 0z M5 10v1a7 7 0 0 0 14 0v-1 M12 18v4 M9 22h6',
    photo:'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
    profile:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2',
    send:'M12 19V5 M5 12l7-7 7 7',
    plus:'M12 5v14 M5 12h14',
    menu:'M4 6h16 M4 12h16 M4 18h16',
    close:'M6 6l12 12 M18 6 6 18',
    arrow:'M4 12h15 M13 6l6 6-6 6',
    play:'M8 5l12 7-12 7z',
    stop:'M6 6h12v12H6z',
};
const svgNS = 'http://www.w3.org/2000/svg';
function icon(name) {
    const svg = document.createElementNS(svgNS, 'svg');
    for (const [key, value] of Object.entries({
        viewBox:'0 0 24 24', fill:'none', stroke:'currentColor', 'stroke-width':'1.7',
        'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true', focusable:'false',
    })) svg.setAttribute(key, value);
    function path(d, cls) {
        const node = document.createElementNS(svgNS, 'path');
        node.setAttribute('d', d);
        if (cls) node.setAttribute('class', cls);
        svg.append(node);
    }
    if (name === 'trash') {
        path('M7 9l1 11h8l1-11 M10 11v6 M14 11v6', 'trash-bin');
        path('M4 7h16 M9 7V4h6v3', 'trash-lid');
    } else if (name === 'sound') {
        path('M3.5 9.25h3.8l4.8-4.1a.65.65 0 0 1 1.08.5v12.7a.65.65 0 0 1-1.08.5l-4.8-4.1H3.5a1 1 0 0 1-1-1v-3.5a1 1 0 0 1 1-1Z');
        path('M16.15 9.45a3.7 3.7 0 0 1 0 5.1M19 6.7a7.55 7.55 0 0 1 0 10.6', 'sound-wave');
        path('M4 20 20 4', 'sound-slash-cut');
        path('M4 20 20 4', 'sound-slash');
    } else if (name === 'theme') {
        path('M12 2.7v2.05m0 14.5v2.05M2.7 12h2.05m14.5 0h2.05M6.15 6.15l1.5 1.5m8.7 8.7 1.5 1.5m0-11.7-1.5 1.5m-8.7 8.7-1.5 1.5', 'day-rays');
        path('M17.15 12a5.15 5.15 0 1 1-10.3 0 5.15 5.15 0 0 1 10.3 0Z');
        path('M12 6.85a5.15 5.15 0 0 1 0 10.3Z', 'theme-dial');
        path('M19.2 3.9v3.2m-1.6-1.6h3.2', 'night-star');
    } else path(iconPaths[name]);
    return svg;
}

function iconButton(name, label, action, cls, withText = false) {
    const button = btn('', action, 'icon-button '+cls);
    button.setAttribute('aria-label', label);
    button.title = label;
    button.replaceChildren(icon(name), ...(withText ? [el('span', {}, label)] : []));
    return button;
}

function activityGlyph(kind, paths) {
    const svg = document.createElementNS(svgNS,'svg');
    svg.setAttribute('viewBox','0 0 24 24');
    svg.setAttribute('data-glyph',kind);
    for (const [name, shape] of paths) {
        const path = document.createElementNS(svgNS,'path');
        path.setAttribute('class',name);
        path.setAttribute('d',shape);
        svg.append(path);
    }
    return svg;
}

function activityCloud() {
    const mic = icon('mic');
    mic.setAttribute('data-glyph','speech');
    const bulb = activityGlyph('answer',[
        ['bulb-glass','M8 16c0-2-3-3.1-3-7a7 7 0 1 1 14 0c0 3.9-3 5-3 7l-.5 2h-7z'],
        ['bulb-filament','M9 10l3 2 3-2m-3 2v5m-2 4h4'],
    ]);
    const camera = activityGlyph('photo',[
        ['camera-body','M3 7.5h4.2l2-3h5.6l2 3H21v12H3z'],
        ['camera-shutter','M16 13.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0z'],
        ['camera-flash','M17.5 10h1'],
    ]);
    const pdf = activityGlyph('pdf',[
        ['paper','M5 3.5h8l5 5V21H5z M13 4v5h5'],
        ['paper-ink','M8 13h7m-7 3.5h5'],
        ['paper-open','M5 7h3v11l10 3V10'],
    ]);
    const sparks = el('span',{class:'activity-sparks'},Array.from({length:6},() => el('i')));
    return el('span',{class:'activity-cloud',role:'status','aria-hidden':'true'},
        el('span',{class:'activity-label'}),
        el('span',{class:'activity-art','aria-hidden':'true'},bulb,mic,camera,pdf,
            el('span',{class:'activity-wheel'}),sparks));
}

function reportHeading(kind, title, note, level = 'h2') {
    return el('header',{class:'report-heading'},
        el('div',{},el(level,{},title),note ? el('p',{class:'report-meta'},note) : null),
        el('report-emblem',{kind}));
}

function themeButton() {
    const control = iconButton('theme', 'Сменить тему', () => {
        const documentRoot = document.documentElement;
        const theme = documentRoot.dataset.theme === 'dark' ? 'light' : 'dark';
        preference(themeKey, theme);
        documentRoot.classList.add('theme-switching');
        documentRoot.dataset.theme = theme;
        sync();
        requestAnimationFrame(() => requestAnimationFrame(() => documentRoot.classList.remove('theme-switching')));
    }, 'theme-button');
    function sync() {
        const dark = document.documentElement.dataset.theme === 'dark';
        control.dataset.appearance = dark ? 'dark' : 'light';
        const label = dark ? 'Включить светлую тему' : 'Включить тёмную тему';
        control.setAttribute('aria-label', label);
        control.title = label;
    }
    sync();
    return control;
}

let disposeComposer = () => {};
let renderVersion = 0;
let creatingChat = false;
let refreshVersion = 0;
const chatDrafts = new Map();

function showTelegramPairing() {
    const ticket = new URLSearchParams(location.hash.slice(1)).get('telegram');
    if (!ticket || !health?.telegram_enabled || !me || me.role === 'unselected') return;
    history.replaceState(null, '', location.pathname + location.search);
    const dialog = el('dialog', {class:'delete-dialog', 'aria-labelledby':'telegram-pair-title'});
    const content = el('div', {});
    const error = el('p', {class:'error', role:'alert'});
    const close = btn('Закрыть', () => dialog.close());
    const confirmButton = btn('Получить код', async () => {
        confirmButton.disabled = true;
        try {
            const result = await api('/telegram/pair', 'POST', {ticket});
            content.replaceChildren(txt('Отправьте эту команду в личном чате с ботом. Она подтверждает, что Telegram-аккаунт принадлежит вам.'),
                el('pre', {class:'pair-code'}, '/link '+result.code));
            confirmButton.hidden = true;
        } catch (failure) {
            error.textContent = failure.message;
            confirmButton.disabled = false;
        }
    }, 'primary');
    content.append(txt('Вы вошли как '+me.email+'. После подтверждения вы сможете открывать свои AI-диалоги из Telegram.'));
    dialog.append(el('h2', {id:'telegram-pair-title'}, 'Подключить Telegram'), content, error,
        el('div', {class:'row dialog-actions'}, close, confirmButton));
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    root.append(dialog);
    dialog.showModal();
}

async function telegramProfile() {
    if (!health?.telegram_enabled) return null;
    const binding = await api('/telegram/status');
    return panel('Telegram', txt(binding.linked ? 'Аккаунт Telegram подключён.' : 'Чтобы подключиться, напишите боту /start.'),
        binding.linked ? btn('Отключить Telegram', wrap(async () => {
            await api('/telegram/link', 'DELETE');
            await render();
        })) : null);
}

function gate() {
    renderVersion++;
    disposeComposer();
    clearInterval(poll);
    const error = el('div', {id:'error', class:'error', role:'alert'});
    const card = el('div', {class:'auth'}, brand());
    root.replaceChildren(el('div', {class:'gate'}, el('div', {class:'gate-theme'}, themeButton()), card));
    if (me?.role === 'unselected') {
        const choices = el('div', {class:'auth'});
        for (const [role, label] of [['customer','Я заказчик'],['provider','Я исполнитель']]) {
            choices.append(btn(label, async () => {
                const controls = choices.querySelectorAll('button');
                controls.forEach(button => button.disabled = true);
                try {
                    me = await api('/me/role', 'PUT', {role});
                    await newChat();
                } catch (err) {
                    showError(err);
                } finally {
                    controls.forEach(button => button.disabled = false);
                }
            }, 'role'));
        }
        card.append(el('h1', {}, 'Как вы хотите использовать BizIT?'), choices, error, btn('Выйти', wrap(logout)));
        return;
    }
    const registering = authMode === 'register';
    const name = el('input', {required:'', autocomplete:'name', maxlength:'100'});
    const email = el('input', {type:'email', required:'', autocomplete:'username', maxlength:'254'});
    const password = el('input', {type:'password', required:'', maxlength:'128',
        autocomplete:registering ? 'new-password' : 'current-password', ...(registering ? {minlength:'12'} : {})});
    const label = (title, input) => el('label', {class:'field'}, title, input);
    const action = registering ? 'Зарегистрироваться' : 'Войти';
    const submit = el('button', {class:'primary', type:'submit'}, action);
    const toggle = btn(registering ? 'Уже есть аккаунт? Войти' : 'Нет аккаунта? Зарегистрироваться', () => {
        authMode = registering ? 'login' : 'register';
        gate();
    });
    const form = el('form', {class:'auth'},
        registering ? label('Ваше имя', name) : null,
        label('Электронная почта', email), label(registering ? 'Пароль от 12 символов' : 'Пароль', password),
        submit, error);
    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = toggle.disabled = true;
        submit.textContent = 'Подождите…';
        error.textContent = '';
        try {
            me = await api('/auth/'+authMode, 'POST', {
                email:email.value, password:password.value, ...(registering ? {name:name.value} : {})
            });
            await start();
        } catch (err) {
            showError(err);
        } finally {
            submit.disabled = toggle.disabled = false;
            submit.textContent = action;
        }
    });
    card.append(el('h1', {}, registering ? 'Создайте аккаунт' : 'Войдите в BizIT'), form, toggle);
    if (health?.local_demo) card.append(txt('Демо-база: синтетические аккаунты, AI отключён.'));
}
async function refresh() {
    const version = ++refreshVersion;
    const result = await Promise.all([api('/chats'), api('/deals')]);
    if (version === refreshVersion) [chats, deals] = result;
}
async function start(){if(!me||me.role==='unselected'){gate();return}await refresh();active=chats[0]?.id||null;view='chat';await render()}
async function logout(){await api('/auth/logout','POST');me=null;active=null;chatDrafts.clear();gate()}
async function newChat() {
    if (creatingChat) return;
    creatingChat = true;
    const previous = root.querySelector('.composer-dock');
    if (previous) previous.inert = true;
    try {
        const chat = await api('/chats', 'POST');
        active = chat.id;
        view = 'chat';
        await refresh();
        await render();
    } finally {
        if (previous) previous.inert = false;
        creatingChat = false;
    }
}

async function openChat(id) {
    if (active === id && view === 'chat') {
        root.querySelector('.drawer-close')?.click();
        return;
    }
    active = id;
    view = 'chat';
    await render();
}

function panel(title, ...content) {
    return el('section', {class:'panel'}, el('b', {}, title), ...content);
}

function showDeleteChat(chat, onRemoved) {
    const message = 'Переписка и сохранённая озвучка будут удалены без возможности восстановления. Связанные задачи и сделки сохранятся.';
    const dialog = el('dialog', {class:'delete-dialog', 'aria-labelledby':'delete-title'});
    const error = el('p', {class:'error', role:'alert'});
    const cancel = btn('Отмена', () => dialog.close());
    const remove = btn('Удалить чат', async () => {
        remove.disabled = cancel.disabled = true;
        error.textContent = '';
        try {
            await api('/chats/'+chat.id, 'DELETE');
        } catch (failure) {
            error.textContent = failure.message;
            remove.disabled = cancel.disabled = false;
            return;
        }
        dialog.close();
        await onRemoved();
    }, 'primary');
    dialog.addEventListener('cancel', event => { if (remove.disabled) event.preventDefault(); });
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    dialog.append(el('div', {class:'dialog-icon'}, icon('trash')),
        el('h2', {id:'delete-title'}, 'Удалить диалог?'),
        el('strong', {class:'dialog-chat-title'}, chat.title),
        txt(message), error, el('div', {class:'row dialog-actions'}, cancel, remove));
    root.append(dialog);
    dialog.showModal();
    cancel.focus();
}

async function render({showProjectNext = false} = {}) {
    const version = ++renderVersion;
    disposeComposer();
    disposeComposer = () => {};
    clearInterval(poll);
    const current = () => renderVersion === version;
    const chatId = active;
    if (view === 'profile') {
        await refresh();
        if (!current()) return;
    }
    const history = el('nav', {class:'history', 'aria-label':'История чатов'});
    const threadTitle = el('b', {class:'thread-title'});

    function drawHistory() {
        const groups = [['Диалоги с ИИ', false], ['Проектные чаты', true]];
        const sections = groups.map(([label, shared]) => {
            const rows = chats.filter(chat => (chat.kind === 'project') === shared).map(chat => {
                const isActive = chat.id === active && view === 'chat';
                const open = btn(chat.title, wrap(() => openChat(chat.id)), 'chat-link');
                if (isActive) open.setAttribute('aria-current', 'page');
                const remove = shared ? null : iconButton('trash', 'Удалить чат: '+chat.title, () => {
                    showDeleteChat(chat, wrap(async () => {
                        refreshVersion++;
                        chatDrafts.delete(chat.id);
                        chats = chats.filter(item => item.id !== chat.id);
                        if (active === chat.id && view === 'chat') {
                            active = chats[0]?.id || null;
                            await render();
                        } else if (current()) {
                            drawHistory();
                            history.querySelector('[aria-current="page"]')?.focus();
                        }
                    }));
                }, 'delete-chat');
                return el('div', {class:'chat-row'+(isActive ? ' active' : '')}, open, remove);
            });
            return el('div', {class:'chat-group'}, el('small', {}, label), ...rows);
        });
        history.replaceChildren(...sections);
        threadTitle.textContent = chats.find(chat => chat.id === chatId)?.title || 'Диалоги';
        threadTitle.title = threadTitle.textContent;
    }

    const profileAction = wrap(async () => { view = 'profile'; await render(); });
    const close = iconButton('close', 'Закрыть список чатов', () => toggleDrawer(false), 'mobile drawer-close');
    const side = el('aside', {class:'side', id:'chat-drawer'},
        el('div', {class:'side-heading'}, brand(), close),
        iconButton('plus', 'Новый чат', wrap(newChat), 'new-chat', true),
        history,
        btn(me.name+' · Мой профиль'+(deals.some(isIncomingDeal)?' • новое согласование':''), profileAction, 'account-link'));
    const backdrop = btn('Закрыть список чатов', () => toggleDrawer(false), 'drawer-backdrop');
    backdrop.tabIndex = -1;
    backdrop.setAttribute('aria-hidden', 'true');
    const drawer = iconButton('menu', 'Список чатов', wrap(async () => {
        toggleDrawer(true);
        await refresh();
        if (current()) drawHistory();
    }), 'mobile menu-toggle');
    drawer.setAttribute('aria-controls', side.id);
    drawer.setAttribute('aria-expanded', 'false');
    function toggleDrawer(open) {
        const wasOpen = side.classList.contains('open');
        side.classList.toggle('open', open);
        drawer.setAttribute('aria-expanded', String(open));
        if (open) close.focus();
        else if (wasOpen) drawer.focus();
    }
    side.addEventListener('keydown', event => { if (event.key === 'Escape') toggleDrawer(false); });
    const main = el('div', {class:'main'});
    const inner = el('div', {class:'inner'});
    main.append(inner);
    const inChat = view === 'chat';
    const privateChat = inChat && chats.some(chat => chat.id === chatId && chat.kind !== 'project');
    const mascotHost = privateChat ? btn('Привет, BizAI', () => {}, 'mascot-host') : null;
    if (mascotHost) {
        mascotHost.setAttribute('aria-label', 'Поздороваться с BizAI');
        mascotHost.title = 'Поздороваться с BizAI';
        mascotHost.replaceChildren();
    }
    const title = el('div', {class:'top-label'},
        inChat ? threadTitle : el('b', {}, 'Мой профиль'),
        privateChat && !health?.ai_configured ? el('small', {}, health?.local_demo ? 'Демо' : 'AI не подключён') : null);
    const identity = el('div', {class:'assistant-identity'}, drawer, title);
    const theme = themeButton();
    const profileButton = iconButton('profile', inChat ? 'Профиль' : 'Вернуться в чат', wrap(async () => {
        view = view === 'profile' ? 'chat' : 'profile';
        await render();
    }), 'top-profile');
    profileButton.setAttribute('aria-pressed', String(!inChat));
    const topActions = el('div', {class:'top-actions'}, theme, profileButton);
    const top = el('header', {class:'top'}, identity, el('div', {class:'thread-illustration', 'aria-hidden':'true'}), topActions);
    const workArea = el('section', {class:privateChat ? 'work has-mascot' : 'work'}, top, main);
    root.replaceChildren(el('div', {class:'shell'}, side, backdrop, workArea));
    drawHistory();
    showTelegramPairing();
    inner.append(el('div', {id:'error', class:'error', role:'alert'}));
    if (!inChat) { await profile(inner); return; }
    if (!chatId) {
        inner.append(el('div', {class:'welcome'}, el('h1', {}, 'Начнём?'),
            iconButton('plus', 'Новый чат', wrap(newChat), 'primary', true)));
        return;
    }

    const mascot = mascotHost && window.BizAI ? new BizAI(mascotHost) : null;
    const mascotMotion = mascot ? makeMascotInteractive(mascotHost, mascot) : null;
    const voice = privateChat ? chatVoice(chatId, mascot, mascotMotion) : null;
    let disposeInputs = () => {};
    let detailsLifetime;
    function dispose() {
        detailsLifetime?.abort();
        disposeInputs();
        voice?.dispose();
        mascotMotion?.dispose();
        mascot?.destroy();
        window.removeEventListener('pagehide', dispose);
    }
    disposeComposer = dispose;
    window.addEventListener('pagehide', dispose);

    const data = await api('/chats/'+chatId+'/messages');
    if (!current()) return;
    if (voice && health?.speech_enabled) topActions.prepend(voice.auto);
    const initialReply = data.messages.slice().reverse().find(message => message.role === 'assistant');
    if (initialReply) voice?.remember(initialReply.id);
    const welcome = el('div', {class:privateChat ? 'welcome welcome-card' : 'welcome'}, el('div', {class:'welcome-copy'},
        el('h1', {}, data.chat.kind==='scoring' ? 'Что умеет ваша команда?' :
            data.chat.kind==='project' ? 'Обсудите проект' : 'Что хотите улучшить в бизнесе?'),
        txt(data.chat.kind === 'project' ? 'Сообщения видны участникам проекта.'
            : 'Начните с конкретного примера. BizAI задаст уточняющий вопрос.')));
    if (privateChat) {
        const prompts = data.chat.kind === 'scoring'
            ? [['Рассказать о команде', 'Наша команда занимается…'], ['Описать кейс', 'Один из наших проектов — …']]
            : [['Описать процесс', 'Сейчас мы…'], ['Поставить цель', 'Хотим сократить…']];
        welcome.append(el('div', {class:'starter-actions'},
            ...prompts.map(([label, draft]) => {
                const action = btn(label, () => inputs.prefill(draft), 'starter-action');
                action.append(icon('arrow'));
                return action;
            })));
    }
    const list = el('div', {class:'messages', role:'log', 'aria-label':'Сообщения чата', 'aria-live':'off', 'aria-relevant':'additions'});
    const details = el('div', {class:'chat-details'});
    inner.append(welcome, list, details);
    const seen = new Set();
    let activeFollowUp;

    function bubble(message, fresh, finalReport) {
        const scoring = data.chat.kind === 'scoring';
        const item = el('article', {class:'bubble '+(message.mine ? 'mine' : 'other')+
            (fresh ? ' fresh' : '')+(finalReport ? ' report-card report-message' : '')},
            finalReport ? reportHeading(scoring ? 'matching' : 'passport',scoring ? 'Черновик профиля' : 'Итог диагностики','BizAI')
                : el('small', {class:'message-name'}, message.mine ? 'Вы' : message.role==='assistant' ? 'BizAI' : 'Собеседник'),
            el('div', {class:'message-text'}, message.text),
            message.role === 'assistant' && health?.speech_enabled ? voice?.buttons(message.id) : null);
        return item;
    }
    function append(messages, fresh = false) {
        const added = [];
        let previous;
        for (const message of messages) {
            const finalReport = message.passport_report || (privateChat && message.role === 'assistant' &&
                previous?.role === 'user' && previous.text.trim().toLowerCase() === '/готово');
            previous = message;
            if (seen.has(message.id)) continue;
            seen.add(message.id);
            const item = bubble(message, fresh, finalReport);
            if (message.role === 'assistant') {
                activeFollowUp?.remove();
                activeFollowUp = null;
                if (message.follow_up && data.chat.kind !== 'project') {
                    activeFollowUp = followUpCard(message.follow_up, answer => inputs.addAnswer(answer));
                    item.append(activeFollowUp);
                }
            }
            list.append(item);
            added.push(item);
        }
        welcome.hidden = !!list.childElementCount;
        return added;
    }

    function scroll(fresh = false) {
        main.scrollTo({top:main.scrollHeight, behavior:fresh && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'instant'});
    }
    let pendingBubble = null;
    function preview(text) {
        pendingBubble = bubble({text, mine:true}, true);
        list.append(pendingBubble);
        welcome.hidden = true;
        pendingBubble.scrollIntoView({
            block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
        });
    }
    function clearPreview() {
        pendingBubble?.remove();
        pendingBubble = null;
        welcome.hidden = !!list.childElementCount;
    }
    async function sent(result) {
        const userMessage = result.messages.find(message => message.mine);
        if (pendingBubble && userMessage && !seen.has(userMessage.id)) {
            seen.add(userMessage.id);
            pendingBubble = null;
        } else clearPreview();
        const newItems = append(result.messages, true);
        const reply = result.messages.find(message => message.role === 'assistant');
        if (reply && newItems.length) voice?.reply(reply.id);
        // Keep the new exchange in view even when a generated draft follows it.
        if (newItems.length) newItems.at(-1).scrollIntoView({
            block:'nearest', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
        });
        try {
            const [latest] = await Promise.all([api('/chats/'+chatId+'/messages'), refresh()]);
            if (!current()) return;
            drawHistory();
            await showDetails(latest.chat);
        } catch {
            // The committed messages are already visible. The next chat load refreshes the cards.
        }
    }

    async function showDetails(chat) {
        if (chat.kind === 'project') return;
        let existing = null;
        if (chat.kind === 'diagnostic') existing = (await api('/projects')).find(project => project.chat_id === chat.id);
        if (!current()) return;
        detailsLifetime?.abort();
        detailsLifetime = new AbortController();
        details.replaceChildren();
        const context = chat.context;
        const editor = chat.kind === 'diagnostic' && me.role === 'customer' && (!existing || existing.status === 'draft')
            ? editDetails('Дополнить паспорт', existing?.passport || {}, PASSPORT_FIELDS, async value => {
                await api('/chats/'+chat.id+'/passport?version='+(existing?.version ?? 0), 'PUT', value);
                await render();
            })
            : null;
        if (existing) details.append(projectCard(existing, context, editor, detailsLifetime.signal));
        else if (editor) details.append(panel('Задача', editor));
        if (chat.kind === 'scoring' && context.provider) {
            details.append(el('section',{class:'report-card'},
                reportHeading('matching','Черновик профиля'), readable(context.provider, PROVIDER_FIELDS),
                draftSources(context, PROVIDER_FIELDS), completenessCard(chat.profile_completeness),
                btn('Сохранить профиль', wrap(async () => {
                    me = await api('/me/provider-profile', 'PUT', context.provider);
                    alert('Профиль сохранён как заявленный');
                }), 'primary')));
        }
        if (chat.kind === 'scoring' && me.role === 'provider') {
            details.append(editDetails('Заполнить профиль вручную', context.provider || me.profile || {}, PROVIDER_FIELDS, async value => {
                me = await api('/me/provider-profile', 'PUT', value);
                await render();
            }));
        }
    }

    append(data.messages);
    list.setAttribute('aria-live', 'polite');
    const inputs = chatComposer(data.chat, {sent, preview, clearPreview, voice});
    disposeInputs = inputs.dispose;
    const compose = el('div', {class:'dock-inner'}, voice?.status, inputs.status, inputs.retry, inputs.review,
        el('div', {class:'composer'}, inputs.textarea, el('div', {class:'composer-actions'}, inputs.tools, inputs.send)),
        el('small', {class:'keyboard-hint'}, el('kbd', {}, 'Shift'), ' + ', el('kbd', {}, 'Enter'), ' — новая строка'));
    const mascotDock = mascotHost ? el('div', {class:'mascot-anchor'}, mascotHost, voice?.cloud) : null;
    workArea.append(el('div', {class:'composer-dock'}, el('div', {class:'dock-layout'}, mascotDock, compose)));
    if (data.chat.kind === 'project') {
        const terms = termsPanel(chatId), pilot = pilotPanel(chatId);
        const brief = projectBrief(chatId);
        details.append(brief.node, terms.node, pilot.node);
        const refreshPanels = () => Promise.all([brief.refresh(), terms.refresh(), pilot.refresh()]);
        refreshPanels().catch(error => { if (current()) showError(error); });
        poll = setInterval(async () => {
            if (!current()) return;
            try {
                const fresh = await api('/chats/'+chatId+'/messages');
                if (!current()) return;
                const atEnd = main.scrollHeight - main.scrollTop - main.clientHeight < 100;
                if (append(fresh.messages, true).length && atEnd) scroll(true);
                await refreshPanels();
            } catch {}
        }, 3000);
    } else await showDetails(data.chat);
    if (current()) {
        const nextStep = showProjectNext && details.querySelector('[data-project-next]');
        if (nextStep) {
            nextStep.scrollIntoView({block:'center'});
            nextStep.focus({preventScroll:true});
        } else scroll();
    }
}
const PASSPORT_FIELDS=[['industry','Отрасль'],['process','Текущий процесс'],['pain','Проблема'],['baseline','Исходные показатели'],['goal','Цель'],['kpi','KPI (по одному на строку)','list'],['data','Данные'],['constraints','Ограничения'],['budget_rub','Бюджет пилота, ₽','number'],['deadline_days','Срок, дней','number'],['skills','Компетенции (по одной на строку)','list'],['hypotheses','Гипотезы (по одной на строку)','list'],['route','Маршрут',['unknown','buy','adapt','build','non_ai']]];
const PROVIDER_FIELDS=[['company','Название компании / команды'],['kind','Тип',['company','individual','talent']],['skills','Навыки (по одному на строку)','list'],['industries','Отрасли (по одной на строку)','list'],['products','Продукты (по одному на строку)','list'],['evidence','Портфолио (по одной записи на строку)','list'],['limitations','Ограничения'],['price_min_rub','Пилот от, ₽','number'],['available_days','Старт через дней','number'],['free_poc','Добровольно готов к бесплатному PoC','bool']];
const REQUIREMENT_FIELDS = [
    ['title','Требование',160], ['category','Категория',['functional','integration','security','operational']],
    ['priority','Приоритет',[null,'must','should','could']], ['acceptance','Критерий приёмки',1000], ['capability','Тег для подбора',160],
    ['minimum_level','Минимальный уровень навыка 0–4','number']
];
const METRIC_FIELDS = [
    ['name','Название показателя',160], ['unit','Единица измерения',160], ['baseline','Исходное значение','decimal'],
    ['target','Целевое значение','decimal'], ['operator','Сравнение',[null,'lte','gte','eq']],
    ['method','Метод измерения',1000], ['source','Источник данных',1000]
];
const COMPETENCY_FIELDS = [['name','Навык',160],['level','Самооценка 0–4','number'],['example','Пример применения',1000]];
const OFFERING_FIELDS = [['name','Решение',160],['maturity','Зрелость',[null,'prototype','pilot','production']],
    ['integrations','Интеграции (по одной на строку)','list']];
const EVIDENCE_FIELDS = [['title','Название',160],['kind','Тип',['portfolio','repository','demo','case','training']],
    ['reference','Ссылка или описание',1000],['outcome','Заявленный результат',1000]];
PASSPORT_FIELDS.push(['scale','Масштаб',1000],['impact','Последствия',1000],
    ['decision_process','Как принимается решение',1000],['metrics','Измеримые KPI',{fields:METRIC_FIELDS,max:10}],
    ['requirements','Требования',{fields:REQUIREMENT_FIELDS,max:20}]);
PROVIDER_FIELDS.push(['delivery_days','Длительность работ, дней','number'],
    ['implementation_min_rub','Внедрение от, ₽','number'],['competencies','Самооценка компетенций',{fields:COMPETENCY_FIELDS,max:30}],
    ['offerings','Решения и интеграции',{fields:OFFERING_FIELDS,max:20}],
    ['evidence_claims','Заявленные доказательства',{fields:EVIDENCE_FIELDS,max:20}],
    ['declared_controls','Меры безопасности и эксплуатации (по одной на строку)','list']);
const labels={verified:'Подтвердить доказательство',rejected:'Отклонить доказательство',synthetic:'Синтетические данные',deidentified:'Обезличенные данные',
    measured:'Фактическое измерение',simulated:'Симуляция',accept:'Принять',changes:'Вернуть на доработку',reject:'Отклонить',functional:'Функции',integration:'Интеграция',security:'Безопасность',operational:'Эксплуатация',
    must:'Обязательно',should:'Желательно',could:'Опционально',lte:'Не более',gte:'Не менее',eq:'Равно',
    prototype:'Прототип',pilot:'Пилот',production:'В эксплуатации',portfolio:'Портфолио',repository:'Репозиторий',
    demo:'Демонстрация',case:'Кейс',training:'Учебный проект',unknown:'Не определён',buy:'Готовый продукт',adapt:'Кастомизация',build:'Разработка',non_ai:'Без ИИ',company:'Компания',individual:'Специалист',talent:'Молодая команда'};
const DEAL_FIELDS = [
    ['scope','Объём работ',1000], ['price_rub','Цена, ₽','number'], ['duration_days','Срок выполнения, дней','number'],
    ['data_policy','Какие данные используются и как',1000],
    ['data_mode','Режим данных для Talent',[null,'synthetic','deidentified']], ['usage_rights','Права использования результата',1000],
    ['acceptance','Правила приёмки',1000], ['metrics','KPI',{fields:METRIC_FIELDS,max:10}]
];

const photoRetryDelays = [2, 5, 10, 10, 15, 15, 20, 20, 25, 30];

function waitForRetry(seconds, signal) {
    return new Promise((resolve, reject) => {
        if (signal.aborted) { reject(signal.reason); return; }
        const abort = () => {
            clearTimeout(timer);
            reject(signal.reason);
        };
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort);
            resolve();
        }, seconds * 1000);
        signal.addEventListener('abort', abort, {once:true});
    });
}

async function extractText(chatId, kind, file, mime, signal) {
    const url = '/api/chats/'+chatId+'/attachments/'+kind;
    const headers = {'Content-Type':mime, 'X-BizIT-Request':'1'};
    if (kind !== 'pdf') headers['X-BizIT-Media-Consent'] = 'synthetic';
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await fetch(url, {
                method:'POST', headers, body:file, signal
            });
            const result = await response.json().catch(() => null);
            if (response.ok && typeof result?.text === 'string') return result;
            const retryable = result?.retryable ?? (
                !result?.detail && [408, 429, 500, 502, 503, 504].includes(response.status)
            );
            if (kind !== 'photo' || !retryable) {
                const error = new Error(typeof result?.detail === 'string' ? result.detail : 'Не удалось обработать файл.');
                error.retryable = result?.retryable === true;
                throw error;
            }
            delay = result?.retry_after || 0;
        } catch (error) {
            if (kind !== 'photo' || signal.aborted || !(error instanceof TypeError)) throw error;
        }
        if (attempt === photoRetryDelays.length || delay > 120) {
            throw new Error('Временно не удалось распознать фото. Попробуйте позже.');
        }
        await waitForRetry(Math.max(photoRetryDelays[attempt], delay), signal);
    }
}

const messageRetryDelays = [1, 2, 4, 8, 12, 16, 24];

async function submitMessage(chatId, draft, signal) {
    const url = '/api/chats/'+chatId+'/messages';
    for (let attempt = 0; ; attempt++) {
        let delay = 0;
        try {
            const response = await fetch(url, {
                method:'POST', headers:{'Content-Type':'application/json', 'X-BizIT-Request':'1'},
                body:JSON.stringify(draft), signal
            });
            const result = await response.json().catch(() => null);
            if (response.ok && Array.isArray(result?.messages)) return result;
            const retryable = result?.retryable ?? (
                !result?.detail && [200, 408, 425, 429, 500, 502, 503, 504].includes(response.status)
            );
            if (!retryable) throw new Error(typeof result?.detail === 'string' ? result.detail : 'Проверьте текст сообщения.');
            delay = result?.retry_after || 0;
        } catch (error) {
            if (signal.aborted || !(error instanceof TypeError)) throw error;
        }
        if (attempt === messageRetryDelays.length || delay > 30) {
            throw new Error('Не удалось отправить сообщение. Текст сохранён в поле ввода.');
        }
        await waitForRetry(Math.max(delay, messageRetryDelays[attempt]), signal);
    }
}

function chatComposer(chat, {sent, preview, clearPreview, voice}) {
    const textarea = el('textarea', {placeholder:'Сообщение…','aria-label':'Сообщение',maxlength:12000});
    const lifetime = new AbortController();
    let processing = false, sendPending = false, recording = null, failedVoice = null, remoteAllowed = false;

    function confirmMedia() {
        if (!health?.ai_configured) {
            setStatus('AI не подключён. PDF с текстовым слоем можно обработать локально.');
            return false;
        }
        remoteAllowed ||= confirm('Отправить синтетическую запись или фото на внешнюю обработку? Используйте вымышленные данные.');
        return remoteAllowed;
    }
    textarea.value = chatDrafts.get(chat.id)?.text || '';
    textarea.addEventListener('input', () => {
        if (textarea.value) chatDrafts.set(chat.id, {text:textarea.value});
        else chatDrafts.delete(chat.id);
        updateControls();
    });
    const send = iconButton('send', 'Отправить', async () => {
        const text = textarea.value;
        if (sendPending || processing || recording || !text.trim()) return;
        if (chat.kind !== 'project' && ['/готово','/ready'].includes(text.trim().toLowerCase())) {
            setStatus('Черновик обновляется в обычном диалоге. Напишите о задаче или дополните паспорт в форме.');
            return;
        }
        const saved = chatDrafts.get(chat.id);
        const draft = {text, request_id:saved?.text === text && saved.request_id || crypto.randomUUID(),
            automatic_speech:voice?.unlockIfAutomatic() ?? false};
        chatDrafts.set(chat.id, draft);
        sendPending = true;
        setStatus(chat.kind === 'project' ? 'Отправляем…' : '');
        voice?.setWork('message', true);
        preview(text);
        updateControls();
        try {
            const result = await submitMessage(chat.id, draft, lifetime.signal);
            if (chatDrafts.get(chat.id) === draft) chatDrafts.delete(chat.id);
            if (!lifetime.signal.aborted) {
                textarea.value = '';
                setStatus('');
                voice?.setWork('message', false);
                await sent(result);
            }
        } catch (error) {
            if (!lifetime.signal.aborted) {
                clearPreview();
                setStatus(error.message);
            }
        } finally {
            sendPending = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork('message', false);
                updateControls();
            }
        }
    }, 'primary send-button');
    textarea.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            send.click();
        }
    });

    const status = el('div', {role:'status', class:'foot'});
    status.hidden = true;
    const retry = btn('Повторить расшифровку', () => {
        if (failedVoice && !processing && !recording && !sendPending) {
            processFile('voice', failedVoice.file, failedVoice.mime);
        }
    }, 'retry-voice');
    retry.hidden = true;
    const review = el('textarea', {'aria-label':'Распознанный текст'});
    const reviewPanel = el('div', {class:'review-panel'}, review, btn('Добавить в сообщение', () => {
        if (insertText(review.value)) {
            review.value = '';
            reviewPanel.hidden = true;
            setStatus('Проверьте текст перед отправкой.');
        } else {
            setStatus('Сократите текст до 12 000 символов вместе с сообщением.');
        }
    }), btn('Убрать', () => {
        review.value = '';
        reviewPanel.hidden = true;
        setStatus('');
    }));
    reviewPanel.hidden = true;

    function setStatus(text) {
        status.textContent = text;
        status.hidden = !text;
    }

    function insertText(text) {
        const combined = [textarea.value.trim(), text.trim()].filter(Boolean).join('\n\n');
        if (Array.from(combined).length > 12000) return false;
        textarea.value = combined;
        chatDrafts.set(chat.id, {text:combined});
        textarea.focus();
        return true;
    }

    async function processFile(kind, file, mime) {
        failedVoice = null;
        processing = true;
        voice?.setWork(kind, true);
        updateControls();
        setStatus(kind === 'voice' ? 'Расшифровываем запись…' : '');
        try {
            const result = await extractText(chat.id, kind, file, mime, lifetime.signal);
            if (lifetime.signal.aborted) return;
            if (kind === 'photo' || kind === 'pdf') voice?.celebrate(kind);
            if (insertText(result.text)) {
                setStatus(['Проверьте текст перед отправкой.', result.note].filter(Boolean).join(' '));
            } else {
                review.value = result.text;
                reviewPanel.hidden = false;
                setStatus('Сократите распознанный текст перед добавлением в сообщение.');
                review.focus();
            }
        } catch (error) {
            if (!lifetime.signal.aborted) {
                if (kind === 'voice' && (error.retryable || error instanceof TypeError)) failedVoice = {file, mime};
                setStatus(error instanceof TypeError ? 'Связь прервалась.' : error.message);
            }
        } finally {
            processing = false;
            if (!lifetime.signal.aborted) {
                voice?.setWork(kind, false);
                updateControls();
            }
        }
    }

    function fileButton(label, kind, accept) {
        const input = el('input', {type:'file', accept});
        input.hidden = true;
        input.addEventListener('change', () => {
            const file = input.files[0];
            input.value = '';
            if (!file || processing || sendPending || recording) return;
            const extension = file.name.split('.').pop().toLowerCase();
            const types = {
                pdf:'application/pdf', jpg:'image/jpeg', jpeg:'image/jpeg', png:'image/png',
                webp:'image/webp', webm:'audio/webm', mp4:'audio/mp4', m4a:'audio/mp4',
                ogg:'audio/ogg', wav:'audio/wav', mp3:'audio/mpeg', flac:'audio/flac'
            };
            const selectedKind = kind === 'file' ? (extension === 'pdf' ? 'pdf' : 'voice') : kind;
            const limit = {pdf:10, photo:8, voice:5}[selectedKind];
            if (!file.size || file.size > limit * 1024 ** 2) {
                setStatus('Файл пуст или больше '+limit+' МБ.');
                return;
            }
            if (selectedKind !== 'pdf' && !confirmMedia()) return;
            processFile(selectedKind, file, types[extension] || file.type);
        });
        return [iconButton(kind === 'photo' ? 'photo' : 'file', label, () => input.click(), 'tool', true), input];
    }

    function release(session) {
        clearTimeout(session.timer);
        session.stopAnalysis?.();
        session.stopAnalysis = null;
        if (session.monitor && session.monitor.state !== 'closed') {
            session.monitor.close().catch(() => {});
        }
        session.stream?.getTracks().forEach(track => track.stop());
    }

    function finishRecording(session) {
        if (recording !== session || session.recorder?.state !== 'recording') return;
        session.recorder.stop();
        release(session);
        updateControls();
    }

    const mic = iconButton('mic', 'Голос', async () => {
        if (recording?.recorder?.state === 'recording') {
            finishRecording(recording);
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
            setStatus('Запись недоступна в этом браузере. Можно загрузить аудиофайл.');
            return;
        }
        if (!confirmMedia()) return;
        const session = {chunks:[], monitor:openVoiceMonitor()};
        failedVoice = null;
        recording = session;
        updateControls();
        setStatus('Разрешите доступ к микрофону.');
        try {
            session.stream = await navigator.mediaDevices.getUserMedia({
                audio:{channelCount:1, echoCancellation:true, noiseSuppression:true, autoGainControl:true}
            });
            if (recording !== session) {
                release(session);
                return;
            }
            const formats = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/webm'];
            const mimeType = formats.find(type => MediaRecorder.isTypeSupported(type));
            const options = {audioBitsPerSecond:64000, ...(mimeType ? {mimeType} : {})};
            const recorder = new MediaRecorder(session.stream, options);
            session.recorder = recorder;
            recorder.addEventListener('dataavailable', event => {
                if (event.data.size) session.chunks.push(event.data);
            });
            recorder.addEventListener('error', () => {
                if (recording === session) cancelRecording('Не удалось записать звук.');
            });
            recorder.addEventListener('stop', () => {
                release(session);
                if (recording !== session) return;
                recording = null;
                if (session.emptySilence) {
                    setStatus('Речь не обнаружена. Нажмите «Голос», чтобы начать заново.');
                    updateControls();
                    return;
                }
                const audio = new Blob(session.chunks, {type:session.chunks[0]?.type || recorder.mimeType});
                processAudio(audio);
            });
            recorder.start();
            session.timer = setTimeout(() => finishRecording(session), VOICE_RECORDING_LIMIT_MS);
            if (session.monitor) {
                session.stopAnalysis = watchMicrophone(session.monitor, session.stream, spoke => {
                    session.emptySilence = !spoke;
                    finishRecording(session);
                });
            }
            setStatus('Идёт запись.');
            updateControls();
        } catch {
            if (recording === session) cancelRecording('Микрофон недоступен. Проверьте разрешение или загрузите аудиофайл.');
        }
    }, 'tool', true);

    function processAudio(audio) {
        recording = null;
        if (!audio.size || audio.size > 5 * 1024 ** 2) {
            setStatus('Запись пуста или больше 5 МБ.');
            updateControls();
            return;
        }
        processFile('voice', audio, audio.type.split(';')[0]);
    }

    function cancelRecording(message = '') {
        const session = recording;
        recording = null;
        if (session?.recorder?.state === 'recording') session.recorder.stop();
        if (session) release(session);
        setStatus(message);
        updateControls();
    }

    const cancelVoice = btn('Отменить запись', () => cancelRecording('Запись отменена.'));
    const [file, fileInput] = fileButton('PDF / аудио', 'file', '.pdf,.webm,.mp4,.m4a,.ogg,.wav,.mp3,.flac');
    const [photo, photoInput] = fileButton('Фото', 'photo', '.jpg,.jpeg,.png,.webp');
    function updateControls() {
        textarea.readOnly = sendPending;
        const isRecording = recording?.recorder?.state === 'recording';
        const locked = processing || sendPending || !!recording;
        file.disabled = photo.disabled = retry.disabled = locked;
        send.disabled = locked || !textarea.value.trim();
        retry.hidden = !failedVoice;
        mic.classList.toggle('is-recording', !!isRecording);
        mic.disabled = processing || sendPending || (!!recording && !isRecording);
        const micLabel = isRecording ? 'Стоп и расшифровать' : 'Голос';
        mic.setAttribute('aria-label', micLabel);
        mic.title = micLabel;
        mic.querySelector('span').textContent = micLabel;
        voice?.setMic(!!recording, !!isRecording);
        cancelVoice.hidden = !recording;
    }
    function dispose() {
        lifetime.abort();
        if (recording) cancelRecording();
    }
    updateControls();

    const tools = chat.kind === 'project' ? null : el('div', {class:'attachment-tools'},
        file, fileInput, mic, cancelVoice, photo, photoInput);
    return {textarea, send, tools, status, retry, review:reviewPanel, dispose, addAnswer(text) {
        if (sendPending || processing || recording || textarea.readOnly) return false;
        const draft = [textarea.value.trim(),text].filter(Boolean).join('\n\n');
        if (draft.length > textarea.maxLength) {
            setStatus('Сократите черновик, чтобы добавить уточнение.');
            return false;
        }
        textarea.value = draft;
        textarea.dispatchEvent(new Event('input'));
        textarea.focus();
        return true;
    }, prefill(text) {
        if (!textarea.value.trim() && !textarea.readOnly) {
            textarea.value = text;
            textarea.dispatchEvent(new Event('input'));
        }
        textarea.focus();
        textarea.setSelectionRange(textarea.value.length, textarea.value.length);
    }};
}

function followUpCard(followUp, addAnswer) {
    const custom = el('input',{type:'text',required:'',maxlength:'2000'});
    const customForm = el('form',{class:'manualform'},
        el('label',{class:'field'},'Ваш ответ',custom),el('button',{type:'submit'},'Добавить ответ'));
    const other = el('details',{class:'follow-up-custom'},el('summary',{},'Свой вариант'),customForm);
    const card = el('fieldset',{class:'follow-up'},el('legend',{},followUp.question),
        ...followUp.options.map(option => btn(option,() => choose(option))),other);
    customForm.addEventListener('submit',event => {
        event.preventDefault();
        if (custom.value.trim()) choose(custom.value.trim());
    });
    function choose(answer) {
        if (!addAnswer('Уточнение: '+followUp.question+'\nОтвет: '+answer)) return;
        card.disabled = true;
        other.open = false;
        card.append(el('small',{role:'status'},'Ответ добавлен в черновик сообщения.'));
    }
    return card;
}

function termsPanel(chatId) {
    const endpoint = '/chats/'+chatId+'/terms';
    const node = panel('Условия сделки',txt('Загружаем условия…'));
    let last = '';
    let sequence = 0;
    async function refresh(force = false) {
        const request = ++sequence;
        const state = await api(endpoint);
        if (!node.isConnected || request !== sequence) return;
        const current = state.versions[0];
        const serialized = JSON.stringify(state);
        if (!force && (serialized === last || node.querySelector('[data-terms-editor][open]'))) return;
        last = serialized;
        const status = el('div',{role:'status'});
        const buttons = el('div',{class:'row'});
        const details = current ? termsVersion(current, true) : txt('Предложите первую версию условий.');
        const editable = ['negotiation','agreed'].includes(state.status);
        if (editable && current && !current.approvals[state.viewer]) {
            const approve = btn('Подтвердить версию '+current.version,wrap(async () => {
                approve.disabled = true;
                try {
                    await api(endpoint+'/'+current.version+'/approve','POST');
                    await refresh(true);
                } finally { approve.disabled = false; }
            }), 'primary');
            buttons.append(approve);
        }
        let editor = null;
        if (editable) {
            editor = editDetails(current ? 'Предложить новую версию' : 'Предложить условия',
                current?.terms || {}, DEAL_FIELDS, async terms => {
                    await api(endpoint,'POST',{base_version:state.current_version,terms});
                    await refresh(true);
                });
            editor.setAttribute('data-terms-editor','');
            editor.addEventListener('toggle',() => {
                if (!editor.open && editor.isConnected) refresh().catch(showError);
            });
        }
        const history = state.versions.length > 1 ? el('details',{},el('summary',{},'История условий'),
            ...state.versions.slice(1).map(version => termsVersion(version))) : null;
        status.textContent = current?.approvals.customer && current?.approvals.provider ? 'Условия согласованы обеими сторонами' :
            current ? 'Ожидает подтверждения обеих сторон' : '';
        node.replaceChildren(...el('div',{},el('b',{},'Условия сделки'), status, details, buttons, editor, history).childNodes);
    }
    return {node,refresh};
}

function termsVersion(version, expanded = false) {
    const who = {customer:'Заказчик',provider:'Исполнитель'};
    return el('details',expanded ? {class:'panel',open:''} : {class:'panel'},el('summary',{},'Версия '+version.version+' · предложил '+who[version.author].toLowerCase()),
        ...Object.entries(version.approvals).map(([role,approved]) =>
            txt(who[role]+': '+(approved ? 'подтвердил' : 'ожидает подтверждения'))),
        readable(version.terms,DEAL_FIELDS));
}

function pilotPanel(chatId) {
    const endpoint = '/chats/'+chatId+'/pilot';
    const node = panel('Пилот',txt('Загружаем состояние…'));
    let last = '';
    let sequence = 0;
    async function refresh(force = false) {
        const request = ++sequence;
        const state = await api(endpoint);
        if (!node.isConnected || request !== sequence) return;
        const serialized = JSON.stringify(state);
        if (!force && (serialized === last || node.querySelector('[data-pilot-editor][open]'))) return;
        last = serialized;
        const pilot = state.pilot;
        const customer = state.viewer === 'customer';
        const post = async (action,body) => {
            await api(endpoint+'/'+action,'POST',body);
            await refresh(true);
        };
        if (!pilot) {
            node.replaceChildren(el('b',{},'Пилот'), state.deal_status !== 'agreed' ?
                txt('Пилот доступен после подтверждения условий обеими сторонами.') : customer ?
                btn('Запустить пилот по версии '+state.terms_version,wrap(async () => {
                    await post('start',{terms_version:state.terms_version});
                }), 'primary') : txt('Ожидает запуска заказчиком.'));
            return;
        }
        const statuses = {in_progress:'В работе',review:'На приёмке',accepted:'Принят',rejected:'Отклонён',cancelled:'Отменён'};
        const current = pilot.submissions[0];
        const working = pilot.status === 'in_progress';
        const reviewing = pilot.status === 'review';
        node.replaceChildren(el('header',{class:'pilot-panel-heading'},
            el('h2',{},pilot.talent ? 'Пилот · Talent Track' : 'Пилот'),
            el('p',{class:'report-meta'},statuses[pilot.status]+' · условия версии '+pilot.terms_version),
            el('p',{},'Срок сдачи: '+new Date(pilot.due_at).toLocaleString('ru-RU'))));
        if (working && pilot.overdue) node.append(txt('Срок сдачи истёк.'));
        if (current) node.append(pilotSubmissionCard(current,pilot.terms.metrics));
        if (working && !pilot.overdue && !customer) node.append(pilotSubmissionEditor(pilot,post));
        if (reviewing && customer && current) node.append(pilotReviewEditor(current,post));
        if (working || reviewing) node.append(btn('Отменить пилот',wrap(async () => {
            if (window.confirm('Завершить пилот без приёмки?')) await post('cancel');
        })));
        if (pilot.submissions.length > 1) node.append(el('details',{},el('summary',{},'История сдачи'),
            ...pilot.submissions.slice(1).map(submission => pilotSubmissionCard(submission,pilot.terms.metrics))));
        for (const editor of node.querySelectorAll('[data-pilot-editor]')) {
            editor.addEventListener('toggle',() => {
                if (!editor.open && editor.isConnected) refresh().catch(showError);
            });
        }
    }
    return {node,refresh};
}

function pilotSubmissionEditor(pilot,post) {
    const current = pilot.submissions[0];
    const form = el('form',{class:'manualform'});
    const summary = recordFields(form,[['summary','Что выполнено',1000]],{});
    const readers = pilot.terms.metrics.map((metric,index) => {
        const fieldset = el('fieldset',{class:'panel'},el('legend',{},metric.name),
            txt('Цель: '+labels[metric.operator]+' '+metric.target+' '+metric.unit),
            txt('Метод: '+metric.method+' · источник: '+metric.source));
        const read = recordFields(fieldset,[
            ['measured_value','Полученное значение','decimal'],
            ['basis','Основание измерения',[null,'measured','simulated']],['evidence','Доказательство или описание проверки',1000]
        ],{});
        const file = el('input',{type:'file',accept:'.pdf,.txt,application/pdf,text/plain'});
        fieldset.append(el('label',{class:'field'},'Файл доказательства (TXT или PDF, до 2 МиБ)',file));
        form.append(fieldset);
        return {file,read:() => ({metric_index:index,...read()})};
    });
    const fileConsent = el('input',{type:'checkbox'});
    form.append(el('label',{class:'checkfield'},fileConsent,'Прикреплённые файлы содержат только синтетические данные.'));
    attachPilotSubmit(form,'Отправить на приёмку',async () => {
        const files = readers.map(reader => reader.file.files[0]);
        const chosen = files.filter(Boolean);
        if (chosen.length && !fileConsent.checked) throw Error('Подтвердите, что во вложениях только синтетические данные.');
        if (chosen.reduce((total,file) => total+file.size,0)>5*1024*1024) throw Error('На одну сдачу можно приложить до 5 МиБ.');
        const measurements = await Promise.all(readers.map(async (reader,index) => {
            const result = reader.read();
            const file = files[index];
            if (!file) return result;
            const extension = file.name.split('.').at(-1).toLowerCase();
            if (!['pdf','txt'].includes(extension) || file.size>2*1024*1024 || !file.size)
                throw Error('Выберите непустой TXT или PDF размером до 2 МиБ.');
            return {...result,attachment:{
                name:file.name,media_type:extension === 'pdf' ? 'application/pdf' : 'text/plain',
                file_base64:await evidenceFileData(file),synthetic_ack:true,
            }};
        }));
        await post('submit',{base_revision:current?.revision ?? 0,...summary(),measurements});
    });
    return el('details',{class:'panel','data-pilot-editor':''},el('summary',{},'Сдать результат'),form);
}

function pilotReviewEditor(submission,post) {
    const form = el('form',{class:'manualform'});
    const decisions = submission.eligible_for_acceptance ? [null,'accept','changes','reject'] : [null,'changes','reject'];
    const read = recordFields(form,[
        ['decision','Решение',decisions],['comment','Комментарий к решению',1000],
        ['evidence_reviewed','Я проверил доказательства по согласованному методу','bool']
    ],{});
    attachPilotSubmit(form,'Сохранить решение',() => post('review',{submission_id:submission.id,...read()}));
    return el('details',{class:'panel','data-pilot-editor':''},el('summary',{},'Проверить и принять решение'),form);
}

function attachPilotSubmit(form,label,save) {
    const submit = el('button',{type:'submit',class:'primary'},label);
    form.append(submit);
    form.addEventListener('submit',async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        try { await save(); } catch (error) { showError(error); }
        finally { submit.disabled = false; }
    });
}

function pilotSubmissionCard(submission,metrics) {
    const review = submission.review;
    const decisions = {accept:'Принято',changes:'На доработку',reject:'Отклонено'};
    const comparisons = {gte:'≥',lte:'≤',eq:'='};
    return el('article',{class:'report-card pilot-report'},
        reportHeading('pilot','Результаты пилота','Сдача '+submission.revision,'h3'),
        el('p',{class:'report-lead'},submission.summary),
        el('div',{class:'pilot-results'},...submission.results.map(result => {
            const metric = metrics[result.metric_index];
            const attachment = submission.attachments?.find(file => file.metric_index === result.metric_index);
            return el('section',{class:'pilot-metric'},
                el('h4',{},metric.name),
                el('dl',{class:'pilot-values'},
                    el('div',{},el('dt',{},'Результат'),el('dd',{},result.measured_value+' '+metric.unit)),
                    el('div',{},el('dt',{},'Цель'),el('dd',{},comparisons[metric.operator]+' '+metric.target+' '+metric.unit))),
                el('p',{class:'report-meta'},labels[result.basis]),
                el('strong',{class:'pilot-comparison'},result.passed ? 'Условие выполнено' : 'Условие не выполнено'),
                el('p',{class:'pilot-evidence'},result.evidence),
                attachment ? el('a',{href:attachment.url},'Скачать доказательство: '+attachment.name) : null);
        })),
        review ? el('div',{class:'pilot-decision'},
            el('strong',{},decisions[review.decision]), review.comment ? txt(review.comment) : null) : null);
}

function xpPanel(history) {
    const names = {pilot_accepted:'Принятый пилот',kpi_confirmed:'Подтверждённые KPI'};
    const breakdown = Object.entries(names).map(([kind,label]) => {
        const points = history.events.filter(event => event.kind === kind).reduce((sum,event) => sum + event.points,0);
        return el('div',{class:'profile-xp-row'},el('span',{},label),el('strong',{},points+' XP'),
            el('progress',{max:Math.max(history.total,1),value:points,'aria-label':label}));
    });
    return el('section',{class:'panel profile-xp'},el('h2',{},'Опыт'),el('strong',{class:'profile-xp-total'},history.total+' XP'),
        history.events.length ? el('div',{class:'entry-list'},...breakdown) : txt('Начисления появятся после приёмки пилота.'),
        history.events.length ? el('details',{},el('summary',{},'История начислений'),
            ...history.events.map(event => txt('+'+event.points+' XP · '+(names[event.kind] || event.kind)))) : null);
}

function projectBrief(chatId) {
    const endpoint = '/chats/'+chatId+'/brief';
    const node = el('section',{class:'report-card project-brief'});
    let previous;
    async function refresh() {
        const brief = await api(endpoint);
        const serialized = JSON.stringify(brief);
        if (previous === serialized) return;
        previous = serialized;
        const passport = el('details',{},el('summary',{},'ТЗ · версия '+brief.version),
            readable(brief.passport, PASSPORT_FIELDS));
        const diagnostic = brief.diagnostic?.length ? el('details',{},
            el('summary',{},'Диагностика заказчика · '+brief.diagnostic.length+' сообщ.'),
            el('div',{class:'diagnostic-transcript'},...brief.diagnostic.map(message =>
                el('article',{},el('b',{},message.role === 'user' ? 'Заказчик' : 'BizAI'),el('p',{},message.text))))) : null;
        const share = brief.diagnostic == null && me.role === 'customer' ? btn('Открыть доступ к диагностике',wrap(async () => {
            if (!window.confirm(diagnosticConsent)) return;
            await api(endpoint+'/diagnostic','POST');
            await refresh();
        })) : null;
        const demo = brief.sandbox_url ? el('a',{class:'demo-link',href:brief.sandbox_url,target:'_blank',rel:'noopener'},
            'Открыть демо в песочнице') : brief.can_create_sandbox ? [
                sandboxButton('Подготовить демо по заявкам',brief.project_id,brief.version,{template:'acquisition_v1'}),
                sandboxButton('Подготовить демо накладных',brief.project_id,brief.version),
            ] : txt('Демо появится здесь после выдачи доступа заказчиком.');
        const giveAccess = brief.sandbox_grant ? btn('Открыть доступ к демо',wrap(async () => {
            if (!window.confirm('Открыть исполнителю доступ к песочнице на 24 часа? Проверьте, что загруженные данные подходят для демонстрации.')) return;
            const grant = brief.sandbox_grant;
            await api('/sandboxes/'+grant.id+'/grants','POST',{provider_id:grant.provider_id,hours:24});
            await refresh();
        })) : null;
        node.replaceChildren(reportHeading('passport','Материалы проекта'),passport,
            diagnostic || share || txt('Диагностика пока недоступна.'),el('div',{class:'row'},demo,giveAccess));
    }
    return {node,refresh};
}

const diagnosticConsent = 'Поделиться с этим исполнителем текстом диагностики заказчика и ответами BizAI? Переписка сохранится в общем чате. Проверьте, что в тексте нет конфиденциальных данных.';

function projectCard(project, context, editor, signal) {
    const endpoint = '/projects/'+project.id;
    const draft = project.status === 'draft';
    const details = el('details', {}, el('summary', {}, 'Все поля паспорта'),
        readable(project.passport, PASSPORT_FIELDS), draftSources(context, PASSPORT_FIELDS));
    const highlights = [['pain','Проблема'], ['goal','Цель']]
        .filter(([key]) => project.passport?.[key]);
    const lead = highlights.length ? el('dl',{class:'passport-highlights'},...highlights.map(([key,label]) =>
        el('div',{},el('dt',{},label),el('dd',{},project.passport[key])))) : null;
    const historyList = el('div', {class:'row'});
    const history = btn('История версий', wrap(async () => {
        const versions = await api(endpoint+'/versions');
        historyList.replaceChildren(...versions.map(version =>
            el('details', {}, el('summary', {}, 'Версия '+version.version), readable(version.passport, PASSPORT_FIELDS))));
        if (!versions.length) historyList.append(txt('Подтверждённых версий пока нет.'));
    }));
    const confirmationError = el('p',{class:'error',role:'alert'});
    confirmationError.hidden = true;
    const gaps = project.confirmation_gaps || [];
    const conflict = Object.keys(context.conflicts || {}).length > 0;
    const guidance = draft && (gaps.length || conflict) ? el('div',{class:'passport-guidance'},
        gaps.length ? txt('Для подтверждения осталось заполнить '+gaps.join(', ')+'.') : null,
        gaps.includes('компетенции') ? txt('Укажите, что исполнитель должен уметь. Например, работать с 1С или настраивать рекламу.') : null,
        conflict ? txt('Уточните расхождения и сохраните паспорт вручную.') : null) : null;
    const confirm = btn('Подтвердить задачу', async () => {
        confirm.disabled = true;
        confirmationError.hidden = true;
        try {
            await api(endpoint+'/confirm?version='+project.version, 'POST');
            await render({showProjectNext:true});
        } catch (error) {
            confirmationError.textContent = error.message;
            confirmationError.hidden = false;
        } finally {
            confirm.disabled = false;
        }
    }, 'primary');
    confirm.disabled = Boolean(gaps.length || conflict);
    const revise = btn('Начать новую редакцию', wrap(async () => {
        if (!window.confirm('Открыть черновик? Подбор снова станет доступен после подтверждения.')) return;
        await api(endpoint+'/revise', 'POST', {version:project.version});
        await render();
    }));
    const priority = el('select', {'aria-label':'Приоритет подбора'},
        ...Object.entries({balanced:'Баланс',price:'Цена',experience:'Опыт',speed:'Скорость'})
            .map(([value,label]) => el('option',{value},label)));
    const matchResults = el('div');
    matchResults.hidden = true;
    let updateCards;
    let loadingDeals = false;
    const dealPoll = draft ? null : setInterval(async () => {
        if (!matchResults.isConnected || !updateCards || loadingDeals) return;
        loadingDeals = true;
        try {
            const entries = await api('/deals');
            if (!signal.aborted) updateCards(entries);
        } catch { /* The next refresh retries. */ }
        finally { loadingDeals = false; }
    }, 4000);
    if (dealPoll != null) signal.addEventListener('abort',() => clearInterval(dealPoll),{once:true});
    const match = btn('Подобрать исполнителей', wrap(async () => {
        match.disabled = true;
        const selected = priority.value;
        try {
            const [result, entries] = await Promise.all([
                api(endpoint+'/matches','POST',{priority:selected,version:project.version}),api('/deals'),
            ]);
            const cards = result.top.map(candidate => matchCard(candidate, () => {
                if (!window.confirm(diagnosticConsent)) return;
                return api('/deals','POST',{project_id:project.id, provider_id:candidate.id,
                    version:result.project_version, priority:selected, share_diagnostic:true});
            }));
            updateCards = entries => {
                const byProvider = new Map(entries.filter(deal => deal.project_id === project.id)
                    .map(deal => [deal.provider_id,deal]));
                cards.forEach((card,index) => card.setDeal(byProvider.get(result.top[index].id)));
            };
            updateCards(entries);
            const view = el('section',{class:'report-card match-results'},reportHeading('matching','Подходящие исполнители','', 'h3'),
                cards.length ? el('div',{class:'match-grid'},...cards.map(card=>card.node)) :
                    txt('Нет исполнителей, прошедших обязательные условия.'),
                result.needs_clarification.length ? el('details',{},el('summary',{},'Нужно уточнить'),
                    el('div',{class:'match-grid'},...result.needs_clarification.map(candidate => matchCard(candidate).node))) : null,
                result.excluded ? txt('Исключено по обязательным условиям: '+result.excluded) : null,
                result.registry_candidates.length ? panel('Упоминания в региональном реестре',
                    txt('Карточки из источников. Условия работы, доступность и цены неизвестны.'),
                    ...result.registry_candidates.map(registryCard)) : null);
            matchResults.replaceChildren(view);
            matchResults.hidden = false;
            matchResults.scrollIntoView({block:'nearest'});
        } finally {
            match.disabled = false;
        }
    }), 'primary');
    match.setAttribute('data-project-next','');
    return el('section',{class:'report-card passport-report'},
        reportHeading('passport','Паспорт задачи',(draft ? 'Черновик' : 'Подтверждён')+' · версия '+project.version),
        lead, details, guidance, editor, confirmationError,
        el('div', {class:'row'}, draft ? confirm : [priority, match, revise], history), historyList,
        matchResults,
        draft ? null : publicationControls(project), draft ? null : invoicePilotControls(project,context));
}

function invoicePilotControls(project, context) {
    const suggestion = context.prototype_suggestion;
    const config = suggestion?.project_version === project.version ? suggestion.config : null;
    return panel('AI Pilot',config ? txt('Предложение AI: '+config.title) : null,
        el('div',{class:'row'},
            sandboxButton('Песочница накладных',project.id,project.version,config || {template:'text_invoice_v1'}),
            sandboxButton('Демо по заявкам',project.id,project.version,{template:'acquisition_v1'})));
}

function sandboxButton(label,projectId,version,config) {
    const create = btn(label,wrap(async () => {
        create.disabled = true;
        try {
            const result = await api('/projects/'+projectId+'/sandbox','POST',{
                project_version:version,...(config ? {config} : {})
            });
            location.assign(result.url);
        } finally { create.disabled = false; }
    }));
    return create;
}

function sharedTask(card) {
    return [
        card.summary ? txt(card.summary) : null,
        card.industry ? txt('Отрасль: '+card.industry) : null,
        card.skills?.length ? txt('Навыки: '+card.skills.join(', ')) : null,
        txt('Бюджет пилота: '+(card.budget_rub == null ? 'не указан' : card.budget_rub+' ₽')),
        txt('Срок: '+(card.deadline_days == null ? 'не указан' : card.deadline_days+' дн.'))
    ];
}

function publicationControls(project) {
    const endpoint = '/projects/'+project.id;
    if (project.publication) {
        const card = project.publication;
        return panel('Задача опубликована', el('b',{},card.title), ...sharedTask(card),
            btn('Снять с публикации',wrap(async () => {
                if (!window.confirm('Снять задачу и отменить ожидающие отклики?')) return;
                await api(endpoint+'/unpublish','POST',{version:card.version,publication_id:card.publication_id});
                await render();
            })));
    }
    const title = el('input',{required:'',maxlength:'120'});
    const summary = el('textarea',{required:'',maxlength:'1200'});
    const submit = el('button',{type:'submit',class:'primary'},'Опубликовать задачу');
    const form = el('form',{class:'manualform'},
        el('label',{class:'field'},'Название для исполнителей',title),
        el('label',{class:'field'},'Краткое описание для исполнителей',summary),
        submit);
    form.addEventListener('submit',async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        try {
            await api(endpoint+'/publish','POST',{title:title.value,summary:summary.value,version:project.version});
            await render();
        } catch (error) { showError(error); }
        finally { submit.disabled = false; }
    });
    return el('details',{class:'panel'},el('summary',{},'Опубликовать для исполнителей'),
        txt('В ленте появятся название, описание и указанные ниже поля. Используйте синтетические данные.'),
        ...sharedTask(project.passport), form);
}

function opportunitiesPanel() {
    const output = el('div',{class:'opportunity-grid'});
    const status = el('p',{class:'opportunities-status',role:'status'});
    const count = el('span',{class:'opportunities-count',hidden:''});
    const load = btn('Обновить',() => refreshTasks(),'opportunities-refresh');
    async function refreshTasks() {
        load.disabled = true;
        status.textContent = 'Загружаем задачи…';
        try {
            const cards = await api('/opportunities');
            output.replaceChildren(...cards.map(opportunityCard));
            count.textContent = cards.length;
            count.hidden = !cards.length;
            status.textContent = cards.length ? '' : 'Подходящих опубликованных задач пока нет.';
        } catch (error) {
            status.textContent = error.message;
        } finally { load.disabled = false; }
    }
    refreshTasks();
    return el('section',{class:'opportunities',id:'profile-orders'},el('div',{class:'opportunities-header'},
        el('div',{class:'opportunities-title'},el('h2',{},'Подходящие заказы'),count),load),status,output);
}

function initialsAvatar(name) {
    return el('span',{class:'match-avatar','aria-hidden':'true'},
        name.trim().split(/\s+/).slice(0,2).map(word=>word[0] || '').join('').toUpperCase() || '•');
}

function matchRange(low, high) {
    return el('div',{class:'match-chart'},
        el('div',{class:'match-score'},el('span',{},'Соответствие'),el('strong',{},low+'–'+high+' / 100')),
        el('div',{class:'match-range','aria-hidden':'true'},el('progress',{max:100,value:high}),el('progress',{max:100,value:low})));
}

function opportunityCard(card) {
    const labels = {applied:'Отклик отправлен',invited:'Получено приглашение',negotiation:'Общий чат открыт'};
    const actions = el('div',{class:'match-actions','aria-live':'polite'});
    const state = card.engagement;
    const related = deals.find(deal => deal.project_id === card.project_id && deal.status === state);
    if (related?.chat_id) actions.append(btn('Открыть чат',wrap(() => openChat(related.chat_id)), 'primary'));
    else if (state === 'invited') actions.append(el('a',{class:'match-status',href:'#profile-invitations'},labels.invited));
    else if (state) actions.append(el('span',{class:'match-status'},labels[state] || 'Заказ в работе'));
    else if (!card.unknown.length) {
        const apply = btn('Откликнуться',wrap(async () => {
            apply.disabled = true;
            try {
                await api('/opportunities/'+card.project_id+'/apply','POST',
                    {version:card.version,publication_id:card.publication_id});
                actions.replaceChildren(el('span',{class:'match-status'},labels.applied));
                await refresh();
            } finally { apply.disabled = false; }
        }), 'primary');
        actions.append(apply);
    }
    const money = card.budget_rub === 0 ? 'Бесплатный пилот' : card.budget_rub == null ? 'Не указан' :
        new Intl.NumberFormat('ru-RU').format(card.budget_rub)+' ₽';
    return el('article',{class:'match-card opportunity-card'},
        el('div',{class:'match-heading'},initialsAvatar(card.industry || card.title),el('div',{},
            card.industry ? el('small',{},card.industry) : null,el('h3',{},card.title))),
        card.summary ? el('p',{class:'opportunity-summary'},card.summary) : null,
        el('dl',{class:'match-facts'},
            el('div',{class:'opportunity-budget'},el('dt',{},'Бюджет пилота'),el('dd',{},money)),
            el('div',{},el('dt',{},'Срок'),el('dd',{},card.deadline_days == null ? 'Не указан' : card.deadline_days+' дн.'))),
        card.skills?.length ? el('ul',{class:'profile-chips','aria-label':'Требуемые навыки'},
            ...card.skills.map(skill=>el('li',{},skill))) : null,
        el('footer',{class:'opportunity-footer'},matchRange(card.score,card.score_max),
            card.unknown.length ? el('details',{},el('summary',{},'Что уточнить'),
                el('ul',{},...card.unknown.map(item=>el('li',{},item)))) : null,
            actions));
}

function isIncomingDeal(deal) {
    return deal.status === 'invited' && deal.provider_id === me.id && me.role === 'provider' ||
        deal.status === 'applied' && deal.customer_id === me.id && me.role === 'customer';
}

function dealCard(deal) {
    const incoming = isIncomingDeal(deal);
    const pending = ['invited','applied'].includes(deal.status);
    const application = deal.status === 'applied' || !!deal.terms.publication;
    const sender = application ? deal.provider_id : deal.customer_id;
    const task = deal.terms.publication || deal.terms.passport || {};
    const direction = (sender === me.id ? 'Исходящий' : 'Входящий') + ' отклик';
    const kind = application ? direction : (sender === me.id ? 'Исходящее' : 'Входящее') + ' приглашение';
    const statuses = {negotiation:'Общий чат открыт',agreed:'Условия согласованы',
        in_progress:'Пилот в работе',review:'Пилот на проверке',accepted:'Пилот принят',
        rejected:'Пилот отклонён',cancelled:'Отменено',declined:'Отклонено'};
    const status = pending ? (incoming ? 'Ждёт вашего решения' : 'Ожидает ответа') :
        statuses[deal.status] || (deal.chat_id ? 'Общий чат открыт' : 'Завершено');
    const tone = incoming ? 'attention' : pending ? 'waiting' :
        ['declined','cancelled','rejected'].includes(deal.status) ? 'closed' : 'active';
    const name = deal.counterparty_name || (me.id === deal.customer_id ? deal.terms.provider_name : null);
    const title = task.title || (task.industry ? 'Задача · '+task.industry : 'Проект '+deal.project_id.slice(0,8));
    const description = task.summary || task.goal;
    const budget = task.budget_rub === 0 ? 'Бесплатный пилот' : task.budget_rub == null ? 'Не указан' :
        new Intl.NumberFormat('ru-RU').format(task.budget_rub)+' ₽';
    const consent = deal.terms.consent_id ? {consent_id:deal.terms.consent_id} : undefined;
    const actions = el('footer',{class:'deal-card-actions'});
    let responding = false;
    async function respond(action) {
        if (responding) return;
        responding = true;
        const buttons = [...actions.querySelectorAll('button')];
        buttons.forEach(button => {button.disabled = true;});
        try {
            const result = await api('/deals/'+deal.id+'/'+action,'POST',consent);
            await refresh();
            if (action === 'accept') await openChat(result.chat_id);
            else await render();
        } finally {
            responding = false;
            buttons.forEach(button => {button.disabled = false;});
        }
    }
    if (pending && incoming) actions.append(
        btn(application ? 'Принять отклик' : 'Принять приглашение',wrap(() => respond('accept')),'primary'),
        btn('Отклонить',wrap(() => respond('decline'))));
    if (pending && sender === me.id) actions.append(
        btn(application ? 'Отозвать отклик' : 'Отозвать приглашение',wrap(() => respond('cancel'))));
    if (deal.chat_id) actions.append(btn('Открыть чат',wrap(() => openChat(deal.chat_id)),'primary'));
    return el('article',{class:'deal-card','data-tone':tone},
        el('header',{class:'deal-card-top'},initialsAvatar(name || task.industry || title),
            el('div',{class:'deal-card-title'},el('small',{},kind),el('h3',{},title),
                name ? el('small',{},(me.id === deal.customer_id ? 'Исполнитель · ' : 'Заказчик · ')+name) : null),
            el('span',{class:'deal-badge'},status)),
        description ? el('details',{class:'deal-description'},el('summary',{},'Описание задачи'),txt(description)) : null,
        el('dl',{class:'deal-facts'},
            el('div',{},el('dt',{},'Бюджет пилота'),el('dd',{},budget)),
            el('div',{},el('dt',{},'Срок'),el('dd',{},task.deadline_days == null ? 'Не указан' : task.deadline_days+' дн.')),
            task.title && task.industry ? el('div',{},el('dt',{},'Отрасль'),el('dd',{},task.industry)) : null),
        task.skills?.length ? el('ul',{class:'profile-chips','aria-label':'Требуемые навыки'},
            ...task.skills.map(skill=>el('li',{},skill))) : null,
        actions);
}

function matchCard(candidate, invite) {
    const criteria = {T:'Компетенции',D:'Отрасль',E:'Проверенные кейсы',R:'Репутация',
        C:'Полнота условий',B:'Цена пилота',A:'Срок завершения'};
    const explanation = el('details',{},el('summary',{},'Критерии подбора'),
        ...Object.entries(candidate.criteria).map(([key,value]) => el('div',{class:'match-metric'},
            el('span',{},criteria[key]),value == null ? el('small',{},'Нет данных') :
                el('meter',{min:0,max:100,value,'aria-label':criteria[key]},Math.round(value)+'/100'))),
        ...Object.entries(candidate.filters).map(([key,value]) =>
            txt(key+': '+({pass:'соответствует по заявленным данным',unknown:'нужно уточнить',fail:'не соответствует'}[value]))));
    const days = value => value == null ? 'неизвестно' : value+' дн.';
    const price = value => value == null ? 'Не указана' : new Intl.NumberFormat('ru-RU').format(value)+' ₽';
    const actions = el('div',{class:'match-actions','aria-live':'polite'});
    let activeDeal, busy = false;
    function renderActions() {
        const status = activeDeal?.status;
        const label = {invited:'Приглашение отправлено',applied:'Получен отклик',declined:'Приглашение отклонено',cancelled:'Приглашение отозвано'};
        if (activeDeal?.chat_id) {
            actions.replaceChildren(btn('Открыть общий чат',wrap(async () => {
                await refresh();
                await openChat(activeDeal.chat_id);
            }),'primary'));
            return;
        }
        const action = invite && !['invited','applied'].includes(status) ? btn('Пригласить',wrap(async () => {
            if (busy) return;
            busy = true;
            action.disabled = true;
            try {
                const deal = await invite();
                if (deal) setDeal(deal);
            } finally { busy = false; action.disabled = false; }
        }),'primary') : null;
        if (action) action.disabled = busy;
        actions.replaceChildren(...[
            label[status] ? el('span',{class:'match-status'},label[status]) : null,
            action,
        ].filter(Boolean));
    }
    function setDeal(deal) {
        if (activeDeal?.status === deal?.status && activeDeal?.chat_id === deal?.chat_id) return;
        activeDeal = deal;
        renderActions();
    }
    const node = el('article',{class:'match-card'},
        el('div',{class:'match-heading'},initialsAvatar(candidate.name),
            el('h3',{},candidate.name)),
        matchRange(candidate.score,candidate.score_max),
        el('dl',{class:'match-facts'},
            el('div',{},el('dt',{},'Пилот от'),el('dd',{},price(candidate.price_min_rub))),
            el('div',{},el('dt',{},'Старт через'),el('dd',{},days(candidate.available_days)))),
        candidate.unknown.length ? txt('Уточнить: '+candidate.unknown.join(', ')) : null,
        Object.keys(candidate.evidence_levels || {}).length
            ? txt('Проверено экспертом: '+Object.entries(candidate.evidence_levels).map(([skill,level]) => skill+' · E'+level).join(', ')) : null,
        candidate.pilot_outcomes && (candidate.pilot_outcomes.accepted || candidate.pilot_outcomes.rejected)
            ? txt('Пилоты: принято '+candidate.pilot_outcomes.accepted+', отклонено '+candidate.pilot_outcomes.rejected) : null,
        explanation, actions);
    renderActions();
    return {node,setDeal};
}

function registryCard(card) {
    return el('details',{class:'panel'},el('summary',{},card.name+' · '+card.id),
        card.region ? txt(card.region) : null, card.specialization ? txt(card.specialization) : null,
        card.description ? txt(card.description) : null, card.services ? txt(card.services) : null,
        card.mentioned_topics.length ? txt('Упоминания: '+card.mentioned_topics.join(', ')) : null,
        card.source_files.length ? txt('Файлы источников: '+card.source_files.join(', ')) : null,
        el('ul',{},...card.sources.map((url,index) =>
            el('li',{},el('a',{href:url,target:'_blank',rel:'noopener noreferrer'},'Открыть источник '+(index+1))))));
}

function registrySearch() {
    const input = el('input',{type:'search',maxlength:'120',placeholder:'Название, ИНН или технология'});
    const form = el('form',{class:'manualform'},el('label',{class:'field'},'Поиск по реестру',input),
        el('button',{type:'submit'},'Найти'));
    const output = el('div',{class:'entry-list'});
    async function load(query,offset) {
        const result = await api('/registry?q='+encodeURIComponent(query)+'&offset='+offset);
        output.replaceChildren(txt('Найдено исходных записей: '+result.total),...result.items.map(registryCard));
        if (offset > 0) output.append(btn('Назад',wrap(() => load(query,offset-20))));
        if (offset+result.items.length < result.total) output.append(btn('Дальше',wrap(() => load(query,offset+20))));
    }
    form.addEventListener('submit',async event => {
        event.preventDefault();
        try { await load(input.value,0); } catch (error) { showError(error); }
    });
    return el('details',{class:'panel'},el('summary',{},'Региональный реестр'),
        txt('Публичные записи для изучения. Согласие на работу и коммерческие условия неизвестны.'),form,output);
}

function draftSources(context, fields) {
    const sourceLabels = {manual:'Введено пользователем', ai_draft:'Черновик AI', legacy:'Источник неизвестен'};
    const sources = context.field_sources || {};
    const conflicts = context.conflicts || {};
    const details = el('details', {}, el('summary', {}, 'Источники полей'));
    const list = el('ul');
    for (const [field, label] of fields) {
        if (sources[field]) list.append(el('li', {}, label+' — '+(sourceLabels[sources[field]] || sourceLabels.legacy)));
    }
    details.append(list.children.length ? list : txt('Источники ещё не записаны.'));
    const disputed = fields.filter(([field]) => Object.hasOwn(conflicts, field));
    if (!disputed.length) return details;
    return [
        details,
        panel('Требуется уточнение',
            txt('Проверьте предложения AI и сохраните нужные значения в ручной форме.'),
            ...disputed.map(([field, label]) => {
                const value = conflicts[field];
                return el('div', {}, txt(label+' — предложение AI'),
                    value == null || value === '' || Array.isArray(value) && !value.length
                        ? txt('Очистить поле') : displayValue(value, fields.find(([key]) => key === field)?.[2]));
            }))
    ];
}
function displayValue(value, kind) {
    if (kind?.fields) return el('div', {class:'entry-list'}, value.map(entry =>
        el('div', {class:'panel'}, readable(entry,kind.fields))));
    if (Array.isArray(value)) return value.join(' · ');
    if (typeof value === 'boolean') return value ? 'Да' : 'Нет';
    return typeof value === 'string' && Object.hasOwn(labels,value) ? labels[value] : String(value);
}

function readable(data, fields) {
    const items = fields.filter(([key]) => data?.[key] != null && data[key] !== '' &&
        (!Array.isArray(data[key]) || data[key].length));
    return items.length ? el('dl',{class:'facts'}, ...items.flatMap(([key,label,kind]) => [
        el('dt',{},label.replace(/ [(]по.*[)]$/,'')), el('dd',{},displayValue(data[key],kind))
    ])) : txt('Пока нет данных.');
}

function recordFields(container, fields, data) {
    const entries = fields.map(([key,label,kind], index) => {
        if (kind?.fields) return [key, recordList(container,label,kind,data[key] || [])];
        const node = Array.isArray(kind) ? el('select', {}, ...kind.map(option =>
            el('option',{value:option ?? ''},option == null ? 'Не указано' : labels[option] || option))) :
            kind === 'list' ? el('textarea',{rows:'2'}) : el('input', {
                type:kind === 'bool' ? 'checkbox' : ['number','decimal'].includes(kind) ? 'number' : 'text',
                ...(kind === 'number' ? {min:'0',step:'1'} : kind === 'decimal' ? {step:'any'} :
                    {maxlength:String(typeof kind === 'number' ? kind : 4000)})
            });
        if (kind === 'bool') node.checked = Boolean(data[key]);
        else node.value = kind === 'list' ? (data[key] || []).join('\n') :
            data[key] ?? (Array.isArray(kind) ? kind[0] ?? '' : '');
        if (container.tagName === 'FIELDSET' && index === 0) node.required = true;
        container.append(el('label',{class:kind === 'bool' ? 'checkfield' : 'field'},label,node));
        return [key, () => {
            if (kind === 'bool') return node.checked;
            if (kind === 'list') return node.value.split('\n').map(line => line.trim()).filter(Boolean);
            const value = node.value.trim();
            if (value === '') return null;
            return ['number','decimal'].includes(kind) ? Number(value) : value;
        }];
    });
    return () => Object.fromEntries(entries.map(([key,read]) => [key,read()]));
}

function recordList(container, label, spec, initial) {
    const list = el('div',{class:'entry-list'});
    const rows = new Map();
    const add = btn('Добавить запись',() => append({}));
    function append(value) {
        const row = el('fieldset',{class:'panel'},el('legend',{},label));
        const read = recordFields(row,spec.fields,value);
        row.append(btn('Удалить запись',() => {
            rows.delete(row);
            row.remove();
            add.disabled = rows.size >= spec.max;
        }));
        rows.set(row,read);
        list.append(row);
        add.disabled = rows.size >= spec.max;
    }
    const section = el('details',{class:'panel'},el('summary',{},label),list,add);
    section.addEventListener('invalid', () => { section.open = true; }, true);
    for (const value of initial) append(value);
    container.append(section);
    return () => Array.from(rows.values(), read => read());
}

function editDetails(title,data,fields,save) {
    const form = el('form',{class:'manualform'});
    const read = recordFields(form,fields,data);
    const submit = el('button',{type:'submit',class:'primary'},'Сохранить');
    form.append(submit);
    form.addEventListener('submit',async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        try { await save(read()); } catch (error) { showError(error); }
        finally { submit.disabled = false; }
    });
    return el('details',{class:'panel'},el('summary',{},title),form);
}

function completenessCard(result) {
    if (!result) return null;
    const sections = {identity:'Команда и отрасли',competencies:'Компетенции',evidence:'Материалы',delivery:'Цена и сроки'};
    return el('section',{class:'profile-completeness'},
        el('div',{class:'match-score'},el('span',{},'Заполненность профиля'),
            el('strong',{},result.filled+' из '+result.total)),
        el('progress',{value:result.filled,max:result.total,'aria-label':'Заполненность профиля'}),
        el('ul',{class:'profile-checklist'},...Object.entries(sections).map(([name,label]) => {
            const filled = result.sections[name];
            return el('li',{class:filled ? 'complete' : ''},
                el('span',{'aria-hidden':'true'},filled ? '✓' : '○'),label,el('small',{},filled ? 'Заполнено' : 'Не заполнено'));
        })));
}
const EVIDENCE_KINDS = {portfolio:'Портфолио',demo:'Демонстрация',case:'Кейс с измеримым результатом'};

function evidenceCard(item,...actions) {
    const status = {pending:'На проверке',verified:'Проверено',rejected:'Отклонено'}[item.status];
    return panel(item.title,txt(item.skill+' · '+EVIDENCE_KINDS[item.kind]+' · '+status+(item.level ? ' E'+item.level : '')),
        txt(item.description), item.note ? txt('Решение эксперта: '+item.note) : null,
        el('a',{href:'/api/evidence/'+encodeURIComponent(item.id)+'/file'},'Скачать материал'), ...actions);
}

function evidenceFileData(file) {
    return new Promise((resolve,reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',',2)[1]);
        reader.onerror = () => reject(Error('Не удалось прочитать файл.'));
        reader.readAsDataURL(file);
    });
}

async function evidencePanel() {
    const rows = await api('/me/evidence');
    const form = el('form',{class:'manualform'});
    const read = recordFields(form, [
        ['title','Название материала',160],['skill','Навык, который подтверждает материал',160],
        ['kind','Вид доказательства',['portfolio','demo','case']],['description','Что проверить',1000],
        ['synthetic_ack','Материал не содержит персональных или конфиденциальных данных','bool'],
    ],{});
    const file = el('input',{type:'file',required:'',accept:'.pdf,.txt,application/pdf,text/plain'});
    form.append(el('label',{class:'field'},'TXT или PDF до 2 МиБ',file));
    let requestId = crypto.randomUUID();
    form.addEventListener('input',() => { requestId = crypto.randomUUID(); });
    attachPilotSubmit(form,'Отправить на проверку',async () => {
        const values = read();
        if (!values.synthetic_ack) throw Error('Подтвердите, что в файле нет конфиденциальных данных.');
        const chosen = file.files[0];
        const extension = chosen?.name.split('.').at(-1).toLowerCase();
        if (!chosen || !['pdf','txt'].includes(extension) || chosen.size > 2*1024*1024)
            throw Error('Загрузите TXT или PDF размером до 2 МиБ.');
        await api('/me/evidence','POST',{...values,request_id:requestId,file_base64:await evidenceFileData(chosen),
            media_type:extension === 'pdf' ? 'application/pdf' : 'text/plain'});
        await render();
    });
    return panel('Доказательства компетенций',
        txt('Проверенное доказательство учитывается по указанному навыку. Материалы доступны вам и назначенным экспертам.'),
        el('details',{class:'panel'},el('summary',{},'Добавить доказательство'),form),
        ...(rows.length ? rows.map(item => evidenceCard(item)) : [txt('Материалов пока нет.')]));
}

function expertReviewPanel() {
    const content = el('div',{class:'entry-list'});
    async function load(offset = 0) {
        const queue = await api('/review/evidence?offset='+offset);
        const cards = queue.items.map(item => {
            const form = el('form',{class:'manualform'});
            const read = recordFields(form,[['outcome','Решение',[null,'verified','rejected']],
                ['note','Что просмотрено и почему принято решение',1000]],{});
            attachPilotSubmit(form,'Сохранить проверку',async () => {
                await api('/review/evidence/'+item.id,'POST',read());
                await load(0);
            });
            return evidenceCard(item,form);
        });
        content.replaceChildren(...(cards.length ? cards : [txt('Материалов на проверке нет.')]));
        if (offset > 0) content.append(btn('Предыдущие материалы',wrap(() => load(offset-20))));
        if (queue.has_more) content.append(btn('Следующие материалы',wrap(() => load(offset+20))));
    }
    return panel('Экспертная проверка',btn('Показать материалы на проверке',wrap(() => load())),content);
}

function profilePhoto(heading) {
    const preview = el('div',{class:'profile-avatar-preview'});
    const status = el('p',{class:'profile-avatar-status',role:'status'});
    const input = el('input',{type:'file',accept:'image/jpeg,image/png,image/webp',hidden:''});
    const choose = btn('Сменить фото',() => input.click(),'avatar-action');
    const remove = btn('Убрать фото',() => save(),'avatar-remove');
    const owner = me.id;

    function display() {
        const avatar = initialsAvatar(heading);
        if (me.avatar_url) {
            const img = el('img',{src:me.avatar_url,alt:'',width:'96',height:'96'});
            img.addEventListener('error',() => img.remove(),{once:true});
            avatar.append(img);
        }
        preview.replaceChildren(avatar);
        choose.textContent = me.avatar_url ? 'Сменить фото' : 'Добавить фото';
        remove.hidden = !me.avatar_url;
    }

    async function save(file) {
        if (choose.disabled) return;
        if (file && (!file.size || file.size > 5 * 1024 ** 2)) {
            status.textContent = 'Выберите фото размером до 5 МБ.';
            return;
        }
        choose.disabled = remove.disabled = true;
        status.textContent = file ? 'Сохраняем фото…' : 'Удаляем фото…';
        try {
            const response = await fetch('/api/me/avatar',{
                method:file ? 'PUT' : 'DELETE',
                headers:{'X-BizIT-Request':'1',...(file ? {'Content-Type':file.type} : {})},body:file,
            });
            const result = await response.json();
            if (!response.ok) throw Error(result.detail || 'Не удалось сохранить фото.');
            if (me?.id !== owner) return;
            me = result;
            display();
            status.textContent = file ? 'Фото обновлено.' : 'Фото удалено.';
        } catch (error) {
            status.textContent = error instanceof TypeError ? 'Связь прервалась. Попробуйте ещё раз.' : error.message;
        } finally {
            choose.disabled = remove.disabled = false;
        }
    }

    input.addEventListener('change',() => {
        const file = input.files[0];
        input.value = '';
        if (file) save(file);
    });
    display();
    return {preview, settings:el('div',{class:'profile-photo-settings'},
        el('div',{class:'row'},choose,remove,input),status)};
}

const BUSINESS_FIELDS = [['company','Организация',160], ['industry','Отрасль',120]];
async function profile(inner) {
    const customer = me.role === 'customer';
    const fields = customer ? BUSINESS_FIELDS : PROVIDER_FIELDS;
    const [xp, telegramSection, proof] = await Promise.all([
        customer ? null : api('/me/xp'), telegramProfile(), customer ? null : evidencePanel(),
    ]);
    const updateProfile = async value => {
        const body = customer ? Object.fromEntries(fields.map(([key]) => [key, value[key] ?? ''])) : value;
        me = await api(customer ? '/me/business-profile' : '/me/provider-profile', 'PUT', body);
        await render();
        document.querySelector('#profile-status').textContent = 'Профиль сохранён';
    };
    const inviteCount = deals.filter(isIncomingDeal).length;
    const projects = [...deals].sort((a,b) => Number(isIncomingDeal(b))-Number(isIncomingDeal(a))).map(dealCard);
    const switchRole = btn('Сменить роль', async () => {
        switchRole.disabled = true;
        try {
            me = await api('/me/role', 'PUT', {role:customer ? 'provider' : 'customer'});
            await start();
        } catch (err) {
            showError(err);
        } finally {
            switchRole.disabled = false;
        }
    });
    const heading = customer ? me.name : me.profile.company || me.name;
    const kind = {company:'Компания',individual:'Специалист',talent:'Talent'};
    const skills = customer ? [] : [...new Set([...(me.profile.skills || []),
        ...(me.profile.competencies || []).filter(item=>item.level !== 0).map(item=>item.name)])];
    const photo = profilePhoto(heading);
    const identity = el('section',{class:'profile-identity'},
        el('div',{class:'profile-identity-main'},photo.preview,
            el('div',{class:'profile-identity-text'},
                el('span',{class:'profile-role'},customer ? 'Заказчик' : kind[me.profile.kind] || 'Исполнитель'),
                el('h1',{},heading),txt(me.email)),
            el('div',{class:'profile-identity-art','aria-hidden':'true'})),
        photo.settings,
        el('div',{class:'profile-identity-footer'},
            skills.length ? el('ul',{class:'profile-chips','aria-label':'Компетенции'},
                ...skills.slice(0,5).map(skill=>el('li',{},skill))) : null,
            el('div',{class:'profile-shortcuts'},
                customer ? null : el('a',{href:'#profile-orders'},'К заказам'),
                el('a',{href:'#profile-portfolio'},'К профилю'),
                switchRole)));
    const portfolio = panel(customer ? 'Профиль заказчика' : 'Компетенции и портфолио',
        customer ? readable(me.profile,fields) : el('details',{},el('summary',{},'Данные профиля'),readable(me.profile,fields)),
        editDetails('Редактировать профиль',me.profile,fields,updateProfile),
        el('div',{id:'profile-status',role:'status'}));
    const invitations = el('section',{class:'deal-inbox'},el('div',{class:'opportunities-title'},
        el('h2',{},'Отклики и приглашения'),
        inviteCount ? el('span',{class:'deal-badge'},inviteCount+' ждут решения') : null),
        projects.length ? el('div',{class:'deal-grid'},...projects) : txt('Откликов и приглашений пока нет.'));
    portfolio.id = 'profile-portfolio';
    invitations.id = 'profile-invitations';
    inner.classList.add('account-page');
    inner.append(...[identity,
        customer ? portfolio : el('div',{class:'profile-overview'},completenessCard(me.profile_completeness),xpPanel(xp)),
        inviteCount || customer ? invitations : null,
        customer ? null : opportunitiesPanel(), !customer && !inviteCount ? invitations : null,
        customer ? null : portfolio, proof, me.can_review_evidence ? expertReviewPanel() : null,
        registrySearch(),
        telegramSection, btn('Выйти', wrap(logout))].filter(Boolean));
}

(async()=>{try{health=await api('/health')}catch{}try{me=await api('/me')}catch{}try{await start()}catch(e){showError(e)}})();
