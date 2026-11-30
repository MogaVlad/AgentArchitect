/** A prompt template as written, with its {{DATA}} slot marked: that's where the engineer pastes. */
export default function TemplateText({ text, className = '' }: { text: string; className?: string }) {
  const parts = text.split(/(\{\{\w+\}\})/)
  return (
    <pre className={`template-pre ${className}`}>
      {parts.map((part, i) =>
        /^\{\{\w+\}\}$/.test(part) ? (
          <mark key={i} className="slot" title="The pasted data goes here">
            {part}
          </mark>
        ) : (
          part
        ),
      )}
    </pre>
  )
}
