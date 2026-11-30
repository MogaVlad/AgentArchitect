import ReactMarkdown from 'react-markdown'
import remarkBreaks from 'remark-breaks'
import remarkGfm from 'remark-gfm'

// Model output often relies on single line breaks, so they are kept as breaks.
export default function Markdown({ text }: { text: string }) {
  return (
    <div className="report">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkBreaks]}>{text}</ReactMarkdown>
    </div>
  )
}
