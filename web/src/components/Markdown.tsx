import ReactMarkdown from 'react-markdown'
import remarkBreaks from 'remark-breaks'
import remarkGfm from 'remark-gfm'

/** The page doesn't draw LaTeX, which models sometimes write: "$24.5\text{ m}$" becomes "24.5 m". */
const plainMath = (text: string) =>
  text.replace(/\$([^$\n]*\\[^$\n]*)\$/g, (_, math: string) =>
    math
      .replace(/\\(?:text|mathrm)\{([^}]*)\}/g, '$1')
      .replace(/\\geq?\b/g, '≥')
      .replace(/\\leq?\b/g, '≤')
      .replace(/\\times\b/g, '×')
      .replace(/\^2/g, '²')
      .replace(/\\([%$])/g, '$1'),
  )

// Model output often relies on single line breaks, so they are kept as breaks.
export default function Markdown({ text }: { text: string }) {
  return (
    <div className="report">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkBreaks]}>{plainMath(text)}</ReactMarkdown>
    </div>
  )
}
