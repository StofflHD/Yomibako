import { mount } from 'svelte';
import App from './App.svelte';
import '@fontsource/m-plus-rounded-1c/400.css';
import '@fontsource/m-plus-rounded-1c/700.css';
import '@fontsource/reggae-one/400.css';
import './app.css';
import { applyTheme } from './lib/theme.js';

applyTheme();
navigator.serviceWorker?.register('/sw.js').catch(() => {}); // fehlt ohne HTTPS
mount(App, { target: document.getElementById('app') });
