import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion, useScroll, useTransform } from 'framer-motion'
import {
  ArrowDown,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  FileCheck2,
  FileSearch,
  GitFork,
  Layers,
  LogIn,
  ScanText,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
} from 'lucide-react'
import {
  MagneticButton,
  TiltCard3D,
} from '@/components/common/MotionPrimitives'
import { Button } from '@/components/ui/button'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'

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
    badgeClass: 'border-cyan-400/35 bg-cyan-500/10 text-cyan-300',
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
    badgeClass: 'border-sky-400/35 bg-sky-500/10 text-sky-300',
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
    badgeClass: 'border-indigo-400/35 bg-indigo-500/10 text-indigo-300',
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
    badgeClass: 'border-amber-400/35 bg-amber-500/10 text-amber-300',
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
    badgeClass: 'border-violet-400/35 bg-violet-500/10 text-violet-300',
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
    badgeClass: 'border-cyan-400/35 bg-cyan-500/10 text-cyan-300',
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
    badgeClass: 'border-emerald-400/35 bg-emerald-500/10 text-emerald-300',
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
    badgeClass: 'border-emerald-400/35 bg-emerald-500/10 text-emerald-300',
  },
]

const STORY_CHAPTERS = [
  {
    eyebrow: '01 · INGESTION & OCR SCAN',
    title: 'Scattered PDFs Enter One Unified Pipeline',
    body: 'Purchase Orders, Invoices, GRNs, and Bank Statements stream into LedgerLens with cryptographic SHA-256 deduplication and row-level OCR scan anchors.',
    accent: 'text-indigo-300',
    glow: 'from-indigo-500/10 via-transparent to-transparent',
    route: '/documents',
    cta: 'Explore Document Ingestion',
  },
  {
    eyebrow: '02 · EVIDENCE GRAPH LINKING',
    title: 'Connected Lineage Without Black Boxes',
    body: 'Purchase Orders link to Goods Receipts and Invoices via verifiable rules, surfacing missing delivery notes and confidence scores across 3D node clusters.',
    accent: 'text-cyan-300',
    glow: 'from-cyan-500/10 via-transparent to-transparent',
    route: '/relationships',
    cta: 'Explore Evidence Graph',
  },
  {
    eyebrow: '03 · RECONCILIATION & HUMAN GATE',
    title: 'Partial Payments Matched, Never Auto-Guessed',
    body: 'Bank transactions map deterministically to invoices while ambiguous matches glow amber in the Human Verification Queue until an operator approves.',
    accent: 'text-emerald-300',
    glow: 'from-emerald-500/10 via-transparent to-transparent',
    route: '/reconciliation',
    cta: 'Open Reconciliation',
  },
]

