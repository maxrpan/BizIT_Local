'use strict';

const root = document.querySelector('#sandbox-content');
const errorBox = document.querySelector('#sandbox-error');
const id = location.pathname.split('/').at(-1);
const endpoint = '/api/sandboxes/'+encodeURIComponent(id);
const warnings = {missing:'Поле не найдено',invalid:'Неверный формат',conflict:'Противоречащие значения'};

const sandboxTheme = matchMedia('(prefers-color-scheme: dark)');
function syncSandboxTheme() {
    let saved;
    try { saved = localStorage.getItem('bizit-theme'); } catch { /* Use the system theme. */ }
    document.documentElement.dataset.theme = saved || (sandboxTheme.matches ? 'dark' : 'light');
}
syncSandboxTheme();
sandboxTheme.addEventListener('change',syncSandboxTheme);
window.addEventListener('storage',syncSandboxTheme);

function element(tag, attributes = {}, ...items) {
    const node = document.createElement(tag);
    for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
    for (const item of items.flat()) {
        if (item != null) node.append(item);
    }
    return node;
}

const sandboxSymbols = {
    vk: ['M2.4 6.7h3.25c.43 3.2 1.89 5.75 3.11 6.29V6.7h3.05v3.62c1.22-.14 2.64-2 3.04-3.62h3.06c-.38 2.02-2.04 3.97-3.14 4.77 1.1.64 3.05 2.3 3.8 4.63h-3.35c-.53-1.6-1.72-3.02-3.41-3.22v3.22h-.39C6.16 16.1 3.01 12.64 2.4 6.7Z','solid'],
    telegram: ['M3.3 11.6l15-6.02c.68-.27 1.17.13 1.01.92l-2.57 12.1c-.19.86-.65 1.04-1.35.61l-3.86-2.84-1.86 1.77c-.22.21-.36.34-.72.34l.27-3.91 7.07-6.22c.25-.23-.06-.36-.39-.14L7.18 13.6l-3.74-1.16c-.83-.26-.85-.63-.14-.84Z','solid'],
    maps: ['M18 10c0 4-6 10-6 10s-6-6-6-10a6 6 0 1 1 12 0Z M14.2 10a2.2 2.2 0 1 1-4.4 0 2.2 2.2 0 0 1 4.4 0Z'],
    returning: ['M19 11a7 7 0 0 0-12-4L4 10m0-4v4h4m-3 3a7 7 0 0 0 12 4l3-3m0 4v-4h-4'],
    download: ['M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4'],
    upload: ['M12 15V3m-4 4 4-4 4 4M5 15v5h14v-5'],
    document: ['M6 3.5h8l4 4v13H6zM14 4v4h4M9 12h6m-6 4h6'],
    lock: ['M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5zM12 14v3'],
    copy: ['M8 8h12v12H8zM16 5V4H4v12h1'],
    pause: ['M9 6v12m6-12v12'],
    play: ['M9 5l10 7-10 7z'],
};
const channelKinds = {'ВКонтакте':'vk',Telegram:'telegram','Карты':'maps','Возврат клиентов':'returning'};

function sandboxIcon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    const [shape,fill] = sandboxSymbols[name];
    const attributes = {viewBox:name === 'vk' ? '1 0 19 23' : '0 0 24 24','aria-hidden':'true',
        fill:fill ? 'currentColor' : 'none',stroke:fill ? 'none' : 'currentColor',
        'stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round'};
    for (const [key,value] of Object.entries(attributes)) svg.setAttribute(key,value);
    const path = document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute('d',shape);
    svg.append(path);
    return svg;
}

