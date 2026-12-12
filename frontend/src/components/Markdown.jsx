// Renders Markdown: study notes (.prose-notes) and AI answers (.prose-answer, with [n] source markers).
import ReactMarkdown from 'react-markdown'
import remarkBreaks from 'remark-breaks'
import remarkGfm from 'remark-gfm'

const gfm = [remarkGfm, { singleTilde: false }]
const components = {
  table: ({ node: _node, ...props }) => (
    <div className="my-3 overflow-x-auto">
      <table {...props} />
    </div>
  ),
  a: ({ node: _node, ...props }) => <a target="_blank" rel="noreferrer" {...props} />,
}

export function Markdown({ children }) {
  return (
    <div className="prose-notes">
      <ReactMarkdown remarkPlugins={[gfm, remarkBreaks]} components={components}>{String(children || '')}</ReactMarkdown>
    </div>
  )
}

// Turns "[1]" in text into a small source marker.
function rehypeCitations() {
  const walk = (node) => {
    if (!node.children) return
    node.children = node.children.flatMap((c) => {
      if (c.type !== 'text') {
        walk(c)
        return [c]
      }
      return c.value.split(/(\[\d+\])/).filter(Boolean).map((v) =>
        /^\[\d+\]$/.test(v)
          ? { type: 'element', tagName: 'sup', properties: { className: ['cite'] }, children: [{ type: 'text', value: v.slice(1, -1) }] }
          : { type: 'text', value: v },
      )
    })
  }
  return walk
}

// An AI answer: paragraphs, lists, **bold**, tables and [n] source markers.
export function AnswerText({ text }) {
  return (
    <div className="prose-notes prose-answer">
      <ReactMarkdown remarkPlugins={[gfm, remarkBreaks]} rehypePlugins={[rehypeCitations]} components={components}>
        {String(text || '')}
      </ReactMarkdown>
    </div>
  )
}
