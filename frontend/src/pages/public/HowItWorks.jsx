import { CtaBand, Eyebrow, Heading, Icon, Section } from '../../components/site'
import { STEPS } from './content'

const PIPELINE = [
  { icon: 'chat', title: 'Understand', text: 'Works out what the student wants: information, their own data, exam help or a person.' },
  { icon: 'shield', title: 'Check access', text: 'Confirms who is asking and that they are allowed to see the answer.' },
  { icon: 'database', title: 'Search your material', text: 'Searches by meaning and by exact terms, in the right course only. Tries again if results are weak.' },
  { icon: 'spark', title: 'Write the answer', text: 'Writes a clear answer from the sources it found, with numbered references.' },
  { icon: 'check', title: 'Double-check', text: 'A second pass removes any sentence the sources do not support, and scores confidence.' },
  { icon: 'support', title: 'Reply or hand over', text: 'Sends the answer, or tells the student honestly and passes the question to staff.' },
]

const ROLES = [
  {
    icon: 'grad',
    who: 'Students',
    text: 'Sign in with their institute ID. Ask questions, practise, see weak topics and follow a study plan, for their own courses only.',
  },
  {
    icon: 'support',
    who: 'Staff',
    text: 'Handle escalations, review knowledge gaps, approve new answers and see how students use the assistant, within their department.',
  },
  {
    icon: 'shield',
    who: 'Administrators',
    text: 'Manage users and permissions, connect institute systems and check the tamper-evident audit log.',
  },
]

export default function HowItWorks() {
  return (
    <>
      <Section className="pb-12 pt-24">
        <Eyebrow>How it works</Eyebrow>
        <Heading as="h1" className="mt-4 max-w-3xl text-5xl md:text-6xl">
          Set up once. Students get help from day one.
        </Heading>
        <p className="mt-5 max-w-2xl text-lg text-sand">
          EduGreet plugs into the systems and material your institute already has. No new logins for students,
          no retraining for staff.
        </p>
      </Section>

      {/* Steps */}
      <Section className="pt-4">
        <div className="space-y-4">
          {STEPS.map((s) => (
            <div key={s.n} className="grid items-center gap-6 rounded-3xl border border-white/10 bg-ink-900/50 p-8 md:grid-cols-[auto_1fr_auto]">
              <div className="font-serif text-6xl leading-none text-mint/80">{s.n}</div>
              <div>
                <h2 className="font-serif text-3xl text-cream">{s.title}</h2>
                <p className="mt-2 max-w-2xl leading-relaxed text-sand">{s.text}</p>
              </div>
              <span className="w-fit rounded-full border border-white/10 px-3 py-1 font-mono text-xs text-sand">{s.detail}</span>
            </div>
          ))}
        </div>
      </Section>

      {/* Pipeline */}
      <Section>
        <div className="grid gap-8 md:grid-cols-[1fr_1.2fr] md:items-end">
          <div>
            <Eyebrow>Behind every answer</Eyebrow>
            <Heading className="mt-3 text-4xl md:text-5xl">Grounded answers. Never guesses.</Heading>
          </div>
          <p className="text-sand">
            Each question goes through the same six steps in a few seconds. The student sees the answer, its
            sources and how confident EduGreet is.
          </p>
        </div>
        <ol className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {PIPELINE.map((p, i) => (
            <li key={p.title} className="relative rounded-3xl border border-white/10 bg-ink-900/50 p-6">
              <div className="flex items-center justify-between">
                <span className="grid h-10 w-10 place-items-center rounded-xl bg-mint/10 text-mint">
                  <Icon name={p.icon} className="h-5 w-5" />
                </span>
                <span className="font-mono text-xs text-dust">step {i + 1}</span>
              </div>
              <h3 className="mt-5 text-lg font-medium text-cream">{p.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-sand">{p.text}</p>
            </li>
          ))}
        </ol>
      </Section>

      {/* Learning loop */}
      <Section>
        <div className="paint overflow-hidden rounded-3xl border border-white/10 p-8 md:p-14">
          <div className="grid gap-10 md:grid-cols-2 md:items-center">
            <div>
              <Eyebrow>Self-improving, with people in charge</Eyebrow>
              <Heading className="mt-3 text-4xl">Every unanswered question makes it better.</Heading>
              <p className="mt-4 text-cream/80">
                Questions EduGreet cannot answer are saved and grouped into themes. Staff write the answer once,
                approve it, and from then on every student gets it.
              </p>
            </div>
            <div className="glass p-5 font-mono text-[13px]">
              {[
                ['question', '"Are classes recorded?"', 'text-cream'],
                ['confidence', 'low → logged as a knowledge gap', 'text-amber-200'],
                ['staff', 'writes and approves an answer', 'text-cream'],
                ['knowledge base', 'updated', 'text-mint'],
                ['next student', 'answered, high confidence', 'text-mint'],
              ].map(([k, v, cls]) => (
                <div key={k} className="flex gap-3 border-b border-white/5 py-2 last:border-0">
                  <span className="w-28 shrink-0 text-dust">{k}</span>
                  <span className={cls}>{v}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </Section>

      {/* Roles */}
      <Section>
        <Eyebrow>Who uses it</Eyebrow>
        <Heading className="mt-3 text-4xl md:text-5xl">A view for everyone.</Heading>
        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {ROLES.map((r) => (
            <div key={r.who} className="rounded-3xl border border-white/10 bg-ink-900/50 p-7">
              <Icon name={r.icon} className="h-6 w-6 text-mint" />
              <h3 className="mt-5 font-serif text-2xl text-cream">{r.who}</h3>
              <p className="mt-2 text-sm leading-relaxed text-sand">{r.text}</p>
            </div>
          ))}
        </div>
      </Section>

      <CtaBand />
    </>
  )
}
