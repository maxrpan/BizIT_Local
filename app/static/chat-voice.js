'use strict';

const voicePlayer = new Audio();
const autoSpeechKey = 'bizit-auto-speech';

function preference(key, value) {
    try {
        if (value !== undefined) localStorage.setItem(key, value);
        return localStorage.getItem(key);
    } catch { return null; }
}

let audioContext, analyser, audioSamples;

function unlockSpeech() {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    if (!audioContext) {
        try {
            audioContext = new Context();
            analyser = audioContext.createAnalyser();
            analyser.fftSize = 1024;
            audioSamples = new Float32Array(analyser.fftSize);
            audioContext.createMediaElementSource(voicePlayer).connect(analyser);
            analyser.connect(audioContext.destination);
        } catch { return; }
    }
    if (audioContext.state !== 'running') audioContext.resume().catch(() => {});
}

function chatVoice(chatId, mascot) {
    const lifetime = new AbortController();
    const cache = new Map(), pending = new Map(), controls = new Map();
    const work = new Set();
    const preferenceKey = autoSpeechKey + ':' + me.id;
    let automatic = preference(preferenceKey) === 'on';
    let selected = null, lastReply = null, currentUrl = null;
    let micActive = false, recording = false, frame = 0, speechPhase = '';
    const status = el('div', {class:'voice-status', role:'status'});
    status.hidden = true;

    function announce(text = '') {
        status.textContent = text;
        status.hidden = !text;
    }

    function pose(keepDone = false) {
        if (!mascot) return;
        const state = recording ? 'listening'
            : speechPhase === 'speaking' ? 'speaking'
            : speechPhase === 'loading' || work.size ? 'thinking' : 'idle';
        if (state === 'idle' && keepDone && mascot.state === 'done') return;
        mascot.setState(state);
    }

    function setWork(name, running) {
        if (running) work.add(name);
        else work.delete(name);
        pose(!running);
    }

    function quiet() {
        cancelAnimationFrame(frame);
        frame = 0;
        mascot?.setMouthLevel(0);
    }

    function setPhase(phase) {
        speechPhase = phase;
        pose();
    }

    function updateControls() {
        for (const [id, buttons] of controls) {
            const active = selected?.id === id;
            buttons.play.disabled = micActive || active;
            buttons.stop.hidden = !active;
        }
    }

    function stop(complete = false) {
        selected = null;
        quiet();
        voicePlayer.pause();
        voicePlayer.removeAttribute('src');
        voicePlayer.load();
        if (currentUrl) URL.revokeObjectURL(currentUrl);
        currentUrl = null;
        setPhase('');
        announce();
        updateControls();
        if (complete && !work.size && !micActive) mascot?.setState('done');
    }

    function listenForAudio() {
        if (!selected?.lipSync || !currentUrl || voicePlayer.currentSrc !== currentUrl ||
            voicePlayer.paused || voicePlayer.ended || voicePlayer.muted || !voicePlayer.volume) return;
        quiet();
        setPhase('speaking');
        if (!analyser) return;
        const tick = () => {
            analyser.getFloatTimeDomainData(audioSamples);
            let sum = 0;
            for (const sample of audioSamples) sum += sample * sample;
            const volume = Math.sqrt(sum / audioSamples.length) * voicePlayer.volume;
            mascot?.setMouthLevel(Math.min(1, Math.max(0, volume - .008) * 6));
            frame = requestAnimationFrame(tick);
        };
        tick();
    }

    function track(id, brief) {
        const key = id + (brief ? ':brief' : ':full');
        if (cache.has(key)) return cache.get(key);
        if (!pending.has(key)) {
            const request = (async () => {
                const url = '/api/chats/'+chatId+'/messages/'+id+'/speech?automatic='+brief;
                for (let attempt = 0; attempt < 22; attempt++) {
                    const response = await fetch(url, {
                        method:'POST', headers:{'X-BizIT-Request':'1'}, signal:lifetime.signal
                    });
                    if (response.status === 425) {
                        await waitForRetry(2, lifetime.signal);
                        continue;
                    }
                    if (!response.ok || !response.headers.get('Content-Type')?.startsWith('audio/')) break;
                    const audio = {blob:await response.blob(), lipSync:response.headers.get('X-BizIT-Lip-Sync') === '1'};
                    cache.set(key, audio);
                    if (cache.size > 12) cache.delete(cache.keys().next().value);
                    return audio;
                }
                throw new Error('Озвучка временно недоступна.');
            })().finally(() => pending.delete(key));
            pending.set(key, request);
        }
        return pending.get(key);
    }

    async function play(id, brief = false) {
        if (micActive || lifetime.signal.aborted || selected?.id === id) return;
        stop();
        unlockSpeech();
        const playback = {id, lipSync:false};
        selected = playback;
        setPhase('loading');
        announce('Готовим озвучку…');
        updateControls();
        try {
            const audio = await track(id, brief);
            if (selected !== playback) return;
            playback.lipSync = audio.lipSync;
            currentUrl = URL.createObjectURL(audio.blob);
            voicePlayer.src = currentUrl;
            if (audioContext && audioContext.state !== 'running') {
                throw new DOMException('Playback needs a gesture', 'NotAllowedError');
            }
            await voicePlayer.play();
            if (selected === playback) announce();
        } catch (error) {
            if (selected !== playback) return;
            stop();
            announce(error.name === 'NotAllowedError'
                ? 'Нажмите «Прослушать», чтобы включить звук.'
                : 'Озвучка временно недоступна.');
        }
    }

    const on = (event, handler) => voicePlayer.addEventListener(event, handler, {signal:lifetime.signal});
    const ownsTrack = () => selected && currentUrl && voicePlayer.currentSrc === currentUrl;
    on('playing', () => {
        if (!ownsTrack() || voicePlayer.paused) return;
        setPhase('');
        announce();
        listenForAudio();
    });
    on('waiting', () => {
        if (ownsTrack()) { quiet(); setPhase('loading'); }
    });
    on('pause', () => {
        if (ownsTrack() && voicePlayer.paused) { quiet(); setPhase(''); }
    });
    on('ended', () => {
        if (ownsTrack() && voicePlayer.ended) stop(!voicePlayer.muted && voicePlayer.volume > 0);
    });
    on('volumechange', () => {
        if (!ownsTrack()) return;
        if (voicePlayer.muted || !voicePlayer.volume) stop();
        else listenForAudio();
    });
    on('error', () => {
        if (ownsTrack()) {
            stop();
            announce('Не удалось воспроизвести ответ.');
        }
    });

    const auto = iconButton('sound', 'Автоозвучка', () => {
        automatic = !automatic;
        preference(preferenceKey, automatic ? 'on' : 'off');
        auto.setAttribute('aria-pressed', String(automatic));
        if (!automatic) stop();
        else {
            unlockSpeech();
            if (lastReply) play(lastReply, true);
        }
    }, 'tool auto-speech');
    auto.setAttribute('aria-pressed', String(automatic));

    return {
        auto, status,
        setWork,
        setMic(active, capturing = false) {
            if (micActive === active && recording === capturing) return;
            if (active && !micActive) stop();
            micActive = active;
            recording = capturing;
            updateControls();
            pose();
        },
        unlockIfAutomatic() {
            if (!automatic || !health?.speech_enabled) return false;
            unlockSpeech();
            return true;
        },
        remember(id) { lastReply = id; },
        reply(id) {
            lastReply = id;
            if (automatic && health?.speech_enabled) play(id, true);
            else if (!selected && !micActive) mascot?.setState('done');
        },
        buttons(id) {
            const playButton = iconButton('play', 'Прослушать', () => play(id), 'speech-button', true);
            const stopButton = iconButton('stop', 'Стоп', () => stop(), 'speech-button', true);
            stopButton.hidden = true;
            controls.set(id, {play:playButton, stop:stopButton});
            updateControls();
            return el('div', {class:'speech-tools'}, playButton, stopButton, el('small', {}, 'Голос ИИ'));
        },
        dispose() {
            lifetime.abort();
            stop();
            controls.clear();
            cache.clear();
        }
    };
}
