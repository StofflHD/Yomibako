import { mount } from 'svelte';
import App from './App.svelte';
import '@fontsource/reggae-one/400.css';
import './app.css';
import { applyTheme } from './lib/theme.js';

applyTheme();
navigator.serviceWorker?.register('/sw.js').catch(() => {}); // fehlt ohne HTTPS
mount(App, { target: document.getElementById('app') });
