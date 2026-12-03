import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

export function GeneratedMarkdown({ children, className = '' }: { children: string; className?: string }) {
  return <div className={'generated-markdown ' + className}>
    <Markdown
      remarkPlugins={[remarkGfm]}
      skipHtml
      disallowedElements={['img']}
      components={{
        h1: ({ children }) => <h4>{children}</h4>,
        h2: ({ children }) => <h4>{children}</h4>,
        h3: ({ children }) => <h4>{children}</h4>,
        a: ({ children, href }) => href ? <a href={href} target="_blank" rel="noreferrer noopener">{children}</a> : <span>{children}</span>,
        table: ({ children }) => <div className="markdown-table-scroll"><table>{children}</table></div>,
      }}
    >{children}</Markdown>
  </div>
}
