import { useEffect, useState } from 'react'
import { api } from '../../api'
import { CtaBand, Eyebrow, Heading, Icon, Section } from '../../components/site'
import { fmtFee } from '../../components/ui'

const STAGES = ['PRC', 'CAF', 'CFAP', 'MSA']
const STAGE_NAMES = {
  PRC: 'Pre-Requisite Competencies',
  CAF: 'Certificate in Accounting and Finance',
  CFAP: 'Certified Finance and Accounting Professional',
  MSA: 'Multidisciplinary Case Study and Assessment',
}

const PILOT = [
  { icon: 'grad', title: 'Exam assistant', text: 'All eight CAF papers, from CAF-01 Financial Accounting and Reporting to CAF-08 Audit and Assurance Essentials, with practice questions and study plans.' },
  { icon: 'database', title: 'Knowledge base', text: 'Courses, fees, instructors and policies from IQSF, answering student and applicant questions.' },
  { icon: 'plug', title: 'Student sign-in', text: 'Students sign in with their IQSF ID, checked against IQSF\'s student system. Only enrolled courses unlock.' },
  { icon: 'support', title: 'Staff portal', text: 'IQSF staff review knowledge gaps, handle escalations and see how students use the assistant.' },
]

export default function Partners() {
  const [courses, setCourses] = useState(null)
  const [bundles, setBundles] = useState([])
  const [error, setError] = useState(false)
  const [stage, setStage] = useState('ALL')

  useEffect(() => {
    api('/api/public/courses').then(setCourses).catch(() => setError(true))
    api('/api/public/bundles').then(setBundles).catch(() => {})
  }, [])

  const shown = (courses || []).filter((c) => stage === 'ALL' || c.stage === stage)

  return (
    <>
      <Section className="pb-10 pt-24">
        <Eyebrow>Trusted partners</Eyebrow>
        <Heading as="h1" className="mt-4 max-w-3xl text-5xl md:text-6xl">
          Institutes building the future of student support with us.
        </Heading>
        <p className="mt-5 max-w-2xl text-lg text-sand">
          EduGreet works with any education institute. We start every partnership with a pilot on real courses
          and real student questions.
        </p>
      </Section>

      {/* IQSF */}
      <Section className="pt-0">
        <div className="paint overflow-hidden rounded-3xl border border-white/10">
          <div className="grid gap-10 p-8 md:grid-cols-[1.2fr_1fr] md:p-12">
            <div>
              <div className="flex items-center gap-4">
                <span className="grid h-16 w-16 place-items-center rounded-2xl bg-cream font-serif text-3xl font-medium text-ink-950">IQ</span>
                <div>
                  <span className="rounded-full bg-mint/90 px-2.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider text-ink-950">pilot partner</span>
                  <Heading as="h2" className="mt-2 text-4xl">IQ School of Finance</Heading>
                </div>
              </div>
              <p className="mt-6 max-w-lg leading-relaxed text-cream/85">
                IQ School of Finance (IQSF) is a Chartered Accountancy institute in Pakistan, teaching the full
                ICAP pathway from PRC to CFAP with experienced instructors. IQSF is EduGreet's first pilot partner:
                its students are the first to use the EduGreet exam assistant and student portal.
              </p>
              <a
                href="https://iqsf.pk"
                target="_blank"
                rel="noreferrer"
                className="mt-6 inline-flex items-center gap-2 text-sm text-mint hover:text-cream"
              >
                Visit iqsf.pk <Icon name="arrow" className="h-4 w-4" />
              </a>
            </div>
            <div className="glass grid grid-cols-2 gap-px overflow-hidden bg-white/10 p-0">
              {[
                ['21', 'CA courses'],
                ['4', 'CA stages'],
                ['2', 'pilot courses'],
                ['24/7', 'student help'],
              ].map(([n, l]) => (
                <div key={l} className="bg-ink-900/90 p-6">
                  <div className="font-serif text-4xl text-cream">{n}</div>
                  <div className="mt-1 font-mono text-xs text-dust">{l}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </Section>

      {/* What's in the pilot */}
      <Section className="pt-4">
        <Heading className="text-4xl">What IQSF students get</Heading>
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {PILOT.map((p) => (
            <div key={p.title} className="rounded-3xl border border-white/10 bg-ink-900/50 p-6">
              <Icon name={p.icon} className="h-6 w-6 text-mint" />
              <h3 className="mt-4 text-lg font-medium text-cream">{p.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-sand">{p.text}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* CA courses */}
      <Section>
        <div className="flex flex-wrap items-end justify-between gap-6">
          <div>
            <Eyebrow>IQSF on EduGreet</Eyebrow>
            <Heading className="mt-3 text-4xl md:text-5xl">Chartered Accountancy courses</Heading>
            <p className="mt-3 max-w-xl text-sand">
              The ICAP pathway taught at IQSF. Courses marked <span className="text-mint">exam assistant</span> already
              have EduGreet's AI tutor for enrolled students.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 rounded-2xl border border-white/10 p-1">
            {['ALL', ...STAGES].map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setStage(s)}
                className={`rounded-xl px-3.5 py-1.5 text-sm transition ${stage === s ? 'bg-cream text-ink-950' : 'text-sand hover:text-cream'}`}
              >
                {s === 'ALL' ? 'All' : s}
              </button>
            ))}
          </div>
        </div>

        {stage !== 'ALL' && <p className="mt-6 font-mono text-xs text-dust">{STAGE_NAMES[stage]}</p>}
        {error && <p className="mt-8 text-sand">Courses could not be loaded right now. Please try again shortly.</p>}
        {!courses && !error && <p className="mt-8 font-mono text-sm text-dust">Loading courses…</p>}

        <div className="mt-6 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {shown.map((c) => (
            <div key={c.code} className="flex flex-col rounded-3xl border border-white/10 bg-ink-900/50 p-6 transition hover:border-white/20">
              <div className="flex items-start justify-between gap-2">
                <span className="font-mono text-xs text-dust">
                  {c.code} · {c.stage}{c.group ? ` ${c.group}` : ''}
                </span>
                {c.has_material && (
                  <span className="whitespace-nowrap rounded-full bg-mint/15 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-mint">
                    exam assistant
                  </span>
                )}
              </div>
              <h3 className="mt-3 font-serif text-2xl leading-snug text-cream">{c.name}</h3>
              <p className="mt-2 text-sm text-sand">{c.instructors.join(', ')}</p>
              <div className="mt-auto flex items-center justify-between pt-5 text-sm">
                <span className="text-cream">{c.fee_pkr ? fmtFee(c.fee_pkr) : 'Fee on request'}</span>
                <a href={c.source_url} target="_blank" rel="noreferrer" className="text-xs text-dust hover:text-mint">
                  Course page ↗
                </a>
              </div>
            </div>
          ))}
        </div>

        {bundles.length > 0 && (stage === 'ALL' || bundles.some((b) => b.stage.startsWith(stage))) && (
          <div className="mt-14">
            <h3 className="font-serif text-3xl text-cream">Stage bundles</h3>
            <div className="mt-5 divide-y divide-white/10 rounded-3xl border border-white/10">
              {bundles
                .filter((b) => stage === 'ALL' || b.stage.startsWith(stage))
                .map((b) => (
                  <div key={b.name} className="flex flex-wrap items-center justify-between gap-3 px-6 py-4">
                    <div>
                      <div className="text-cream">{b.name}</div>
                      {b.prerequisite && <div className="mt-0.5 text-sm text-dust">{b.prerequisite}</div>}
                    </div>
                    <span className="font-mono text-sm text-cream">{b.fee_pkr ? fmtFee(b.fee_pkr) : 'Fee on request'}</span>
                  </div>
                ))}
            </div>
          </div>
        )}
      </Section>

      {/* Become a partner */}
      <Section>
        <div className="grid gap-8 rounded-3xl border border-dashed border-white/15 p-10 md:grid-cols-[1.5fr_1fr] md:items-center">
          <div>
            <Heading className="text-4xl">Your institute could be next.</Heading>
            <p className="mt-3 max-w-lg text-sand">
              Academies, colleges and universities: bring your courses and your student system, and we will set up
              a pilot with your own knowledge base, portals and branding.
            </p>
          </div>
          <ul className="space-y-2 text-sm text-cream/85">
            {['Your own knowledge base and branding', 'Connects to your student system', 'Staff review before students use it'].map((t) => (
              <li key={t} className="flex items-center gap-2"><Icon name="check" className="h-4 w-4 text-mint" /> {t}</li>
            ))}
          </ul>
        </div>
      </Section>

      <CtaBand />
    </>
  )
}
