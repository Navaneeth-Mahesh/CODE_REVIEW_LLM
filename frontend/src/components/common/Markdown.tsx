import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface Props { children: string; onPath?: (path: string, line?: number) => void; paths?: Set<string> }

/** Model output is untrusted: raw HTML is ignored, images are never loaded and link targets stay visible. */
export function Markdown({ children, onPath, paths }: Props) {
  return (
    <div className="prose-cc">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ alt }) => <span className="text-muted">[image: {alt}]</span>,
          a: ({ href, children }) => <span>{children} <span className="text-muted">({href})</span></span>,
          code: ({ className, children }) => {
            const text = String(children);
            const match = /^([^\s:]+)(?::(\d+)(?:-\d+)?)?$/.exec(text);
            if (!className && match && paths?.has(match[1]) && onPath) {
              return <button className="link-path path" onClick={() => onPath(match[1], match[2] ? Number(match[2]) : undefined)}>{text}</button>;
            }
            return <code className={className}>{children}</code>;
          },
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
