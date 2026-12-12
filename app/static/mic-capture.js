'use strict';

const VOICE_RECORDING_LIMIT_MS = 5 * 60 * 1000;
const VOICE_SILENCE_MS = 5000;

function openVoiceMonitor() {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return null;
    try {
        const monitor = new Context();
        monitor.resume().catch(() => {});
        return monitor;
    } catch { return null; }
}

function watchMicrophone(monitor, stream, onSilence) {
    const source = monitor.createMediaStreamSource(stream);
    const filter = monitor.createBiquadFilter();
    filter.type = 'highpass';
    filter.frequency.value = 110;
    const analyser = monitor.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(filter).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let lastVoice = performance.now(), floor = .0025, consecutive = 0, spoke = false;

    const timer = setInterval(() => {
        const now = performance.now();
        if (monitor.state !== 'running') {
            lastVoice = now;
            consecutive = 0;
            return;
        }
        analyser.getFloatTimeDomainData(samples);
        let power = 0;
        for (const sample of samples) power += sample * sample;
        const level = Math.sqrt(power / samples.length);
        if (level >= Math.max(.007, floor * 2.7)) {
            if (++consecutive >= 2) {
                lastVoice = now;
                spoke = true;
            }
        } else {
            consecutive = 0;
            floor += (level - floor) * .035;
        }
        if (now - lastVoice >= VOICE_SILENCE_MS) {
            clearInterval(timer);
            onSilence(spoke);
        }
    }, 50);

    return () => {
        clearInterval(timer);
        source.disconnect();
        filter.disconnect();
    };
}
