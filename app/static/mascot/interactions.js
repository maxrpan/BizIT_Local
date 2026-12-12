'use strict';

function makeMascotInteractive(host, mascot) {
    const gaze = mascot.root.querySelector('[id$="-expression-eyes"]');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const lifetime = new AbortController();
    const options = {signal:lifetime.signal};
    let frame = 0, reaction = null, lastFrame = 0, pointer = null;
    const horizontal = {position:0, speed:0};
    const vertical = {position:0, speed:0};

    // Critical damping keeps velocity continuous when the pointer changes direction.
    function spring(axis, target, dt) {
        const rate = 15;
        const delta = axis.position - target;
        const impulse = axis.speed + rate * delta;
        const decay = Math.exp(-rate * dt);
        axis.position = target + (delta + impulse * dt) * decay;
        axis.speed = (axis.speed - impulse * rate * dt) * decay;
        return Math.abs(axis.position - target) > .008 || Math.abs(axis.speed) > .03;
    }

    function ease(now) {
        const dt = Math.min(.05, Math.max(0, (now - lastFrame) / 1000));
        lastFrame = now;
        let x = 0, y = 0;
        if (pointer) {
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
    reduced.addEventListener('change', () => {
        cancelAnimationFrame(frame);
        frame = 0;
        pointer = null;
        horizontal.position = horizontal.speed = vertical.position = vertical.speed = 0;
        gaze?.removeAttribute('transform');
        reaction?.cancel();
    }, options);

    host.addEventListener('click', () => {
        if (reduced.matches) return;
        mascot.blink();
        reaction?.cancel();
        reaction = mascot.root.animate([
            {transform:'translateY(0) rotate(0)'},
            {transform:'translateY(1px) rotate(-8deg) scale(.93)', offset:.27},
            {transform:'translateY(-2px) rotate(4deg) scale(1.05)', offset:.58},
            {transform:'translateY(0) rotate(0)'},
        ], {duration:520, easing:'cubic-bezier(.22,.7,.2,1)'});
    }, options);

    return () => {
        lifetime.abort();
        cancelAnimationFrame(frame);
        reaction?.cancel();
    };
}
