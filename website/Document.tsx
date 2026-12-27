import { HydrationScript } from '@solidjs/web'
import type { JSX } from '@solidjs/web'

import { BASE_PATH, ROUTER_BASE, withBase } from './src/lib/base-path'

const THEME_INIT = `(function(){try{var d=window.matchMedia('(prefers-color-scheme: dark)').matches;document.documentElement.classList.toggle('dark',d);document.documentElement.style.colorScheme=d?'dark':'light';var base=${JSON.stringify(BASE_PATH)};var rbase=${JSON.stringify(ROUTER_BASE)};var p=location.pathname||'/';if(rbase&&(p===rbase||p===base)){p='/'}else if(rbase&&p.indexOf(base)===0){p='/'+p.slice(base.length)}var seg=(p.split('/')[1]||'').toLowerCase();var map={'zh-cn':'zh-CN','zh-tw':'zh-TW','ja':'ja','ko':'ko','en':'en'};var lang=map[seg]||'en';document.documentElement.lang=lang;if(lang!=='en'){var link=document.createElement('link');link.id='maple-cjk-subset';link.rel='stylesheet';link.href=base+'fonts/cjk-'+seg+'.css';document.head.appendChild(link)}}catch(e){}})()`

export default function Document(props: { children?: JSX.Element }): JSX.Element {
  return (
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <link rel="icon" href={withBase('/favicon.svg')} type="image/svg+xml" />
        <link
          rel="preload"
          href={withBase('/fonts/MapleMono[wght]-VF.woff2')}
          as="font"
          type="font/woff2"
          crossorigin="anonymous"
        />
        <link
          rel="preload"
          href={withBase('/fonts/MapleMono-Italic[wght]-VF.woff2')}
          as="font"
          type="font/woff2"
          crossorigin="anonymous"
        />
        <link rel="stylesheet" href={withBase('/fonts/cjk-shared.css')} />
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
