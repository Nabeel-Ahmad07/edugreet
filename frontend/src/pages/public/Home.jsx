import { Link } from 'react-router-dom'
import {
  ChatCard,
  CtaBand,
  Eyebrow,
  GhostLink,
  Heading,
  Icon,
  PartnerStrip,
  PrimaryLink,
  Section,
  StatusTag,
} from '../../components/site'
import { CAPABILITIES, MODULES, STEPS, slug } from './content'

export default function Home() {
  return (
    <>
      {/* Hero */}
      <div className="mx-auto max-w-6xl px-3 pt-8 md:px-5">
        <div className="paint overflow-hidden rounded-3xl border border-white/10 shadow-2xl">
          <div className="grid items-center gap-10 px-7 py-16 md:grid-cols-[1.15fr_1fr] md:px-14 md:py-24">
            <div className="fade-up">
              <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-ink-950/40 py-1 pl-1 pr-3 text-xs text-cream/90 backdrop-blur">
                <span className="rounded-full bg-mint px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-ink-950">new</span>
                Exam preparation assistant now in pilot
              </span>
              <Heading as="h1" className="mt-6 text-5xl md:text-6xl">
                The AI front desk for education institutes.
              </Heading>
              <p className="mt-5 max-w-md text-lg text-cream/80">
                Answers every student, any hour, on any channel. Prepares them for exams. Hands the rest to your staff.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <PrimaryLink to="/how-it-works">See how it works <Icon name="arrow" className="h-4 w-4" /></PrimaryLink>
                <GhostLink to="/features" className="bg-ink-950/30 backdrop-blur">Explore features</GhostLink>
              </div>
            </div>
            <div className="fade-up flex justify-center [animation-delay:150ms] md:justify-end">
              <ChatCard />
            </div>
          </div>
        </div>
      </div>

      <PartnerStrip />

      {/* Problem */}
      <Section className="py-16">
        <div className="grid gap-8 md:grid-cols-2 md:items-end">
          <div>
            <Heading className="text-4xl">Students never stop asking.</Heading>
            <p className="mt-3 text-sand">Fees, batches, deadlines, “what does IAS 36 say?” at 2 a.m.</p>
          </div>
          <p className="text-sand md:text-right">
            Front desks answer the same questions all day, students wait for replies, and nobody sees which
            questions go unanswered. EduGreet takes the routine off your staff and gives every student a
            patient, accurate answer.
          </p>
        </div>
      </Section>

      {/* Core capabilities */}
      <Section className="pt-4">
        <Eyebrow>Core capabilities</Eyebrow>
        <Heading className="mt-3 max-w-2xl text-4xl md:text-5xl">One platform for every student conversation.</Heading>
        <div className="mt-12 grid gap-5 md:grid-cols-2">
          {CAPABILITIES.map((c) => (
            <div key={c.title} className="rounded-3xl border border-white/10 bg-ink-900/60 p-8 transition hover:border-white/20">
              <div className="grid h-11 w-11 place-items-center rounded-xl bg-mint/10 text-mint">
                <Icon name={c.icon} className="h-6 w-6" />
              </div>
              <h3 className="mt-6 font-serif text-2xl text-cream">{c.title}</h3>
              <p className="mt-3 leading-relaxed text-sand">{c.text}</p>
              <ul className="mt-5 space-y-2 text-sm text-cream/85">
                {c.points.map((p) => (
                  <li key={p} className="flex items-start gap-2">
                    <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-mint" /> {p}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      {/* Statement */}
      <Section>
        <div className="grid gap-8 md:grid-cols-[1.4fr_1fr] md:items-end">
          <Heading className="text-5xl md:text-6xl">
            Answers in seconds.
            <span className="block text-dust">Not office hours.</span>
          </Heading>
          <p className="text-sand">
            Every answer comes from your own material, shows where it came from, and is checked before the
            student sees it. When EduGreet is not sure, it says so and brings in a person.
          </p>
        </div>
        <div className="mt-10 flex flex-wrap gap-2.5">
          {['Available 24/7', 'Answers with sources', 'Checked against your material', 'Escalates to staff', 'Learns only with approval'].map((t, i) => (
            <span
              key={t}
              className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm ${i === 0 ? 'border-mint/30 bg-mint/10 text-mint' : 'border-white/10 text-cream/85'}`}
            >
              <Icon name="check" className="h-3.5 w-3.5" /> {t}
            </span>
          ))}
        </div>
      </Section>

      {/* All features */}
      <Section>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <Eyebrow>Everything in EduGreet</Eyebrow>
            <Heading className="mt-3 text-4xl md:text-5xl">Nine modules. One assistant.</Heading>
          </div>
          <Link to="/features" className="inline-flex items-center gap-2 text-sm text-mint hover:text-cream">
            All features <Icon name="arrow" className="h-4 w-4" />
          </Link>
        </div>
        <div className="mt-10 grid gap-px overflow-hidden rounded-3xl border border-white/10 bg-white/10 sm:grid-cols-2 lg:grid-cols-3">
          {MODULES.map((m) => (
            <Link
              key={m.name}
              to={`/features#${slug(m.name)}`}
              className="group bg-ink-950 p-6 transition hover:bg-ink-900"
            >
              <div className="flex items-center justify-between">
                <Icon name={m.icon} className="h-6 w-6 text-mint" />
                <StatusTag status={m.status} />
              </div>
              <h3 className="mt-5 text-lg font-medium text-cream">{m.name}</h3>
              <p className="mt-1 text-sm text-sand">{m.short}</p>
            </Link>
          ))}
        </div>
      </Section>

      {/* How it works teaser */}
      <Section>
        <Eyebrow>How it works</Eyebrow>
        <Heading className="mt-3 text-4xl md:text-5xl">Live in four steps.</Heading>
        <div className="mt-10 grid gap-5 md:grid-cols-4">
          {STEPS.map((s) => (
            <div key={s.n} className="border-t border-white/15 pt-5">
              <div className="font-mono text-sm text-mint">{s.n}</div>
              <h3 className="mt-2 font-serif text-xl text-cream">{s.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-sand">{s.text}</p>
            </div>
          ))}
        </div>
        <Link to="/how-it-works" className="mt-8 inline-flex items-center gap-2 text-sm text-mint hover:text-cream">
          Read the full walkthrough <Icon name="arrow" className="h-4 w-4" />
        </Link>
      </Section>

      <CtaBand />
    </>
  )
}

