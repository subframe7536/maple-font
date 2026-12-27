import { HydrationScript } from '@solidjs/web'
import type { JSX } from '@solidjs/web'

const THEME_INIT = `(function(){try{var d=window.matchMedia('(prefers-color-scheme: dark)').matches;document.documentElement.classList.toggle('dark',d);document.documentElement.style.colorScheme=d?'dark':'light';var seg=(location.pathname.split('/')[1]||'').toLowerCase();var map={'zh-cn':'zh-CN','zh-tw':'zh-TW','ja':'ja','ko':'ko','en':'en'};var lang=map[seg]||'en';document.documentElement.lang=lang;if(lang!=='en'){var link=document.createElement('link');link.id='maple-cjk-subset';link.rel='stylesheet';link.href='/fonts/cjk-'+seg+'.css';document.head.appendChild(link)}}catch(e){}})()`

export default function Document(props: { children?: JSX.Element }): JSX.Element {
  return (
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
        <link
          rel="preload"
          href="/fonts/MapleMono[wght]-VF.woff2"
          as="font"
          type="font/woff2"
          crossorigin="anonymous"
        />
        <link
          rel="preload"
          href="/fonts/MapleMono-Italic[wght]-VF.woff2"
          as="font"
          type="font/woff2"
          crossorigin="anonymous"
        />
        <link rel="stylesheet" href="/fonts/cjk-shared.css" />
        <title>Maple Mono — Smooth your agent flow</title>
        <meta
          name="description"
          content="Open-source variable monospace font with rounded glyphs, smart ligatures, infinite arrows, Nerd Font icons, and 2:1 CJK alignment."
        />
        <script>{THEME_INIT}</script>
        <HydrationScript />
      </head>
      <body>{props.children}</body>
    </html>
  )
}
