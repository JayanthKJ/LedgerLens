import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion, useScroll, useTransform } from 'framer-motion'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import Lenis from 'lenis'
import {
  ArrowDown,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  FileSearch,
  GitFork,
  Layers,
  Lock,
  LogIn,
  ScanText,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { LanguageSelector } from '@/components/common/LanguageSelector'
import { LedgerLogo } from '@/components/common/LedgerLogo'
import {
  MagneticButton,
  TiltCard3D,
} from '@/components/common/MotionPrimitives'
import { ThemeToggle } from '@/components/common/ThemeToggle'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'

gsap.registerPlugin(ScrollTrigger)

interface WorkflowStep {
  step: number
  title: string
  short: string
  description: string
  artifact: string
  route: string
  cta: string
  icon: typeof UploadCloud
  badgeClass: string
}

const WORKFLOW_STEPS: WorkflowStep[] = [
  {
    step: 1,
    title: 'Upload',
    short: 'Ingest & Deduplicate',
    description:
      'Ingest digital PDFs, scanned invoices, POs, GRNs, and bank statements with SHA-256 checksum deduplication.',
    artifact: 'POST /api/v1/documents/upload',
    route: '/documents',
    cta: 'Open Ingestion Desk',
    icon: UploadCloud,
    badgeClass: 'border-sky-500/35 bg-sky-500/10 text-sky-700 dark:border-cyan-400/35 dark:text-cyan-300',
  },
  {
    step: 2,
    title: 'OCR',
    short: 'Page & Row Anchors',
    description:
      'Extract raw text from native PDFs and scanned images while preserving page numbers and statement row locators.',
    artifact: 'Page + Row Evidence Locators',
    route: '/documents',
    cta: 'View Processed Docs',
    icon: ScanText,
    badgeClass: 'border-blue-500/35 bg-blue-500/10 text-blue-700 dark:border-blue-400/35 dark:text-blue-300',
  },
  {
    step: 3,
    title: 'AI Extraction',
    short: 'Structured Schemas',
    description:
      'Normalize counterparties, PO references, line items, dates, currencies, and bank narration into typed records.',
    artifact: 'GET /api/v1/documents/{id}/extraction',
    route: '/documents/review',
    cta: 'Inspect Extractions',
    icon: Cpu,
    badgeClass: 'border-indigo-500/35 bg-indigo-500/10 text-indigo-700 dark:border-indigo-400/35 dark:text-indigo-300',
  },
  {
    step: 4,
    title: 'Validation',
    short: 'Null & Schema Guards',
    description:
      'Never guess missing fields: null currencies or ambiguous amounts automatically trigger Needs Review status.',
    artifact: 'PATCH /api/v1/records/{id}',
    route: '/documents/review',
    cta: 'Review Flagged Fields',
    icon: ShieldAlert,
    badgeClass: 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:border-amber-400/35 dark:text-amber-300',
  },
  {
    step: 5,
    title: 'Record Linking',
    short: 'Evidence Traceability',
    description:
      'Link Purchase Orders to GRNs, Invoices, and Delivery Notes with explainable reasons and confidence scores.',
    artifact: 'GET /api/v1/links/suggestions',
    route: '/relationships',
    cta: 'Explore 3D Graph',
    icon: GitFork,
    badgeClass: 'border-violet-500/35 bg-violet-500/10 text-violet-700 dark:border-violet-400/35 dark:text-violet-300',
  },
  {
    step: 6,
    title: 'Reconciliation',
    short: 'Split & Partial Matching',
    description:
      'Match bank statement credits to invoices deterministically, supporting partial payments and allocation ceilings.',
    artifact: 'POST /api/v1/reconciliation/run',
    route: '/reconciliation',
    cta: 'Open Reconciliation',
    icon: Layers,
    badgeClass: 'border-sky-500/35 bg-sky-500/10 text-sky-700 dark:border-cyan-400/35 dark:text-cyan-300',
  },
  {
    step: 7,
    title: 'Human Verification',
    short: 'Audit-Safe Approval',
    description:
      'Pending allocations never alter confirmed receivables until a human reviewer explicitly approves or rejects them.',
    artifact: 'POST /api/v1/verification/{id}/approve',
    route: '/reconciliation',
    cta: 'Verify Pending Queue',
    icon: ShieldCheck,
    badgeClass: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/35 dark:text-emerald-300',
  },
  {
    step: 8,
    title: 'Financial Intelligence',
    short: 'Live Receivables & PDF',
    description:
      'Query confirmed paid vs. outstanding balances, open discrepancies, chronological timelines, and PDF audit packs.',
    artifact: 'GET /api/v1/dashboard/summary',
    route: '/dashboard',
    cta: 'Open Dashboard',
    icon: BarChart3,
    badgeClass: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:border-emerald-400/35 dark:text-emerald-300',
  },
]

const STORY_CHAPTERS = [
  {
    eyebrow: '01 · INGESTION & OCR SCAN',
    title: 'Scattered PDFs Enter One Unified Pipeline',
    body: 'Purchase Orders, Invoices, GRNs, and Bank Statements stream into LedgerLens with cryptographic SHA-256 deduplication and row-level OCR scan anchors.',
    accent: 'text-blue-600 dark:text-blue-300',
    glow: 'from-blue-500/12 via-transparent to-transparent',
    route: '/documents',
    cta: 'Explore Document Ingestion',
  },
  {
    eyebrow: '02 · EVIDENCE GRAPH LINKING',
    title: 'Connected Lineage Without Black Boxes',
    body: 'Purchase Orders link to Goods Receipts and Invoices via verifiable rules, surfacing missing delivery notes and confidence scores across 3D node clusters.',
    accent: 'text-cyan-700 dark:text-cyan-300',
    glow: 'from-cyan-500/12 via-transparent to-transparent',
    route: '/relationships',
    cta: 'Explore Evidence Graph',
  },
  {
    eyebrow: '03 · RECONCILIATION & HUMAN GATE',
    title: 'Partial Payments Matched, Never Auto-Guessed',
    body: 'Bank transactions map deterministically to invoices while ambiguous matches glow amber in the Human Verification Queue until an operator approves.',
    accent: 'text-violet-700 dark:text-violet-300',
    glow: 'from-violet-500/12 via-transparent to-transparent',
    route: '/reconciliation',
    cta: 'Open Reconciliation',
  },
]

export function LandingPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const prefersReduced = useReducedMotion()
  const { setSceneMode, scrollProgressRef } = useSceneTheme()
  const [activeStepIdx, setActiveStepIdx] = React.useState(0)

  const pageRef = React.useRef<HTMLDivElement>(null)
  const workflowRef = React.useRef<HTMLElement>(null)

  const { scrollYProgress } = useScroll()
  const { scrollYProgress: wfProgress } = useScroll({
    target: workflowRef,
    offset: ['start 80%', 'end 30%'],
  })
  const progressScale = useTransform(wfProgress, [0, 1], [0.05, 1])

  React.useEffect(() => {
    setSceneMode('home')
    scrollProgressRef.current = 0
  }, [setSceneMode, scrollProgressRef])

  React.useEffect(() => {
    return scrollYProgress.on('change', (v) => {
      scrollProgressRef.current = v
    })
  }, [scrollYProgress, scrollProgressRef])

  // Lenis smooth scroll + GSAP ScrollTrigger sequence
  React.useEffect(() => {
    if (prefersReduced || !pageRef.current) return

    const lenis = new Lenis({
      duration: 1.05,
      smoothWheel: true,
    })

    let rafId = 0
    const onRaf = (time: number) => {
      lenis.raf(time)
      ScrollTrigger.update()
      rafId = requestAnimationFrame(onRaf)
    }
    rafId = requestAnimationFrame(onRaf)

    const ctx = gsap.context(() => {
      gsap.utils.toArray<HTMLElement>('.gsap-reveal').forEach((el) => {
        gsap.fromTo(
          el,
          { opacity: 0, y: 28 },
          {
            opacity: 1,
            y: 0,
            duration: 0.65,
            ease: 'power3.out',
            scrollTrigger: {
              trigger: el,
              start: 'top 84%',
              once: true,
            },
          },
        )
      })
    }, pageRef)

    return () => {
      cancelAnimationFrame(rafId)
      ctx.revert()
      lenis.destroy()
    }
  }, [prefersReduced])

  const scrollToWorkflow = () => {
    workflowRef.current?.scrollIntoView({
      behavior: prefersReduced ? 'auto' : 'smooth',
    })
  }

  const activeStep = WORKFLOW_STEPS[activeStepIdx]

  return (
    <div
      ref={pageRef}
      className="min-h-screen relative z-10 text-on-surface overflow-x-hidden"
    >
      {/* Top Glass Header */}
      <header className="sticky top-0 z-40 border-b border-outline-variant bg-surface/80 dark:bg-[#05070D]/75 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 h-16 flex items-center justify-between gap-3">
          <Link to="/" className="shrink-0">
            <LedgerLogo
              size="sm"
              subtitle={t('common.brandTagline')}
            />
          </Link>

          <nav
            aria-label="Landing navigation"
            className="hidden md:flex items-center gap-6 text-sm font-label text-on-surface-muted"
          >
            <button
              type="button"
              onClick={scrollToWorkflow}
              className="hover:text-primary transition-colors cursor-pointer"
            >
              {t('landing.pipeline')}
            </button>
            <a href="#preview" className="hover:text-primary transition-colors">
              {t('landing.preview')}
            </a>
            <a href="#security" className="hover:text-primary transition-colors">
              {t('landing.security')}
            </a>
            <Link to="/login" className="hover:text-primary transition-colors">
              {t('landing.sellerPortal')}
            </Link>
          </nav>

          <div className="flex items-center gap-2">
            <LanguageSelector compact />
            <ThemeToggle compact />
            <Link to="/login" className="hidden sm:inline-block">
              <Button variant="outline" size="sm">
                <LogIn className="w-4 h-4" aria-hidden="true" />
                <span>{t('landing.signIn')}</span>
              </Button>
            </Link>
            <MagneticButton>
              <Button size="sm" onClick={() => navigate('/dashboard')}>
                <span>{t('landing.openDashboard')}</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Button>
            </MagneticButton>
          </div>
        </div>
      </header>

      <main>
        {/* Scene 1: Hero */}
        <section className="min-h-[88vh] flex items-center py-12 lg:py-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 w-full grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <motion.div
            initial={prefersReduced ? false : { opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
            className="lg:col-span-7 glass-surface hairline-gradient rounded-2xl p-6 sm:p-10 flex flex-col gap-6"
          >
            <div className="inline-flex items-center gap-2 self-start px-3.5 py-1.5 rounded-full border border-blue-500/30 bg-blue-500/10 text-blue-700 dark:border-blue-400/35 dark:text-cyan-300 font-mono text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>{t('landing.heroBadge')}</span>
            </div>

            <h1 className="font-display font-extrabold text-3xl sm:text-5xl lg:text-[3.4rem] leading-[1.12] tracking-tight text-on-surface">
              {t('landing.heroTitlePre')}{' '}
              <span className="bg-gradient-to-r from-blue-600 via-cyan-600 to-violet-600 dark:from-blue-400 dark:via-cyan-300 dark:to-violet-400 bg-clip-text text-transparent">
                {t('landing.heroTitleAccent')}
              </span>
            </h1>

            <p className="font-body text-base sm:text-lg text-on-surface-muted max-w-xl leading-relaxed">
              {t('landing.heroSubtitle')}
            </p>

            <div className="flex flex-wrap items-center gap-3.5 pt-1">
              <MagneticButton>
                <Button
                  size="lg"
                  variant="outline"
                  onClick={scrollToWorkflow}
                  className="border-blue-500/35 dark:border-cyan-400/40 bg-surface-elevated/80 dark:bg-slate-950/60 text-blue-700 dark:text-cyan-200 hover:bg-blue-500/10 dark:hover:bg-cyan-500/15"
                >
                  <span>{t('landing.explorePipeline')}</span>
                  <ArrowDown className="w-4 h-4" aria-hidden="true" />
                </Button>
              </MagneticButton>

              <MagneticButton>
                <Button size="lg" onClick={() => navigate('/dashboard')}>
                  <span>{t('landing.openDashboard')}</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Button>
              </MagneticButton>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-4 border-t border-outline-variant">
              <div className="flex items-center gap-2.5 text-xs text-on-surface-muted">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <span>{t('landing.pillarMath')}</span>
              </div>
              <div className="flex items-center gap-2.5 text-xs text-on-surface-muted">
                <ShieldCheck className="w-4 h-4 text-blue-600 dark:text-cyan-400 shrink-0" />
                <span>{t('landing.pillarHuman')}</span>
              </div>
              <div className="flex items-center gap-2.5 text-xs text-on-surface-muted">
                <GitFork className="w-4 h-4 text-violet-600 dark:text-violet-400 shrink-0" />
                <span>{t('landing.pillarLineage')}</span>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Continuous Scroll Story Chapters */}
      <section className="py-10 space-y-20 lg:space-y-32">
        {STORY_CHAPTERS.map((ch, idx) => (
          <div
            key={ch.eyebrow}
            className="max-w-7xl mx-auto px-4 sm:px-8 flex gsap-reveal"
          >
            <div
              className={cn(
                'w-full max-w-xl glass-surface hairline-gradient rounded-2xl p-7 sm:p-8 space-y-4 bg-gradient-to-br',
                ch.glow,
                idx % 2 === 1 ? 'ml-auto' : 'mr-auto',
              )}
            >
              <span className={cn('font-mono text-xs tracking-widest', ch.accent)}>
                {ch.eyebrow}
              </span>
              <h2 className="font-display font-bold text-2xl sm:text-3xl text-on-surface">
                {ch.title}
              </h2>
              <p className="font-body text-sm sm:text-base text-on-surface-muted leading-relaxed">
                {ch.body}
              </p>
              <div className="pt-1">
                <Link to={ch.route}>
                  <Button variant="outline" size="sm">
                    <span>{ch.cta}</span>
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </Button>
                </Link>
              </div>
            </div>
          </div>
        ))}
      </section>

      {/* 8-Step Animated Workflow */}
      <section id="workflow" ref={workflowRef} className="py-20 lg:py-28 relative">
        <div className="max-w-7xl mx-auto px-4 sm:px-8">
          <div className="gsap-reveal flex flex-col md:flex-row md:items-end justify-between gap-6 mb-10">
            <div>
              <span className="font-mono text-xs uppercase tracking-widest text-primary">
                {t('landing.pipelineEyebrow')}
              </span>
              <h2 className="font-display font-bold text-3xl sm:text-4xl text-on-surface mt-2">
                {t('landing.pipelineHeading')}
              </h2>
            </div>
          </div>

          <div className="hidden lg:block relative h-1 bg-outline-variant rounded-full mb-8 overflow-hidden">
            <motion.div
              style={{
                scaleX: prefersReduced ? 1 : progressScale,
                transformOrigin: 'left center',
              }}
              className="h-full w-full bg-gradient-to-r from-blue-500 via-cyan-400 to-violet-400 rounded-full"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {WORKFLOW_STEPS.map((item, idx) => {
              const Icon = item.icon
              const isActive = idx === activeStepIdx
              return (
                <button
                  key={item.step}
                  type="button"
                  onClick={() => setActiveStepIdx(idx)}
                  className={cn(
                    'text-left glass-surface rounded-xl p-5 transition-all duration-200 cursor-pointer group flex flex-col justify-between gap-4',
                    isActive
                      ? 'border-cyan-400/60 shadow-[0_0_28px_-8px_rgba(34,211,238,0.45)]'
                      : 'hover:border-cyan-400/35',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-on-surface-muted">
                      0{item.step} / 08
                    </span>
                    <div
                      className={cn(
                        'w-9 h-9 rounded-lg border flex items-center justify-center transition-transform duration-200 group-hover:scale-105',
                        item.badgeClass,
                      )}
                    >
                      <Icon className="w-4 h-4" aria-hidden="true" />
                    </div>
                  </div>
                  <div>
                    <h3 className="font-headline font-semibold text-base text-on-surface">
                      {item.title}
                    </h3>
                    <p className="font-body text-xs text-on-surface-muted mt-1">
                      {item.short}
                    </p>
                  </div>
                </button>
              )
            })}
          </div>

          <motion.div
            key={activeStep.step}
            initial={prefersReduced ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
            className="mt-6 glass-surface hairline-gradient rounded-xl p-6 sm:p-8 flex flex-col lg:flex-row lg:items-center justify-between gap-6"
          >
            <div className="flex items-start gap-4 max-w-2xl">
              <div
                className={cn(
                  'w-12 h-12 rounded-xl border flex items-center justify-center shrink-0',
                  activeStep.badgeClass,
                )}
              >
                <activeStep.icon className="w-6 h-6" aria-hidden="true" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="font-mono text-xs text-primary">
                    STAGE 0{activeStep.step}
                  </span>
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-surface-container-low border border-outline-variant text-on-surface-muted">
                    {activeStep.artifact}
                  </span>
                </div>
                <h3 className="font-display font-bold text-xl text-on-surface mt-1.5">
                  {activeStep.title} — {activeStep.short}
                </h3>
                <p className="font-body text-sm text-on-surface-muted mt-1.5 leading-relaxed">
                  {activeStep.description}
                </p>
              </div>
            </div>

            <Link to={activeStep.route} className="shrink-0">
              <Button size="lg">
                <span>{activeStep.cta}</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Button>
            </Link>
          </motion.div>
        </div>
      </section>

      {/* Product Preview Showcase (Canonical Contract Architecture) */}
      <section id="preview" className="py-16 gsap-reveal">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 space-y-6">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div>
              <span className="font-mono text-xs uppercase tracking-widest text-primary">
                {t('landing.previewEyebrow')}
              </span>
              <h2 className="font-display font-bold text-2xl sm:text-3xl text-on-surface mt-1.5">
                {t('landing.previewHeading')}
              </h2>
            </div>
            <Badge tone="primary" className="self-start md:self-auto font-mono">
              OpenAPI v1.0-mvp · PostgreSQL Decimal Math
            </Badge>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <TiltCard3D
              glowColor="rgba(59, 130, 246, 0.22)"
              className="p-6 flex flex-col justify-between gap-5"
            >
              <div className="space-y-3">
                <div className="w-10 h-10 rounded-lg bg-blue-500/12 border border-blue-500/30 flex items-center justify-center text-blue-600 dark:text-blue-300">
                  <FileSearch className="w-5 h-5" aria-hidden="true" />
                </div>
                <h3 className="font-headline font-semibold text-lg text-on-surface">
                  Document AI &amp; Field Evidence
                </h3>
                <p className="font-body text-sm text-on-surface-muted">
                  Inspect side-by-side PDF previews with extracted line items,
                  confidence telemetry, and human field edits.
                </p>
              </div>
              <Link
                to="/documents"
                className="inline-flex items-center gap-1.5 text-sm font-label text-primary hover:underline"
              >
                <span>{t('nav.documents')}</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(16, 185, 129, 0.2)"
              className="p-6 flex flex-col justify-between gap-5"
            >
              <div className="space-y-3">
                <div className="w-10 h-10 rounded-lg bg-emerald-500/12 border border-emerald-500/30 flex items-center justify-center text-emerald-700 dark:text-emerald-300">
                  <ShieldCheck className="w-5 h-5" aria-hidden="true" />
                </div>
                <h3 className="font-headline font-semibold text-lg text-on-surface">
                  Split-Payment Reconciliation
                </h3>
                <p className="font-body text-sm text-on-surface-muted">
                  Trace partial settlements, inspect match reasons, and gate
                  balance updates behind explicit human verification.
                </p>
              </div>
              <Link
                to="/reconciliation"
                className="inline-flex items-center gap-1.5 text-sm font-label text-emerald-700 dark:text-emerald-300 hover:underline"
              >
                <span>{t('nav.reconciliation')}</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(139, 92, 246, 0.22)"
              className="p-6 flex flex-col justify-between gap-5"
            >
              <div className="space-y-3">
                <div className="w-10 h-10 rounded-lg bg-violet-500/12 border border-violet-500/30 flex items-center justify-center text-violet-700 dark:text-violet-300">
                  <GitFork className="w-5 h-5" aria-hidden="true" />
                </div>
                <h3 className="font-headline font-semibold text-lg text-on-surface">
                  3D Evidence Relationship Graph
                </h3>
                <p className="font-body text-sm text-on-surface-muted">
                  Navigate PO → GRN → Invoice ← Bank Transaction lineages in
                  interactive 3D space backed by backend graph links.
                </p>
              </div>
              <Link
                to="/relationships"
                className="inline-flex items-center gap-1.5 text-sm font-label text-violet-700 dark:text-violet-300 hover:underline"
              >
                <span>{t('nav.evidenceGraph')}</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
            </TiltCard3D>
          </div>
        </div>
      </section>

      {/* Security & Deterministic Trust Section */}
      <section id="security" className="py-16 gsap-reveal">
        <div className="max-w-7xl mx-auto px-4 sm:px-8">
          <div className="glass-surface hairline-gradient rounded-2xl p-6 sm:p-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-5 space-y-3">
              <div className="inline-flex items-center gap-2 font-mono text-xs text-emerald-700 dark:text-emerald-300">
                <Lock className="w-4 h-4" aria-hidden="true" />
                <span>{t('landing.securityEyebrow')}</span>
              </div>
              <h2 className="font-display font-bold text-2xl sm:text-3xl text-on-surface">
                {t('landing.securityHeading')}
              </h2>
              <p className="font-body text-sm text-on-surface-muted leading-relaxed">
                {t('landing.securityBody')}
              </p>
            </div>
            <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-4">
              {[
                {
                  title: 'Null-Currency Guard',
                  desc: 'Records missing explicit source currency remain in Needs Review and never enter reconciliation.',
                },
                {
                  title: 'SHA-256 Checksums',
                  desc: 'Duplicate uploads are deterministically detected and prevented at ingestion.',
                },
                {
                  title: '9-Guard Exact Reference',
                  desc: 'Auto-confirmation fires only when invoice ID, currency, direction, and balance fit all checks.',
                },
                {
                  title: 'Append-Only Audit Trail',
                  desc: 'Human edits preserve original AI extractions, page/row citations, and approval events.',
                },
              ].map((g) => (
                <div
                  key={g.title}
                  className="rounded-xl border border-outline-variant bg-surface-container-low/65 p-4 space-y-1.5"
                >
                  <p className="font-headline font-semibold text-sm text-on-surface">
                    {g.title}
                  </p>
                  <p className="font-body text-xs text-on-surface-muted leading-relaxed">
                    {g.desc}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-outline-variant py-8 px-4 sm:px-8 bg-surface/80 dark:bg-[#05070D]/75 backdrop-blur-md">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-on-surface-muted">
          <LedgerLogo size="sm" />
          <div className="flex flex-wrap items-center gap-5">
            <Link to="/login" className="hover:text-primary">
              {t('landing.signIn')}
            </Link>
            <Link to="/dashboard" className="hover:text-primary">
              {t('nav.overview')}
            </Link>
            <Link to="/reports" className="hover:text-primary">
              {t('nav.reports')}
            </Link>
            <Link to="/settings" className="hover:text-primary">
              {t('nav.settings')}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