async function api(path = '', method = 'GET', body) {
    const response = await fetch(endpoint+path,{
        method,headers:{'Content-Type':'application/json','X-BizIT-Request':'1'},
        body:body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail :
        data.detail?.map(issue => issue.msg).join(' · ') || 'Запрос не выполнен');
    return data;
}

function section(title,...items) {
    return element('section',{class:'panel'},element('h2',{},title),...items);
}

function reportSection(kind,title,note,...items) {
    return element('section',{class:'report-card'},
        element('header',{class:'report-heading'},
            element('div',{},element('h2',{},title),note ? element('p',{class:'report-meta'},note) : null),
            element('report-emblem',{kind})),
        ...items);
}

function line(text) { return element('p',{},text); }

function field(name,input) { return element('label',{class:'field'},name,input); }

function action(node, callback, event = 'click') {
    node.addEventListener(event,async interaction => {
        interaction.preventDefault();
        const control = event === 'submit' ? node.querySelector('[type=submit]') : node;
        if (control.disabled) return;
        control.disabled = true;
        errorBox.textContent = '';
        try { await callback(); }
        catch (error) { errorBox.textContent = error.message; }
        finally { control.disabled = false; }
    });
    return node;
}

function button(label,callback) {
    return action(element('button',{type:'button'},label),callback);
}

function submit(form,label,callback) {
    form.append(element('button',{type:'submit',class:'primary'},label));
    action(form,callback,'submit');
    return form;
}

function lookup(version) { return version == null ? '' : '?version='+version; }

async function load(version) {
    const state = await api(lookup(version));
    const url = new URL(location.href);
    url.searchParams.set('version',state.version);
    history.replaceState(null,'',url);
    render(state);
}

function render(state) {
    const heading = document.querySelector('h1');
    heading.textContent = state.config.title;
    document.title = state.config.title+' · BizIT';
    const picker = element('select',{'aria-label':'Версия шаблона'},
        state.versions.map(version => element('option',{value:version},'Версия '+version)));
    picker.value = state.version;
    picker.addEventListener('change',() => load(picker.value).catch(error => {errorBox.textContent=error.message;}));
    const exports = element('div',{class:'sandbox-exports'},
        element('a',{href:endpoint+'/csv'+lookup(state.version)},sandboxIcon('download'),'Скачать CSV'),
        element('a',{href:endpoint+'/handoff'+lookup(state.version)},sandboxIcon('download'),'Скачать пакет передачи ZIP'));
    const acquisition = state.acquisition;
    root.closest('.sandbox').dataset.template = acquisition ? 'acquisition' : 'invoice';
    const panels = [
        reportSection('handoff','Материалы пилота','Паспорт · версия '+state.project_version,
            line(acquisition ? 'Демо автосервиса на синтетических данных за '+acquisition.days+' дней.' :
                'Для накладных используйте синтетические данные в размеченном тексте UTF-8.'),
            element('div',{class:'sandbox-toolbar'},field('Версия шаблона',picker),exports)),
        acquisition ? acquisitionDashboard(acquisition) :
            state.owner ? extractionForm(state) : line('Временный доступ к проверенным строкам и пакету передачи.'),
        acquisition ? null : invoicesPanel(state),
        checksPanel(state), feedbackPanel(state),
        ...(state.owner ? [acquisition ? null : configPanel(state),templatePicker(state),grantPanel(state)] : []),
    ];
    root.replaceChildren(...panels.filter(Boolean));
}

function acquisitionDashboard(report) {
    const format = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1});
    const rows = report.channels;
    const totals = report.totals;
    const metrics = {leads:'Заявки',booked:'Записи',visits:'Визиты',returning:'Повторные визиты'};
    let selectedIndex = -1;
    const channelButtons = rows.map(row => {
        const channel = channelKinds[row.channel];
        const mark = channel ? element('span',{class:'channel-mark','data-channel':channel},sandboxIcon(channel)) : null;
        return element('button',{class:'channel-choice',type:'button','aria-pressed':'false'},
            mark,element('span',{},row.channel));
    });
    const all = element('button',{class:'channel-all',type:'button','aria-pressed':'true'},'Все каналы');
    const motion = element('button',{class:'channel-motion',type:'button','aria-pressed':'false',
        'aria-label':'Приостановить анимацию каналов',title:'Приостановить анимацию каналов'},sandboxIcon('pause'));
    const choices = element('div',{class:'channel-choices',role:'group','aria-label':'Канал привлечения'},channelButtons);
    motion.addEventListener('click',() => {
        const paused = choices.toggleAttribute('data-static');
        motion.setAttribute('aria-pressed',String(paused));
        const label = paused ? 'Возобновить анимацию каналов' : 'Приостановить анимацию каналов';
        motion.setAttribute('aria-label',label);
        motion.title = label;
        motion.replaceChildren(sandboxIcon(paused ? 'play' : 'pause'));
    });
    function select(index) {
        selectedIndex = index;
        all.setAttribute('aria-pressed',String(index === -1));
        channelButtons.forEach((button,key) => button.setAttribute('aria-pressed',String(key === index)));
        update();
    }
    all.addEventListener('click',() => select(-1));
    channelButtons.forEach((button,index) => button.addEventListener('click',() => select(index)));
    const cards = element('dl',{class:'acquisition-kpis','aria-live':'polite'});
    const chart = element('div',{class:'acquisition-chart'});
    const max = Math.max(...rows.map(row=>row.leads),1);
    function update() {
        const selected = rows[selectedIndex];
        const summary = selected || totals;
        const rate = selected ? 100*summary.booked/Math.max(summary.leads,1) : report.booking_rate;
        const daily = selected ? summary.visits/report.days : report.visits_per_day;
        const values = {...Object.fromEntries(Object.entries(metrics).map(([key,label])=>[label,summary[key]])),
            'Конверсия в запись':format.format(rate)+' %','Визитов в день':format.format(daily)};
        cards.replaceChildren(...Object.entries(values).map(([label,value]) =>
            element('div',{},element('dt',{},label),element('dd',{},String(value)))));
        chart.replaceChildren(...(selected ? [selected] : rows).map(row =>
            element('article',{},element('h3',{},row.channel),
                ...['leads','booked','visits'].map(key => element('div',{class:'acquisition-bar '+key},
                    element('span',{},metrics[key]),element('progress',{value:row[key],max,'aria-label':row.channel+' · '+metrics[key]}),
                    element('b',{},String(row[key])))))));
    }
    update();
    return reportSection('pilot','Воронка привлечения',null,
        element('div',{class:'channel-filters'},element('div',{class:'channel-toolbar'},all,motion),choices),cards,chart);
}

