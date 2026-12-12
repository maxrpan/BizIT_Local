'use strict';

const root = document.querySelector('#sandbox-content');
const errorBox = document.querySelector('#sandbox-error');
const id = location.pathname.split('/').at(-1);
const endpoint = '/api/sandboxes/'+encodeURIComponent(id);
const warnings = {missing:'Поле не найдено',invalid:'Неверный формат',conflict:'Противоречащие значения'};

function element(tag, attributes = {}, ...items) {
    const node = document.createElement(tag);
    for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
    for (const item of items.flat()) {
        if (item != null) node.append(item);
    }
    return node;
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
    const exports = element('div',{class:'row'},
        element('a',{href:endpoint+'/csv'+lookup(state.version)},'Скачать CSV'),
        element('a',{href:endpoint+'/handoff'+lookup(state.version)},'Скачать пакет передачи ZIP'));
    const acquisition = state.acquisition;
    root.replaceChildren(
        section(acquisition ? 'Демо автосервиса' : 'Текстовые накладные',
            line(acquisition ? 'Синтетические данные за '+acquisition.days+' дней.' :
                'Используйте синтетические данные в размеченном тексте UTF-8.'),
            line('Паспорт версии '+state.project_version),
            field('Версия шаблона',picker), exports),
        acquisition ? acquisitionDashboard(acquisition) :
            state.owner ? extractionForm(state) : line('Временный доступ к проверенным строкам и пакету передачи.'),
        acquisition ? null : section('Накладные', ...(state.documents.length ? state.documents.map(doc => documentCard(doc,state)) :
            [line('Записей в этой версии пока нет.')])),
        checksPanel(state), feedbackPanel(state),
        ...(state.owner ? [acquisition ? null : configPanel(state),templatePicker(state),grantPanel(state)] : []));
}

function acquisitionDashboard(report) {
    const format = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1});
    const rows = report.channels;
    const totals = report.totals;
    const metrics = {leads:'Заявки',booked:'Записи',visits:'Визиты',returning:'Повторные визиты'};
    const selector = element('select',{'aria-label':'Канал привлечения'},
        element('option',{value:''},'Все каналы'),
        rows.map((row,index) => element('option',{value:index},row.channel)));
    const cards = element('div',{class:'acquisition-kpis','aria-live':'polite'});
    const chart = element('div',{class:'acquisition-chart'});
    const max = Math.max(...rows.map(row=>row.leads),1);
    function update() {
        const selected = selector.value === '' ? null : rows[Number(selector.value)];
        const summary = selected || totals;
        const rate = selected ? 100*summary.booked/Math.max(summary.leads,1) : report.booking_rate;
        const daily = selected ? summary.visits/report.days : report.visits_per_day;
        const values = {...Object.fromEntries(Object.entries(metrics).map(([key,label])=>[label,summary[key]])),
            'Конверсия в запись':format.format(rate)+' %','Визитов в день':format.format(daily)};
        cards.replaceChildren(...Object.entries(values).map(([label,value]) =>
            element('div',{},element('strong',{},String(value)),element('span',{},label))));
        chart.replaceChildren(...(selected ? [selected] : rows).map(row =>
            element('article',{},element('h3',{},row.channel),
                ...['leads','booked','visits'].map(key => element('div',{class:'acquisition-bar '+key},
                    element('span',{},metrics[key]),element('progress',{value:row[key],max,'aria-label':row.channel+' · '+metrics[key]}),
                    element('b',{},String(row[key])))))));
    }
    selector.addEventListener('change',update);
    update();
    return section('Воронка привлечения',field('Канал',selector),cards,chart);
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
    const file = element('input',{type:'file',accept:'.txt,text/plain'});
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
            errorBox.textContent = '';
        } catch (error) {
            errorBox.textContent = error.message;
        } finally {
            file.value = '';
        }
    });
    const form = element('form',{class:'manualform'},
        button('Вставить тестовую накладную',() => {text.value=state.sample;}),
        field('Загрузить .txt',file),field('Текст накладной',text),
        element('label',{class:'checkfield'},ack,'В тексте только синтетические данные'));
    let previousText;
    let requestId;
    return section('Извлечение полей',submit(form,'Извлечь поля',async () => {
        if (previousText !== text.value) {
            previousText = text.value;
            requestId = crypto.randomUUID();
        }
        await api('/extract','POST',{version:state.version,request_id:requestId,text:text.value,synthetic_ack:ack.checked});
        await load(state.version);
    }));
}

function documentCard(doc,state) {
    const verified = doc.reviewed;
    const values = verified || doc.extraction?.values || {};
    const form = element('form',{class:'manualform'});
    const inputs = {};
    for (const name of state.config.fields) {
        const label = state.config.labels[name] || state.field_labels[name];
        const shown = values[name] ?? '';
        if (verified) {
            form.append(line(label+': '+(shown || '—')));
            continue;
        }
        const warning = warnings[doc.extraction.warnings[name]];
        const input = element('input',{maxlength:'160'});
        input.value = shown;
        inputs[name] = input;
        form.append(field(label,input));
        if (warning) form.append(line(warning));
    }
    if (!verified) submit(form,'Подтвердить проверенные поля',async () => {
        await api('/documents/'+doc.id+'/review','POST',{
            values:Object.fromEntries(Object.entries(inputs).map(([name,input]) => [name,input.value.trim() || null])),
        });
        await load(state.version);
    });
    return element('details',verified ? {class:'panel'} : {class:'panel',open:''},
        element('summary',{},verified ? 'Проверенная строка' : 'Проверьте извлечённые поля'),form);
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
    return section('Тестовая выборка',button('Запустить тесты шаблона',async () => {
        const report = await api('/checks'+lookup(state.version));
        output.replaceChildren(line('Пройдено '+report.passed+' из '+report.total+' синтетических примеров.'),
            ...report.cases.map(item => line(item.name+' — '+(item.passed ? 'пройден' : 'расхождение'))));
    }),output);
}

function grantPanel(state) {
    const url = new URL(location.pathname,location.origin).href;
    const grants = state.grants.map(grant => {
        const recipient = state.recipients.find(item => item.id === grant.provider_id);
        return element('div',{class:'panel'},
            line((recipient?.name || 'Специалист')+' · доступ до '+new Date(grant.expires_at).toLocaleString('ru-RU')),
            button('Отозвать доступ',async () => {
                await api('/grants/'+encodeURIComponent(grant.provider_id),'DELETE');
                await load(state.version);
            }));
    });
    const picker = element('select',{},state.recipients.map(item => element('option',{value:item.id},item.name)));
    const hours = element('input',{type:'number',min:'1',max:'168',value:'24',required:''});
    const form = element('form',{class:'manualform'},field('Специалист из проектного чата',picker),field('Часы доступа',hours));
    return section('Доступ специалистам',line('Доступ включает версии песочницы и пакет передачи с паспортом.'),
        line('Ссылка после выдачи доступа:'),element('a',{href:url,class:'link-text'},url),
        state.recipients.length ? submit(form,'Выдать временный доступ',async () => {
            await api('/grants','POST',{provider_id:picker.value,hours:Number(hours.value)});
            await load(state.version);
        }) : line('Сначала откройте общий проектный чат со специалистом.'),
        ...grants);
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
