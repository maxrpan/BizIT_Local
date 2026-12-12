'use strict';

const reportMotion = matchMedia('(prefers-reduced-motion: reduce)');
const reportKinds = ['passport', 'matching', 'pilot', 'handoff'];
const visibleEmblemRatio = .6;
const emblemViewport = new IntersectionObserver(entries => {
    for (const entry of entries) entry.target.setVisible(entry.intersectionRatio >= visibleEmblemRatio);
}, {threshold:visibleEmblemRatio});

class ReportEmblem extends HTMLElement {
    connectedCallback() {
        const kind = this.getAttribute('kind');
        if (!reportKinds.includes(kind)) return;
        this.setAttribute('aria-hidden', 'true');
        if (!this.clip) {
            const path = '/static/report-art/' + kind;
            const still = new Image(192, 192);
            still.src = path + '.webp';
            still.alt = '';
            const clip = document.createElement('video');
            clip.width = clip.height = 192;
            clip.muted = clip.defaultMuted = clip.playsInline = true;
            clip.preload = 'none';
            this.clip = clip;
            this.append(still, clip);
            this.addEventListener('pointerenter', event => {
                if (event.pointerType === 'mouse') this.play();
            });
            clip.addEventListener('playing', () => this.setAttribute('data-playing', ''));
            clip.addEventListener('error', () => this.removeAttribute('data-playing'));
        }
        this.motion = new AbortController();
        reportMotion.addEventListener('change', () => this.setVisible(this.visible),
            {signal:this.motion.signal});
        emblemViewport.observe(this);
    }

    disconnectedCallback() {
        emblemViewport.unobserve(this);
        this.motion?.abort();
        this.setVisible(false);
    }

    setVisible(visible) {
        this.visible = visible;
        if (visible && !reportMotion.matches) this.play();
        else {
            this.clip?.pause();
            this.removeAttribute('data-playing');
        }
    }

    play() {
        if (!this.visible || reportMotion.matches || !this.clip.paused) return;
        if (!this.clip.src) this.clip.src = '/static/report-art/' + this.getAttribute('kind') + '.mp4';
        if (this.clip.ended) this.clip.currentTime = 0;
        this.clip.play().catch(() => this.removeAttribute('data-playing'));
    }
}

customElements.define('report-emblem', ReportEmblem);
