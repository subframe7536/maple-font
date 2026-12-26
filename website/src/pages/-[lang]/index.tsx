import { createEffect, onCleanup } from 'solid-js'
import { definePage, defineRoute } from 'solid-file-router'
import { useInView } from 'unocss-preset-inview/runtime'

import { ArrowsSection } from '../../components/ArrowsSection'
import { CjkSection } from '../../components/CjkSection'
import { FaqSection } from '../../components/FaqSection'
import { FeaturesSection } from '../../components/FeaturesSection'
import { GlyphsSection } from '../../components/GlyphsSection'
import { HeroSection } from '../../components/HeroSection'
import { IconsSection } from '../../components/IconsSection'
import { InstallSection } from '../../components/InstallSection'
import { NormalPresetSection } from '../../components/NormalPresetSection'
import { SiteFooter } from '../../components/SiteFooter'
import { SiteHeader } from '../../components/SiteHeader'
import { SpecimenSection } from '../../components/SpecimenSection'
import { TestimonialsSection } from '../../components/TestimonialsSection'
import { WhySection } from '../../components/WhySection'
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
      const [start, stop] = useInView({ once: true, threshold: 0.08 })
      start('[class*="inview-"]')
      onCleanup(stop)
    },
  )

  return (
    <div class="min-h-screen bg-[var(--bg)] text-[var(--ink)]">
      <SiteHeader theme={theme} toggleTheme={toggleTheme} />
      <main>
        {/* 1. Hero */}
        <HeroSection theme={theme} />
        {/* 2. Why Another Font? */}
        <WhySection />
        {/* 3. Distinct Glyphs, Smooth Design (01) */}
        <GlyphsSection />
        {/* 4. Variable Weight, Three Widths (02) */}
        <SpecimenSection />
        {/* 5. Smart Ligatures, Large Variety (incl. Special & Infinite Arrows) */}
        <ArrowsSection />
        {/* 6. Beautiful Icons, Embrace Modernity */}
        <IconsSection />
        {/* 7. 2:1 CJK Alignment */}
        <CjkSection />
        {/* 8. Your Favor, Your Font (incl. Normal Preset) */}
        <NormalPresetSection />
        {/* 9. Comparison & Live Preview */}
        <FeaturesSection />
        {/* 10. Testimonials */}
        <TestimonialsSection />
        {/* 11. FAQ */}
        <FaqSection />
        {/* Get Font quick install anchor */}
        <InstallSection />
      </main>
      <SiteFooter />
    </div>
  )
})