function templatePicker(state) {
    if (state.version !== state.versions[0]) return null;
    const config = state.acquisition ? {template:'text_invoice_v1'} : {template:'acquisition_v1'};
    const label = state.acquisition ? 'Добавить версию для накладных' : 'Добавить демо по заявкам';
    return section('Шаблон пилота',button(label,async () => {
        const next = await api('/versions','POST',{base_version:state.version,config});
        await load(next.version);
    }));
}

function extractionForm(state) {
    const text = element('textarea',{class:'demo-text',maxlength:'12000',required:''});
    const file = element('input',{type:'file',accept:'.txt,text/plain',hidden:''});
    const pick = element('button',{type:'button',class:'sandbox-utility'},sandboxIcon('upload'),'Загрузить .txt');
    const source = element('p',{class:'sandbox-input-note',role:'status'});
    pick.addEventListener('click',() => file.click());
    const ack = element('input',{type:'checkbox',required:''});
    file.addEventListener('change',async () => {
        const input = file.files[0];
        if (!input) return;
        try {
            if (!input.name.toLowerCase().endsWith('.txt') || input.size > 24576) {
                throw Error('Выберите текстовый файл .txt размером до 24 КиБ.');
            }
            const value = new TextDecoder('utf-8',{fatal:true}).decode(await input.arrayBuffer());
            if (value.length > 12000 || value.includes('\u0000')) throw Error('Файл должен содержать до 12 000 символов текста.');
            text.value = value;
            source.textContent = input.name;
            text.focus();
            errorBox.textContent = '';
        } catch (error) {
            errorBox.textContent = error.message;
        } finally {
            file.value = '';
        }
    });
    const sample = button('Вставить тестовую накладную',() => {
        text.value=state.sample;
        source.textContent = 'Вставлена тестовая накладная.';
        text.focus();
    });
    sample.classList.add('sandbox-utility');
    sample.prepend(sandboxIcon('document'));
    const form = element('form',{class:'manualform invoice-form'},
        element('div',{class:'sandbox-work-actions'},sample,pick,file),
        field('Текст накладной',text),source,
        element('label',{class:'checkfield'},ack,'В тексте только синтетические данные'));
    let previousText;
    let requestId;
    return reportSection('passport','Извлечение полей',null,submit(form,'Извлечь поля',async () => {
        if (previousText !== text.value) {
            previousText = text.value;
            requestId = crypto.randomUUID();
        }
        await api('/extract','POST',{version:state.version,request_id:requestId,text:text.value,synthetic_ack:ack.checked});
        await load(state.version);
    }));
}

function invoicesPanel(state) {
    return reportSection('pilot','Накладные',null,
        state.documents.length ? element('div',{class:'invoice-list'},state.documents.map(doc => documentCard(doc,state)))
            : element('div',{class:'sandbox-empty'},sandboxIcon('document'),
                line('Здесь появятся накладные после извлечения полей.')));
}

function documentCard(doc,state) {
    const verified = doc.reviewed;
    const values = verified || doc.extraction?.values || {};
    const form = element('form',{class:'manualform invoice-review'});
    const inputs = {};
    const verification = element('dl',{class:'facts'});
    for (const name of state.config.fields) {
        const label = state.config.labels[name] || state.field_labels[name];
        const shown = values[name] ?? '';
        if (verified) {
            verification.append(element('dt',{},label),element('dd',{},shown === '' ? '—' : String(shown)));
            continue;
        }
        const warning = warnings[doc.extraction.warnings[name]];
        const input = element('input',{maxlength:'160'});
        input.value = shown;
        inputs[name] = input;
        form.append(element('div',{class:'invoice-value'},field(label,input),
            warning ? element('span',{class:'invoice-warning'},warning) : null));
    }
    if (!verified) submit(form,'Подтвердить проверенные поля',async () => {
        await api('/documents/'+doc.id+'/review','POST',{
            values:Object.fromEntries(Object.entries(inputs).map(([name,input]) => [name,input.value.trim() || null])),
        });
        await load(state.version);
    });
    return element('details',verified ? {class:'invoice-entry'} : {class:'invoice-entry',open:''},
        element('summary',{},verified ? 'Проверенная строка' : 'Проверьте извлечённые поля'),verified ? verification : form);
}

