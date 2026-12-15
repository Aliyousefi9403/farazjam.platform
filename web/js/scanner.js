// Camera QR scanning: native BarcodeDetector when available, otherwise jsQR.
// Phones only allow the camera on https:// or http://localhost — on plain http over WiFi
// use a USB/Bluetooth scanner (it types the code + Enter) or the phone's own camera app (URL-mode labels).
import { h } from './core.js';

let jsqrLoading = null;
function loadJsQR() {
  if (window.jsQR) return Promise.resolve();
  if (!jsqrLoading) {
    jsqrLoading = new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = '/vendor/jsQR.js'; s.onload = resolve; s.onerror = reject;
      document.head.appendChild(s);
    });
  }
  return jsqrLoading;
}

export function cameraSupported() {
  return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.isSecureContext);
}

// Returns { el, stop }. Calls onCode(text) for every new code (same code ignored for 2.5 s).
export async function startCamera(onCode) {
  const video = h('video', { playsinline: true, muted: true, autoplay: true });
  const el = h('div', { class: 'cam' }, video, h('div', { class: 'frame' }));
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false });
  video.srcObject = stream;
  await video.play().catch(() => {});
  let detector = null;
  if ('BarcodeDetector' in window) {
    try { detector = new window.BarcodeDetector({ formats: ['qr_code'] }); } catch (e) { detector = null; }
  }
  if (!detector) await loadJsQR();
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  let running = true;
  let last = '', lastAt = 0;
  async function tick() {
    if (!running) return;
    try {
      if (video.readyState >= 2) {
        let text = null;
        if (detector) {
          const codes = await detector.detect(video);
          if (codes.length) text = codes[0].rawValue;
        } else {
          const w = 480, hgt = Math.round(480 * (video.videoHeight / video.videoWidth || 0.75));
          canvas.width = w; canvas.height = hgt;
          ctx.drawImage(video, 0, 0, w, hgt);
          const img = ctx.getImageData(0, 0, w, hgt);
          const r = window.jsQR(img.data, w, hgt, { inversionAttempts: 'dontInvert' });
          if (r) text = r.data;
        }
        const now = Date.now();
        if (text && (text !== last || now - lastAt > 2500)) { last = text; lastAt = now; onCode(text); }
      }
    } catch (e) { /* keep scanning */ }
    setTimeout(tick, detector ? 150 : 220);
  }
  tick();
  return { el, stop() { running = false; stream.getTracks().forEach(t => t.stop()); } };
}
