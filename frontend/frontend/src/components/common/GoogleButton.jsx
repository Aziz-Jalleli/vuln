import { useEffect, useRef } from 'react';
import { env } from '../../config/env';

let loader;
function loadGis() {
  loader ||= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = 'https://accounts.google.com/gsi/client';
    s.async = true;
    s.onload = resolve;
    s.onerror = reject;
    document.head.appendChild(s);
  });
  return loader;
}

/** Renders Google's own button when VITE_GOOGLE_CLIENT_ID is set; the ID token is verified by auth-service. */
export default function GoogleButton({ onCredential, onError }) {
  const box = useRef(null);
  useEffect(() => {
    if (!env.googleClientId) return;
    loadGis().then(() => {
      window.google.accounts.id.initialize({ client_id: env.googleClientId, callback: (r) => onCredential(r.credential) });
      window.google.accounts.id.renderButton(box.current, { theme: 'filled_black', size: 'large', width: 340, text: 'continue_with' });
    }).catch(() => onError?.('Google sign-in could not be loaded.'));
  }, [onCredential, onError]);
  if (!env.googleClientId) return null;
  return <div ref={box} style={{ minHeight: 44 }} />;
}
