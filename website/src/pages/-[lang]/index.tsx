import { createEffect } from 'solid-js'
import { definePage, defineRoute } from 'solid-file-router'
import { useInView } from 'unocss-preset-inview/runtime'

import { ArrowsSection } from '../../components/ArrowsSection'
import { CjkSection } from '../../components/CjkSection'
import { DesignSection } from '../../components/DesignSection'
import { FaqSection } from '../../components/FaqSection'
import { FeaturesSection } from '../../components/FeaturesSection'
import { HeroSection } from '../../components/HeroSection'
import { IconsSection } from '../../components/IconsSection'
import { InActionSection } from '../../components/InActionSection'
import { InstallSection } from '../../components/InstallSection'
import { NormalPresetSection } from '../../components/NormalPresetSection'
import { SiteFooter } from '../../components/SiteFooter'
import { SiteHeader } from '../../components/SiteHeader'
import { SpecimenSection } from '../../components/SpecimenSection'
import { TestimonialsSection } from '../../components/TestimonialsSection'
import { useFontReady } from '../../hooks/use-font-ready.tsx'
import { useSiteTheme } from '../../hooks/use-theme.tsx'

export const route = defineRoute({
  matchFilters: {
    lang: /^(en|zh-cn|zh-tw|ja|ko)$/i,
  },
  metadata: {
    title: 'Maple Mono — Smooth your agent flow',
  },
})

export default definePage(() => {
  const { theme, toggleTheme } = useSiteTheme()
  const fontReady = useFontReady()

  createEffect(
    () => fontReady(),
    (ready) => {
      if (typeof document === 'undefined' || !ready) {
        return
      }
      const [start, stop] = useInView({ once: true, threshold: 0.04 })
      start('[class*="inview-"]')
      return stop
    },
  )

  return (
    <div class="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme} toggleTheme={toggleTheme} />
      <main>
        {/* 01. Hero */}
        <HeroSection theme={theme} />
        {/* 02. In Action */}
        <InActionSection />
        {/* 02. Design (anatomy, distinction & glyph explorer) */}
        <DesignSection />
        {/* 04. Weight & Width */}
        <SpecimenSection />
        {/* 05. Ligatures */}
        <ArrowsSection />
        {/* 06. CJK */}
        <CjkSection />
        {/* 07. Nerd Fonts */}
        <IconsSection />
        {/* 08. Customize */}
        <NormalPresetSection />
        {/* 09. Compare */}
        <FeaturesSection />
        {/* 10. Community & FAQ */}
        <TestimonialsSection />
        <FaqSection />
        {/* 11. Get Font */}
        <InstallSection />
      </main>
      <SiteFooter />
    </div>
  )
})
