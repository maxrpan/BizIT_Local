'use strict';

const CHAT_TEXT_LIMIT = 12000;
const FILE_BY_EXTENSION = {
    pdf:['application/pdf',5], jpg:['image/jpeg',5], jpeg:['image/jpeg',5], png:['image/png',5], wav:['audio/wav',12],
};
let disposeChatInput = () => {};

async function extractAttachment(chatId, blob, mime, allowRemote, signal) {
    const headers = {'Content-Type':mime,'X-BizIT-Request':'1'};
    if (allowRemote) headers['X-BizIT-Media-Consent'] = 'synthetic';
    const response = await fetch('/api/chats/'+encodeURIComponent(chatId)+'/extract-text',{
        method:'POST',headers,body:blob,signal,
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.detail || 'Не удалось обработать файл.');
    return data;
}

async function recordedWav(blob, decoder) {
    const input = await decoder.decodeAudioData(await blob.arrayBuffer());
    const rate = 16000;
    const count = Math.min(rate*60,Math.floor(input.length*rate/input.sampleRate));
    if (count < rate/4) throw Error('Запись слишком короткая.');
    const resampler = new OfflineAudioContext(1,count,rate);
    const source = resampler.createBufferSource();
    source.buffer = input;
    source.connect(resampler.destination);
    source.start();
    const resampled = await resampler.startRendering();
    return encodeWav(resampled.getChannelData(0),rate);
}

function encodeWav(samples,rate) {
    const buffer = new ArrayBuffer(44+samples.length*2);
    const view = new DataView(buffer);
    const marker = (offset,label) => {
        for (let index=0;index<label.length;index++) view.setUint8(offset+index,label.charCodeAt(index));
    };
    marker(0,'RIFF');
    view.setUint32(4,buffer.byteLength-8,true);
    marker(8,'WAVE');
    marker(12,'fmt ');
    view.setUint32(16,16,true);
    view.setUint16(20,1,true);
    view.setUint16(22,1,true);
    view.setUint32(24,rate,true);
    view.setUint32(28,rate*2,true);
    view.setUint16(32,2,true);
    view.setUint16(34,16,true);
    marker(36,'data');
    view.setUint32(40,samples.length*2,true);
    for (let index=0;index<samples.length;index++) {
        const sample = Math.min(1,Math.max(-1,samples[index]));
        view.setInt16(44+index*2,Math.round(sample*(sample<0?32768:32767)),true);
    }
    return new Blob([buffer],{type:'audio/wav'});
}

function chatInputTools(chatId, composer, aiConfigured) {
    const pane = el('details',{class:'panel attachment-tools'},el('summary',{},'Файл или голосовой ввод'));
    const status = el('p',{role:'status'});
    const error = el('p',{role:'alert',class:'error'});
    const preview = el('textarea',{maxlength:CHAT_TEXT_LIMIT,rows:'5'});
    const add = btn('Добавить в сообщение',() => {
        const updated = [composer.value.trim(),preview.value.trim()].filter(Boolean).join('\n\n');
        if (updated.length > CHAT_TEXT_LIMIT) {
            error.textContent = 'Сообщение длиннее 12 000 символов. Сократите извлечённый текст.';
            return;
        }
        composer.value = updated;
        preview.value = '';
        draft.hidden = true;
        status.textContent = 'Текст добавлен в сообщение. Проверьте его и нажмите отправку.';
        error.textContent = '';
        composer.focus();
    },'primary');
    const draft = el('div',{class:'manualform'},el('label',{class:'field'},'Проверьте и исправьте извлечённый текст',preview),add);
    draft.hidden = true;
    const consent = el('input',{type:'checkbox'});
    const file = el('input',{type:'file',accept:'.pdf,.jpg,.jpeg,.png,.wav'});
    let recorder, stream, decoder, timer, controller;
    let disposed = false;
    let mode = '';
    const canRecord = Boolean(aiConfigured && navigator.mediaDevices?.getUserMedia && window.MediaRecorder &&
        window.AudioContext && window.OfflineAudioContext);
    const microphone = btn('Начать запись',() => {
        if (mode === 'recording') {
            endRecording();
        } else if (!mode) {
            startRecording();
        }
    });
    const processFile = btn('Извлечь текст из файла',async () => {
        if (mode) return;
        const chosen = file.files[0];
        if (!chosen) return fail('Выберите файл.');
        const extension = chosen.name.split('.').at(-1).toLowerCase();
        if (!Object.hasOwn(FILE_BY_EXTENSION,extension)) return fail('Выберите PDF, JPEG, PNG или WAV.');
        const [mime,limit] = FILE_BY_EXTENSION[extension];
        if (chosen.size > limit*1024*1024) return fail('Максимальный размер файла — '+limit+' МиБ.');
        await processBlob(chosen,mime);
    });

    function fail(message) {
        if (!disposed) error.textContent = message;
    }

    function setMode(next) {
        mode = next;
        microphone.textContent = next === 'recording' ? 'Остановить и расшифровать' : 'Начать запись';
        microphone.disabled = !canRecord || (next !== '' && next !== 'recording');
        processFile.disabled = next !== '';
    }

    async function processBlob(blob,mime) {
        if (mime !== 'application/pdf' && (!aiConfigured || !consent.checked)) {
            fail(aiConfigured ? 'Подтвердите передачу синтетических данных в Polza.' : 'Фото и голос требуют настроенного API Polza.');
            setMode('');
            return;
        }
        setMode('processing');
        status.textContent = 'Извлекаем текст…';
        error.textContent = '';
        controller = new AbortController();
        try {
            const result = await extractAttachment(chatId,blob,mime,consent.checked,controller.signal);
            if (disposed || !pane.isConnected) return;
            preview.value = result.text;
            draft.hidden = false;
            const notes = [];
            if (result.truncated) notes.push('Получена только часть текста.');
            if (result.pages_without_text) notes.push('Некоторые страницы PDF без текстового слоя пропущены.');
            status.textContent = [...notes,'Проверьте черновик перед добавлением.'].join(' ');
        } catch (requestError) {
            status.textContent = '';
            fail(requestError.message);
        } finally {
            setMode('');
        }
    }

    function releaseMicrophone() {
        clearTimeout(timer);
        stream?.getTracks().forEach(track => track.stop());
        stream = undefined;
    }

    function endRecording() {
        if (recorder?.state === 'recording') {
            setMode('processing');
            status.textContent = 'Готовим запись к расшифровке…';
            recorder.stop();
        }
        releaseMicrophone();
    }

    async function startRecording() {
        if (!consent.checked) return fail('Подтвердите передачу синтетической записи в Polza.');
        setMode('starting');
        status.textContent = 'Ожидаем доступ к микрофону…';
        error.textContent = '';
        try {
            stream = await navigator.mediaDevices.getUserMedia({audio:true});
            if (disposed || !pane.isConnected) {
                releaseMicrophone();
                return;
            }
            decoder = new AudioContext();
            recorder = new MediaRecorder(stream);
            const chunks = [];
            recorder.addEventListener('dataavailable',event => {
                if (event.data.size) chunks.push(event.data);
            });
            recorder.addEventListener('error',() => {
                releaseMicrophone();
                decoder?.close().catch(() => {});
                status.textContent = '';
                setMode('');
                fail('Не удалось записать звук. Можно загрузить готовый WAV.');
            });
            recorder.addEventListener('stop',async () => {
                releaseMicrophone();
                if (disposed || !pane.isConnected) return;
                try {
                    const wav = await recordedWav(new Blob(chunks,{type:recorder.mimeType}),decoder);
                    if (!disposed && pane.isConnected) await processBlob(wav,'audio/wav');
                } catch (conversionError) {
                    status.textContent = '';
                    setMode('');
                    fail('Не удалось прочитать запись. Попробуйте снова или загрузите WAV.');
                } finally {
                    if (decoder?.state !== 'closed') decoder?.close().catch(() => {});
                }
            });
            recorder.start();
            setMode('recording');
            status.textContent = 'Идёт запись. До 60 секунд.';
            timer = setTimeout(endRecording,59000);
        } catch (recordingError) {
            releaseMicrophone();
            decoder?.close().catch(() => {});
            status.textContent = '';
            setMode('');
            fail(recordingError.name === 'NotAllowedError' ? 'Браузер не разрешил доступ к микрофону.' : 'Микрофон недоступен.');
        }
    }

    setMode('');
    pane.append(el('label',{class:'field'},'Файл PDF, JPEG, PNG или WAV',file),el('div',{class:'row'},processFile,microphone),
        el('label',{class:'checkfield'},consent,'Разрешаю отправить синтетическое фото или запись в Polza для распознавания. Вызов может быть платным.'));
    if (!canRecord) pane.append(txt(aiConfigured ? 'Микрофон недоступен в этом браузере. Можно загрузить WAV.' :
        'В этом режиме доступно локальное извлечение из PDF. Фото и голос требуют настроенного API Polza.'));
    pane.append(status,error,draft);
    disposeChatInput = () => {
        disposed = true;
        controller?.abort();
        endRecording();
        if (decoder?.state !== 'closed') decoder?.close().catch(() => {});
    };
    return pane;
}

window.addEventListener('pagehide',() => disposeChatInput());
