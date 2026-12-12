// The study material for one chapter: notes, formulas, worked examples, exam-style questions.
import { Link } from 'react-router-dom'
import { Badge, Card } from '../../components/ui'
import { Markdown } from '../../components/Markdown'

function Section({ id, title, children, count }) {
  return (
    <Card id={id} className="scroll-mt-4">
      <h2 className="text-lg font-semibold text-slate-900">
        {title}
        {count ? <span className="ml-2 text-sm font-normal text-slate-500">{count}</span> : null}
      </h2>
      <div className="mt-3">{children}</div>
    </Card>
  )
}

function Reveal({ label, children }) {
  return (
    <details className="mt-3 rounded-lg border border-slate-200">
      <summary className="cursor-pointer px-3 py-2 text-sm font-medium text-brand-700">{label}</summary>
      <div className="border-t border-slate-200 px-3 py-3">{children}</div>
    </details>
  )
}

const TONE = { easy: 'green', medium: 'amber', hard: 'red' }
const list = 'list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-slate-700'
const item = 'border-t border-slate-200 pt-4 first:border-0 first:pt-0'

export default function ChapterNotes({ m }) {
  return (
    <div className="space-y-4">
      <Section title="Overview">
        <Markdown>{m.summary}</Markdown>
        {m.learning_outcomes.length > 0 && (
          <Reveal label="What you need to learn (ICAP syllabus)">
            <ul className={list}>{m.learning_outcomes.map((o) => <li key={o}>{o}</li>)}</ul>
          </Reveal>
        )}
      </Section>

      {m.sections.map((s, i) => (
        <Section key={s.id} title={`${i + 1}. ${s.heading}`}>
          <Markdown>{s.content}</Markdown>
        </Section>
      ))}

      <Section title="Key terms" count={m.key_terms.length}>
        <dl className="space-y-2 text-sm leading-relaxed">
          {m.key_terms.map((k) => (
            <div key={k.term}>
              <dt className="inline font-semibold text-slate-900">{k.term}: </dt>
              <dd className="inline text-slate-700">{k.definition}</dd>
            </div>
          ))}
        </dl>
      </Section>

      {m.formulas_and_formats.length > 0 && (
        <Section title="Formulas and formats" count={m.formulas_and_formats.length}>
          <div className="space-y-4">
            {m.formulas_and_formats.map((f) => (
              <div key={f.name} className={item}>
                <div className="font-medium text-slate-900">{f.name}</div>
                <div className="text-xs text-slate-500">{f.when_to_use}</div>
                <div className="mt-1.5"><Markdown>{f.content}</Markdown></div>
              </div>
            ))}
          </div>
        </Section>
      )}

      <Section title="Worked examples" count={m.worked_examples.length}>
        <div className="space-y-5">
          {m.worked_examples.map((e, i) => (
            <div key={e.id} className={item}>
              <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-900">
                Example {i + 1} <Badge tone={TONE[e.difficulty] || 'slate'}>{e.difficulty}</Badge>
              </div>
              <Markdown>{e.question}</Markdown>
              <Reveal label="Show solution">
                <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-700">
                  {e.solution_steps.map((s, j) => <li key={j}><Markdown>{s}</Markdown></li>)}
                </ol>
                <div className="mt-3 rounded-lg bg-brand-50 px-3 py-2">
                  <div className="text-xs font-semibold uppercase tracking-wide text-brand-700">Answer</div>
                  <Markdown>{e.final_answer}</Markdown>
                </div>
              </Reveal>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Common mistakes" count={m.common_mistakes.length}>
        <ul className="space-y-3 text-sm leading-relaxed">
          {m.common_mistakes.map((c) => (
            <li key={c.mistake}>
              <div className="text-rose-700">✗ {c.mistake}</div>
              <div className="text-emerald-700">✓ {c.correct_way}</div>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Exam tips">
        <ul className={list}>{m.exam_tips.map((t) => <li key={t}>{t}</li>)}</ul>
      </Section>

      <Section title="Exam-style written questions" count={m.written_questions.length}>
        <div className="space-y-5">
          {m.written_questions.map((w, i) => (
            <div key={w.id} className={item}>
              <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-900">
                Question {i + 1} <Badge tone="slate">{w.marks} marks</Badge>
              </div>
              <Markdown>{w.question}</Markdown>
              <Link to={`/student/assistant?mark=${m.topic_id}/${w.id}`} className="mt-2 inline-block text-sm font-medium text-brand-700 hover:underline">✎ Write an answer and get it marked</Link>
              <Reveal label="Show model answer and marks">
                <Markdown>{w.model_answer}</Markdown>
                <div className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">How the marks are given</div>
                <ul className="mt-1 divide-y divide-slate-200 text-sm text-slate-700">
                  {w.marking_points.map((p, j) => (
                    <li key={j} className="flex justify-between gap-4 py-1.5">
                      <span>{p.point}</span>
                      <span className="shrink-0 text-slate-500">{p.marks}</span>
                    </li>
                  ))}
                </ul>
              </Reveal>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Sources">
        <p className="mb-2 text-xs text-slate-500">EduGreet study notes based on these public sources. Not yet checked by IQSF.</p>
        <ul className={list}>
          {m.sources.map((s) => (
            <li key={s.id}>
              <a href={s.url} target="_blank" rel="noreferrer" className="text-brand-600 hover:underline">{s.title}</a>
              <span className="text-slate-500"> ({s.publisher})</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  )
}
