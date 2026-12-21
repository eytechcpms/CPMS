import React, { useEffect, useState } from 'react';
import { Languages } from 'lucide-react';
import { getLang, setLang } from './hinglish';

/** EN / Hindi switch (the Hindi text is the Roman-script glossary in hinglish.js). Its own text is never translated (data-no-translate). */
export default function LangToggle({ className = '' }) {
  const [lang, setL] = useState(getLang());
  useEffect(() => {
    const on = (e) => setL(e.detail);
    window.addEventListener('cpms-lang', on);
    return () => window.removeEventListener('cpms-lang', on);
  }, []);
  const hi = lang === 'hi';
  return (
    <button type="button" data-no-translate onClick={() => setLang(hi ? 'en' : 'hi')} aria-pressed={hi}
            title={hi ? 'Switch to English' : 'Hindi mein dekhein'}
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold transition ${hi ? 'border-[#f26522] bg-[#fff4ee] text-[#c2410c]' : 'border-slate-300 bg-white text-[#0d2a44] hover:bg-slate-50'} ${className}`}>
      <Languages className="w-3.5 h-3.5" aria-hidden="true" />
      <span className={hi ? 'opacity-50' : ''}>EN</span>
      <span aria-hidden="true" className="relative inline-block h-3.5 w-6 rounded-full bg-slate-200">
        <span className={`absolute top-0.5 h-2.5 w-2.5 rounded-full transition-all ${hi ? 'left-3 bg-[#f26522]' : 'left-0.5 bg-[#0d2a44]'}`} />
      </span>
      <span className={hi ? '' : 'opacity-50'}>Hindi</span>
    </button>
  );
}