export function LandingPage() {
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

  const scrollToWorkflow = () => {
    workflowRef.current?.scrollIntoView({
      behavior: prefersReduced ? 'auto' : 'smooth',
    })
  }

  const activeStep = WORKFLOW_STEPS[activeStepIdx]

  return (
    <div
      ref={pageRef}
      className="min-h-screen relative z-10 text-slate-100 overflow-x-hidden"
    >
      {/* Top Glass Header */}
      <header className="sticky top-0 z-40 border-b border-cyan-400/10 bg-[#040712]/55 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2.5 group">
            <div className="w-9 h-9 rounded-lg bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center text-cyan-300 glow-cyan">
              <FileCheck2 className="w-5 h-5" aria-hidden="true" />
            </div>
            <div className="flex flex-col">
              <span className="font-headline font-bold tracking-tight text-base text-white">
                LedgerLens
              </span>
              <span className="font-mono text-[10px] uppercase tracking-widest text-cyan-400/80">
                Evidence Intelligence
              </span>
            </div>
          </Link>

          <nav
            aria-label="Landing navigation"
            className="hidden md:flex items-center gap-7 text-sm font-label text-slate-300"
          >
            <button
              type="button"
              onClick={scrollToWorkflow}
              className="hover:text-cyan-300 transition-colors cursor-pointer"
            >
              8-Step Pipeline
            </button>
            <Link
              to="/login"
              className="hover:text-cyan-300 transition-colors"
            >
              Seller Portal
            </Link>
          </nav>

          <div className="flex items-center gap-3">
            <Link to="/login" className="hidden sm:inline-block">
              <Button variant="outline" size="sm">
                <LogIn className="w-4 h-4" aria-hidden="true" />
                <span>Sign In</span>
              </Button>
            </Link>
            <MagneticButton>
              <Button onClick={() => navigate('/dashboard')}>
                <span>Open Dashboard</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Button>
            </MagneticButton>
          </div>
        </div>
      </header>

      {/* Scene 1: Hero */}
      <section className="min-h-[88vh] flex items-center py-14 lg:py-20">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 w-full grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <motion.div
            initial={prefersReduced ? false : { opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
            className="lg:col-span-7 glass-surface rounded-2xl p-7 sm:p-10 flex flex-col gap-6 border-cyan-400/20"
          >
            <div className="inline-flex items-center gap-2 self-start px-3.5 py-1.5 rounded-full border border-cyan-400/30 bg-cyan-500/10 text-cyan-300 font-mono text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <span>AI Financial Document Intelligence &amp; Reconciliation</span>
            </div>

            <h1 className="font-display font-extrabold text-4xl sm:text-5xl lg:text-[3.4rem] leading-[1.08] tracking-tight text-white">
              Financial Intelligence.{' '}
              <span className="bg-gradient-to-r from-cyan-300 via-sky-300 to-emerald-300 bg-clip-text text-transparent">
                Backed by Evidence.
              </span>
            </h1>

            <p className="font-body text-base sm:text-lg text-slate-300/95 max-w-xl leading-relaxed">
              Transform scattered financial documents into connected, verified,
              and actionable financial intelligence.
            </p>

            <div className="flex flex-wrap items-center gap-4 pt-1">
              <MagneticButton>
                <Button
                  size="lg"
                  variant="outline"
                  onClick={scrollToWorkflow}
                  className="border-cyan-400/40 bg-slate-950/60 text-cyan-200 hover:bg-cyan-500/15 hover:border-cyan-300"
                >
                  <span>Explore LedgerLens</span>
                  <ArrowDown className="w-4 h-4" aria-hidden="true" />
                </Button>
              </MagneticButton>

              <MagneticButton>
                <Button size="lg" onClick={() => navigate('/dashboard')}>
                  <span>Open Dashboard</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Button>
              </MagneticButton>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-4 border-t border-slate-800/80">
              <div className="flex items-center gap-2.5 text-xs text-slate-300">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>Deterministic Ledger Math</span>
              </div>
              <div className="flex items-center gap-2.5 text-xs text-slate-300">
                <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
                <span>Human-Gated Approvals</span>
              </div>
              <div className="flex items-center gap-2.5 text-xs text-slate-300">
                <GitFork className="w-4 h-4 text-indigo-400 shrink-0" />
                <span>PO → GRN → Invoice → Bank</span>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Continuous Scroll Story Chapters (No Hard Cuts) */}
      <section className="py-10 space-y-24 lg:space-y-36">
        {STORY_CHAPTERS.map((ch, idx) => (
          <div
            key={ch.eyebrow}
            className="max-w-7xl mx-auto px-5 sm:px-8 flex"
          >
            <motion.div
              initial={prefersReduced ? false : { opacity: 0, y: 26 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.35 }}
              transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
              className={cn(
                'w-full max-w-xl glass-surface rounded-2xl p-7 sm:p-8 space-y-4 bg-gradient-to-br',
                ch.glow,
                idx % 2 === 1 ? 'ml-auto' : 'mr-auto',
              )}
            >
              <span className={cn('font-mono text-xs tracking-widest', ch.accent)}>
                {ch.eyebrow}
              </span>
              <h2 className="font-display font-bold text-2xl sm:text-3xl text-white">
                {ch.title}
              </h2>
              <p className="font-body text-sm sm:text-base text-slate-300 leading-relaxed">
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
            </motion.div>
          </div>
        ))}
      </section>

      {/* 8-Step Animated Workflow */}
      <section id="workflow" ref={workflowRef} className="py-24 lg:py-32 relative">
        <div className="max-w-7xl mx-auto px-5 sm:px-8">
          <motion.div
            initial={prefersReduced ? false : { opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.45 }}
            className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-10"
          >
            <div>
              <span className="font-mono text-xs uppercase tracking-widest text-cyan-400">
                End-to-End Evidence Pipeline
              </span>
              <h2 className="font-display font-bold text-3xl sm:text-4xl text-white mt-2">
                Eight Auditable Stages from Raw PDF to Verified Ledger
              </h2>
            </div>
            <p className="font-body text-sm text-slate-300 max-w-md">
              Select any stage below to inspect how LedgerLens transforms
              unstructured files while preserving field-level source citations.
            </p>
          </motion.div>

          <div className="hidden lg:block relative h-1 bg-slate-800/80 rounded-full mb-8 overflow-hidden">
            <motion.div
              style={{
                scaleX: prefersReduced ? 1 : progressScale,
                transformOrigin: 'left center',
              }}
              className="h-full w-full bg-gradient-to-r from-cyan-400 via-indigo-400 to-emerald-400 rounded-full"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {WORKFLOW_STEPS.map((item, idx) => {
              const Icon = item.icon
              const isActive = idx === activeStepIdx
              return (
                <motion.button
                  key={item.step}
                  type="button"
                  initial={prefersReduced ? false : { opacity: 0, y: 18 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, amount: 0.2 }}
                  transition={{
                    duration: 0.35,
                    delay: prefersReduced ? 0 : idx * 0.04,
                  }}
                  onClick={() => setActiveStepIdx(idx)}
                  className={cn(
                    'text-left glass-surface rounded-xl p-5 transition-all duration-200 cursor-pointer group flex flex-col justify-between gap-4',
                    isActive
                      ? 'border-cyan-400/60 shadow-[0_0_28px_-8px_rgba(34,211,238,0.45)]'
                      : 'hover:border-cyan-400/35',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-slate-400">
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
                    <h3 className="font-headline font-semibold text-base text-white">
                      {item.title}
                    </h3>
                    <p className="font-body text-xs text-slate-400 mt-1">
                      {item.short}
                    </p>
                  </div>
                </motion.button>
              )
            })}
          </div>

          <motion.div
            key={activeStep.step}
            initial={prefersReduced ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
            className="mt-6 glass-surface rounded-xl p-6 sm:p-8 border-cyan-400/30 flex flex-col lg:flex-row lg:items-center justify-between gap-6"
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
                  <span className="font-mono text-xs text-cyan-300">
                    STAGE 0{activeStep.step}
                  </span>
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                    {activeStep.artifact}
                  </span>
                </div>
                <h3 className="font-display font-bold text-xl text-white mt-1.5">
                  {activeStep.title} — {activeStep.short}
                </h3>
                <p className="font-body text-sm text-slate-300 mt-1.5 leading-relaxed">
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

      {/* Architecture Showcase */}
      <section className="py-16">
        <div className="max-w-7xl mx-auto px-5 sm:px-8 grid grid-cols-1 md:grid-cols-3 gap-6">
          <TiltCard3D
            glowColor="rgba(34, 211, 238, 0.2)"
            className="p-6 flex flex-col justify-between gap-5"
          >
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-cyan-500/15 border border-cyan-400/30 flex items-center justify-center text-cyan-300">
                <FileSearch className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="font-headline font-semibold text-lg text-white">
                Document AI &amp; Field Evidence
              </h3>
              <p className="font-body text-sm text-slate-300">
                Inspect side-by-side PDF previews with extracted line items,
                confidence telemetry, and non-destructive human field edits.
              </p>
            </div>
            <Link
              to="/documents"
              className="inline-flex items-center gap-1.5 text-sm font-label text-cyan-300 hover:text-cyan-200"
            >
              <span>Open Documents</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
          </TiltCard3D>

          <TiltCard3D
            glowColor="rgba(16, 185, 129, 0.2)"
            className="p-6 flex flex-col justify-between gap-5"
          >
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-emerald-500/15 border border-emerald-400/30 flex items-center justify-center text-emerald-300">
                <ShieldCheck className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="font-headline font-semibold text-lg text-white">
                Split-Payment Reconciliation
              </h3>
              <p className="font-body text-sm text-slate-300">
                Trace partial settlements, inspect match reasons, and gate
                every balance update behind explicit human verification.
              </p>
            </div>
            <Link
              to="/reconciliation"
              className="inline-flex items-center gap-1.5 text-sm font-label text-emerald-300 hover:text-emerald-200"
            >
              <span>Open Reconciliation</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
          </TiltCard3D>

          <TiltCard3D
            glowColor="rgba(129, 140, 248, 0.2)"
            className="p-6 flex flex-col justify-between gap-5"
          >
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-indigo-500/15 border border-indigo-400/30 flex items-center justify-center text-indigo-300">
                <GitFork className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="font-headline font-semibold text-lg text-white">
                3D Evidence Relationship Graph
              </h3>
              <p className="font-body text-sm text-slate-300">
                Navigate PO → GRN → Invoice ← Bank Transaction lineages in
                interactive 3D space backed directly by backend graph links.
              </p>
            </div>
            <Link
              to="/relationships"
              className="inline-flex items-center gap-1.5 text-sm font-label text-indigo-300 hover:text-indigo-200"
            >
              <span>Open Evidence Graph</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
          </TiltCard3D>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-cyan-400/10 py-8 px-5 sm:px-8 bg-[#040712]/60 backdrop-blur-md">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <FileCheck2 className="w-4 h-4 text-cyan-400" aria-hidden="true" />
            <span className="font-mono">
              LedgerLens · Evidence-Backed Financial Reconciliation
            </span>
          </div>
          <div className="flex items-center gap-5">
            <Link to="/login" className="hover:text-cyan-300">
              Seller Login
            </Link>
            <Link to="/dashboard" className="hover:text-cyan-300">
              Dashboard
            </Link>
            <Link to="/reports" className="hover:text-cyan-300">
              Reports &amp; Audit
            </Link>
            <Link to="/settings" className="hover:text-cyan-300">
              Settings
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
