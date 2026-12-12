'use strict';

function makeMascotInteractive(host, mascot) {
    const gaze = mascot.root.querySelector('[id$="-expression-eyes"]');
    const winkEye = mascot.root.querySelector('[id$="-eye-left"]');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const lifetime = new AbortController();
    const options = {signal:lifetime.signal};
    let frame = 0, reaction = null, lastFrame = 0, pointer = null;
    let centered = false, dance, smile;
    const horizontal = {position:0, speed:0, target:0};
    const vertical = {position:0, speed:0, target:0};

    // Smooth samples before integrating the spring so fast turns keep a continuous velocity.
    function spring(axis, sample, dt) {
        axis.target += (sample - axis.target) * -Math.expm1(-dt / .028);
        const target = axis.target;
        const rate = 19;
        const delta = axis.position - target;
        const impulse = axis.speed + rate * delta;
        const decay = Math.exp(-rate * dt);
        axis.position = target + (delta + impulse * dt) * decay;
        axis.speed = (axis.speed - impulse * rate * dt) * decay;
        return Math.abs(target - sample) > .005 ||
            Math.abs(axis.position - target) > .005 || Math.abs(axis.speed) > .02;
    }

    function ease(now) {
        const dt = Math.min(.05, Math.max(0, (now - lastFrame) / 1000));
        lastFrame = now;
        let x = 0, y = 0;
        if (pointer && !centered) {
            const bounds = host.getBoundingClientRect();
            const dx = pointer.x - (bounds.left + bounds.width / 2);
            const dy = pointer.y - (bounds.top + bounds.height / 2);
            const distance = Math.hypot(dx, dy, 125);
            x = dx * 8 / distance;
            y = dy * 6.5 / distance;
        }
        const movingX = spring(horizontal, x, dt);
        const movingY = spring(vertical, y, dt);
        gaze?.setAttribute('transform', `translate(${horizontal.position.toFixed(4)} ${vertical.position.toFixed(4)})`);
        frame = movingX || movingY ? requestAnimationFrame(ease) : 0;
    }

    function aim(point) {
        pointer = point;
        if (!frame) {
            lastFrame = performance.now();
            frame = requestAnimationFrame(ease);
        }
    }

    window.addEventListener('pointermove', event => {
        if (reduced.matches || event.pointerType !== 'mouse') return;
        const samples = event.getCoalescedEvents?.();
        const point = samples?.length ? samples[samples.length - 1] : event;
        aim({x:point.clientX, y:point.clientY});
    }, {...options, passive:true});
    window.addEventListener('pointerout', event => {
        if (!event.relatedTarget && !reduced.matches) aim(null);
    }, options);
    window.addEventListener('blur', () => { if (!reduced.matches) aim(null); }, options);
    let winkTimer, wink;
    function scheduleWink() {
        clearTimeout(winkTimer);
        if (reduced.matches || document.hidden || mascot.state !== 'idle') {
            wink?.cancel();
            return;
        }
        winkTimer = setTimeout(() => {
            if (mascot.state === 'idle' && !document.hidden && !reduced.matches &&
                performance.now() - mascot.blinkStart > 450 && reaction?.playState !== 'running') {
                wink = winkEye?.animate([
                    {transform:'scaleY(1)'}, {transform:'scaleY(.10)', offset:.42},
                    {transform:'scaleY(.10)', offset:.53}, {transform:'scaleY(1)'},
                ], {duration:410, easing:'cubic-bezier(.36,.03,.24,1)'});
            }
            scheduleWink();
        }, 24000 + Math.random() * 9000);
    }
    const observer = new MutationObserver(scheduleWink);
    observer.observe(mascot.root, {attributes:true, attributeFilter:['data-state']});
    document.addEventListener('visibilitychange', scheduleWink, options);
    scheduleWink();

    reduced.addEventListener('change', () => {
        cancelAnimationFrame(frame);
        frame = 0;
        pointer = null;
        for (const axis of [horizontal, vertical]) axis.position = axis.target = axis.speed = 0;
        gaze?.removeAttribute('transform');
        reaction?.cancel();
        cancelCelebration();
        scheduleWink();
    }, options);

    host.addEventListener('click', () => {
        if (reduced.matches || centered) return;
        wink?.cancel();
        mascot.blink();
        reaction?.cancel();
        reaction = mascot.root.animate([
            {transform:'translateY(0) rotate(0)'},
            {transform:'translateY(1px) rotate(-8deg) scale(.93)', offset:.27},
            {transform:'translateY(-2px) rotate(4deg) scale(1.05)', offset:.58},
            {transform:'translateY(0) rotate(0)'},
        ], {duration:520, easing:'cubic-bezier(.22,.7,.2,1)'});
    }, options);

    function cancelCelebration() {
        const wasCentered = centered;
        centered = false;
        dance?.cancel();
        smile?.cancel();
        dance = smile = null;
        if (wasCentered && !reduced.matches && !lifetime.signal.aborted) aim(pointer);
    }

    function celebrate() {
        if (reduced.matches) return;
        cancelCelebration();
        reaction?.cancel();
        wink?.cancel();
        centered = true;
        aim(pointer);
        dance = mascot.root.animate([
            {transform:'translate(0,0) rotate(0)'},
            {transform:'translate(-2px,-3px) rotate(-5deg)',offset:.18},
            {transform:'translate(2px,-5px) rotate(4deg)',offset:.38},
            {transform:'translate(-1px,-1px) rotate(-2.2deg)',offset:.62},
            {transform:'translate(0,-1px) rotate(.6deg)',offset:.83},
            {transform:'translate(0,0) rotate(0)'},
        ], {duration:1250,easing:'ease-in-out'});
        smile = mascot.nodes.lip.animate([
            {transform:'scale(1)'},
            {transform:'scale(1.58,1.38)',offset:.32},
            {transform:'scale(1.52,1.32)',offset:.64},
            {transform:'scale(1)'},
        ], {duration:1260,easing:'cubic-bezier(.22,.62,.27,1)'});
        dance.onfinish = cancelCelebration;
    }

    return {celebrate, cancelCelebration, dispose() {
        lifetime.abort();
        observer.disconnect();
        clearTimeout(winkTimer);
        wink?.cancel();
        cancelAnimationFrame(frame);
        reaction?.cancel();
        cancelCelebration();
    }};
}
