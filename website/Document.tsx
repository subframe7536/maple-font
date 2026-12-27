import { HydrationScript } from '@solidjs/web'
import type { JSX } from '@solidjs/web'
import { For } from 'solid-js'

import { BASE_PATH, ROUTER_BASE, withBase } from './src/lib/base-path'
import {
  HREFLANG_LINKS,
  SITE_TITLE,
  SITE_URL,
  buildSoftwareApplicationJsonLd,
} from './src/lib/seo'

const THEME_INIT = `(function(){try{var d=window.matchMedia('(prefers-color-scheme: dark)').matches;document.documentElement.classList.toggle('dark',d);document.documentElement.style.colorScheme=d?'dark':'light';var base=${JSON.stringify(BASE_PATH)};var rbase=${JSON.stringify(ROUTER_BASE)};var p=location.pathname||'/';if(rbase&&(p===rbase||p===base)){p='/'}else if(rbase&&p.indexOf(base)===0){p='/'+p.slice(base.length)}var seg=(p.split('/')[1]||'').toLowerCase();var map={'zh-cn':'zh-CN','zh-tw':'zh-TW','ja':'ja','ko':'ko','en':'en'};var lang=map[seg]||'en';document.documentElement.lang=lang;if(lang!=='en'){var link=document.createElement('link');link.id='maple-cjk-subset';link.rel='stylesheet';link.href=base+'fonts/cjk-'+seg+'.css';document.head.appendChild(link)}}catch(e){}})()`

const SOFTWARE_APP_JSON_LD = buildSoftwareApplicationJsonLd()

export default function Document(props: { children?: JSX.Element }): JSX.Element {
  return (
    <html lang="en">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <meta name="robots" content="index, follow" />
        <meta name="theme-color" content="#f7f5f0" media="(prefers-color-scheme: light)" />
        <meta name="theme-color" content="#161513" media="(prefers-color-scheme: dark)" />
        <link rel="icon" href={withBase('/favicon.svg')} type="image/svg+xml" />
        <link rel="license" href={withBase('/OFL.txt')} />
        <link rel="alternate" type="text/plain" href={withBase('/llms.txt')} title="LLM Guide" />
        <For each={HREFLANG_LINKS}>
          {(item) => <link rel="alternate" hreflang={item.hreflang} href={`${SITE_URL}${item.path}`} />}
        </For>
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
        <title>{SITE_TITLE}</title>
        <script type="application/ld+json" innerHTML={SOFTWARE_APP_JSON_LD} />
        <script>{THEME_INIT}</script>
        <HydrationScript />
      </head>
      <body>{props.children}</body>
    </html>
  )
}
