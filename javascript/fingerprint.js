/**
 * BrowserFingerprint - A lightweight, modern browser fingerprinting library
 * Computes a unique, stable device fingerprint based on browser environment entropy sources.
 */
(function (root, factory) {
    if (typeof define === 'function' && define.amd) {
        define([], factory);
    } else if (typeof module === 'object' && module.exports) {
        module.exports = factory();
    } else {
        root.BrowserFingerprint = factory();
    }
}(typeof self !== 'undefined' ? self : this, function () {
    'use strict';

    // Helper to guess brand from User Agent string (fallback)
    function guessBrandFromUA(ua) {
        if (/iphone|ipad|ipod/i.test(ua)) return 'Apple (iOS Device)';
        if (/macintosh/i.test(ua)) return 'Apple (Mac)';
        if (/samsung|sm-/i.test(ua)) return 'Samsung';
        if (/huawei|honor/i.test(ua)) return 'Huawei';
        if (/xiaomi|mi |redmi|poco/i.test(ua)) return 'Xiaomi';
        if (/oppo|cph/i.test(ua)) return 'Oppo';
        if (/vivo/i.test(ua)) return 'Vivo';
        if (/realme|rmx/i.test(ua)) return 'Realme';
        if (/oneplus/i.test(ua)) return 'OnePlus';
        if (/pixel/i.test(ua)) return 'Google Pixel';
        if (/asus/i.test(ua)) return 'Asus';
        if (/lenovo/i.test(ua)) return 'Lenovo';
        if (/nintendo/i.test(ua)) return 'Nintendo Switch';
        if (/xbox/i.test(ua)) return 'Xbox';
        if (/playstation/i.test(ua)) return 'PlayStation';
        if (/android/i.test(ua)) return 'Android Device (Generic)';
        if (/windows/i.test(ua)) return 'Windows PC';
        if (/linux/i.test(ua)) return 'Linux PC';
        return 'Unknown Device';
    }

    const BrowserFingerprint = {
        /**
         * Collects all entropy components from the browser environment.
         * Resolves asynchronosly because modern Client Hints API is promise-based.
         * @returns {Promise<Object>} Key-value pairs of entropy components.
         */
        getComponents: async function () {
            const components = {};

            // 1. User Agent & Basic Info
            const ua = navigator.userAgent || '';
            components.userAgent = ua;
            components.language = navigator.language || '';
            components.languages = (navigator.languages || []).join(',');
            components.platform = navigator.platform || '';

            // 2. Modern Client Hints (UA-CH) - Highly accurate for brand/model detection on modern Chromium browsers
            components.deviceBrand = '';
            components.deviceModel = '';
            components.devicePlatform = '';
            
            if (navigator.userAgentData) {
                try {
                    // Request high-entropy values (requires user permissions or secure context)
                    const highEntropy = await navigator.userAgentData.getHighEntropyValues([
                        'model',
                        'platformVersion',
                        'architecture',
                        'uaFullVersion'
                    ]);
                    components.deviceModel = highEntropy.model || '';
                    components.devicePlatform = `${navigator.userAgentData.platform} ${highEntropy.platformVersion || ''}`.trim();
                    
                    const brands = navigator.userAgentData.brands || [];
                    components.deviceBrand = brands.map(b => `${b.brand} (v${b.version})`).join(', ');
                } catch (e) {
                    // Fallback if rejected
                }
            }

            // Fallback: Guess device type/brand using RegEx if Client Hints returned empty
            if (!components.deviceBrand) {
                components.deviceBrand = guessBrandFromUA(ua);
            }

            // 3. Hardware Capabilities
            components.hardwareConcurrency = String(navigator.hardwareConcurrency || 0);
            components.deviceMemory = String(navigator.deviceMemory || 0); // e.g., 8 (GB)
            components.maxTouchPoints = String(navigator.maxTouchPoints || 0);

            // 4. Screen, Display & Ratio Details
            components.screenResolution = `${screen.width}x${screen.height}x${screen.colorDepth}`;
            components.availableResolution = `${screen.availWidth}x${screen.availHeight}`;
            components.devicePixelRatio = String(window.devicePixelRatio || 1);
            
            // Check HDR (High Dynamic Range) support
            try {
                components.hdrSupport = String(window.matchMedia('(dynamic-range: high)').matches);
            } catch (e) {
                components.hdrSupport = 'false';
            }

            // 5. Timezone & Locale Information
            try {
                components.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
            } catch (e) {
                components.timezone = '';
            }
            components.timezoneOffset = String(new Date().getTimezoneOffset());

            // 6. Features Support
            components.cookieEnabled = String(navigator.cookieEnabled || false);
            components.localStorage = String(typeof window.localStorage !== 'undefined');
            components.sessionStorage = String(typeof window.sessionStorage !== 'undefined');
            components.indexedDB = String(typeof window.indexedDB !== 'undefined');

            // 7. Canvas Fingerprinting (Stable 2D Rendering test)
            try {
                const canvas = document.createElement('canvas');
                canvas.width = 240;
                canvas.height = 60;
                const ctx = canvas.getContext('2d');
                if (ctx) {
                    ctx.textBaseline = 'top';
                    ctx.font = '14px Arial';
                    ctx.fillStyle = '#f60';
                    ctx.fillRect(0, 0, 100, 30);
                    ctx.fillStyle = '#069';
                    ctx.fillText('fp-v1-✓', 2, 15);
                    ctx.fillStyle = 'rgba(102,204,0,0.7)';
                    ctx.fillText('fp-v1-✓', 4, 17);
                    components.canvas = canvas.toDataURL();
                } else {
                    components.canvas = 'no-canvas-context';
                }
            } catch (e) {
                components.canvas = 'canvas-error';
            }

            // 8. WebGL GPU Fingerprinting (Unmasked Vendor & Renderer)
            try {
                const canvas = document.createElement('canvas');
                const gl = canvas.getContext('webgl') || canvas.getContext('experimental-webgl');
                if (gl) {
                    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                    if (dbg) {
                        components.webglVendor = String(gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) || '');
                        components.webglRenderer = String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '');
                    } else {
                        components.webglVendor = 'no-webgl-debug-info';
                        components.webglRenderer = 'no-webgl-debug-info';
                    }
                    components.webglVersion = String(gl.getParameter(gl.VERSION) || '');
                } else {
                    components.webglVendor = 'no-webgl';
                    components.webglRenderer = 'no-webgl';
                    components.webglVersion = 'no-webgl';
                }
            } catch (e) {
                components.webglVendor = 'webgl-error';
                components.webglRenderer = 'webgl-error';
                components.webglVersion = 'webgl-error';
            }

            // 9. Basic Audio Context fingerprint check (sample rate, etc.)
            try {
                const AudioContext = window.AudioContext || window.webkitAudioContext;
                if (AudioContext) {
                    const audioCtx = new AudioContext();
                    components.audioSampleRate = String(audioCtx.sampleRate);
                    components.audioState = String(audioCtx.state);
                    audioCtx.close();
                } else {
                    components.audioSampleRate = 'no-audio-context';
                }
            } catch (e) {
                components.audioSampleRate = 'audio-error';
            }

            return components;
        },

        /**
         * Generates a stable SHA-256 fingerprint hash asynchronously.
         * @returns {Promise<string>} The SHA-256 hex string representing the fingerprint.
         */
        get: async function () {
            const components = await this.getComponents();
            
            // Format components as a stable, sorted key-value string
            const sortedKeys = Object.keys(components).sort();
            const rawString = sortedKeys
                .map(key => `${key}:${components[key]}`)
                .join('||');

            // Compute SHA-256 using the Web Crypto API
            const encoder = new TextEncoder();
            const data = encoder.encode(rawString);
            
            try {
                const hashBuffer = await crypto.subtle.digest('SHA-256', data);
                const hashArray = Array.from(new Uint8Array(hashBuffer));
                const hashHex = hashArray
                    .map(b => b.toString(16).padStart(2, '0'))
                    .join('');
                return hashHex;
            } catch (e) {
                // Simple fallback hash function if Web Crypto API is unavailable/fails
                return this._simpleHash(rawString);
            }
        },

        /**
         * Fallback non-cryptographic string hashing function (murmur-like).
         * Used if crypto.subtle is not available.
         * @param {string} str - String to hash.
         * @returns {string} Hex hash string.
         * @private
         */
        _simpleHash: function (str) {
            let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
            for (let i = 0, ch; i < str.length; i++) {
                ch = str.charCodeAt(i);
                h1 = Math.imul(h1 ^ ch, 2654435761);
                h2 = Math.imul(h2 ^ ch, 1597334677);
            }
            h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
            h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
            
            const hash32_1 = (h1 >>> 0).toString(16).padStart(8, '0');
            const hash32_2 = (h2 >>> 0).toString(16).padStart(8, '0');
            return hash32_1 + hash32_2;
        }
    };

    return BrowserFingerprint;
}));