function configPanel(state) {
    if (state.version !== state.versions[0]) return section('Настройки шаблона',line('Для правки откройте последнюю версию.'));
    const title = element('input',{maxlength:'160',required:''});
    title.value = state.config.title;
    const form = element('form',{class:'manualform'},field('Название шаблона',title));
    const controls = Object.entries(state.field_labels).map(([name,label]) => {
        const selected = element('input',{type:'checkbox'});
        selected.checked = state.config.fields.includes(name);
        const alias = element('input',{maxlength:'160',placeholder:label});
        alias.value = state.config.labels[name] || '';
        form.append(element('label',{class:'checkfield'},selected,label),field('Подпись поля «'+label+'»',alias));
        return {name,selected,alias};
    });
    return element('details',{class:'panel'},element('summary',{},'Настройки шаблона'),
        submit(form,'Сохранить новую версию',async () => {
            const active = controls.filter(control => control.selected.checked);
            const next = await api('/versions','POST',{base_version:state.version,config:{
                title:title.value,fields:active.map(item => item.name),
                labels:Object.fromEntries(active.filter(item => item.alias.value.trim()).map(item => [item.name,item.alias.value.trim()])),
            }});
            await load(next.version);
        }));
}

function checksPanel(state) {
    const output = element('div',{role:'status'});
    return reportSection('pilot','Тестовая выборка',null,button('Запустить тесты шаблона',async () => {
        const report = await api('/checks'+lookup(state.version));
        output.replaceChildren(
            element('div',{class:'checks-tally'},element('strong',{},report.passed+' из '+report.total),
                element('span',{},'синтетических примеров пройдено')),
            element('ul',{class:'checks-list'},report.cases.map(item => element('li',{},
                element('span',{},item.name),element('b',{},item.passed ? 'Пройден' : 'Расхождение')))));
    }),output);
}

function grantPanel(state) {
    const label = 'Доступ специалистам';
    const intro = line('Приглашённый специалист сможет открыть песочницу и скачать пакет с паспортом задачи.');
    if (!state.recipients.length) {
        return section(label,element('div',{class:'sandbox-empty'},
            sandboxIcon('lock'),element('div',{},intro,
                line('Начните с общего проектного чата со специалистом.'),
                element('a',{href:'/',class:'sandbox-back-action'},'Вернуться к чатам'))));
    }
    const picker = element('select',{},state.recipients.map(item => element('option',{value:item.id},item.name)));
    const hours = element('input',{type:'number',min:'1',max:'168',value:'24',required:''});
    const form = element('form',{class:'manualform grant-form'},field('Специалист',picker),field('Часы доступа',hours));
    const grants = state.grants.map(grant => {
        const recipient = state.recipients.find(item => item.id === grant.provider_id);
        const until = new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeStyle:'short'}).format(new Date(grant.expires_at));
        return element('li',{},element('div',{},element('strong',{},recipient?.name || 'Специалист'),
            element('span',{},'Доступ до '+until)),button('Отозвать',async () => {
                await api('/grants/'+encodeURIComponent(grant.provider_id),'DELETE');
                await load(state.version);
            }));
    });
    const input = element('input',{type:'url',readonly:'','aria-label':'Ссылка на песочницу',value:location.href});
    const status = element('p',{class:'sandbox-input-note',role:'status'});
    const copy = button('Скопировать ссылку',async () => {
        try {
            await navigator.clipboard.writeText(input.value);
            status.textContent = 'Ссылка скопирована.';
        } catch {
            input.focus();
            input.select();
            status.textContent = 'Скопируйте выделенную ссылку.';
        }
    });
    copy.prepend(sandboxIcon('copy'));
    const sharing = grants.length ? element('div',{class:'grant-sharing'},
        element('h3',{},'У кого есть доступ'),element('ul',{class:'grant-list'},grants),
        element('div',{class:'grant-link'},input,copy),status) : null;
    return section(label,intro,submit(form,'Выдать временный доступ',async () => {
        await api('/grants','POST',{provider_id:picker.value,hours:Number(hours.value)});
        await load(state.version);
    }),sharing);
}

function feedbackPanel(state) {
    const text = element('textarea',{maxlength:'1000',required:''});
    const form = element('form',{class:'manualform'},field('Комментарий к прототипу',text));
    return section('Обратная связь',...state.feedback.map(note => line(note.author+' · '+note.text)),
        submit(form,'Сохранить комментарий',async () => {
            await api('/feedback','POST',{text:text.value});
            await load(state.version);
        }));
}

load(new URLSearchParams(location.search).get('version')).catch(error => {
    root.replaceChildren();
    errorBox.textContent = error.message;
});
