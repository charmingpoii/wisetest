import type { ReactNode } from 'react';
import './index.css';

interface ContentPanelProps {
  title?: ReactNode;
  extra?: ReactNode;
  children: ReactNode;
  flush?: boolean;
  className?: string;
}

export default function ContentPanel({ title, extra, children, flush = false, className }: ContentPanelProps) {
  const classes = ['content-panel', flush && 'content-panel-flush', className].filter(Boolean).join(' ');

  return (
    <section className={classes}>
      {(title || extra) && (
        <header className="content-panel-header">
          {title && <h2 className="content-panel-title">{title}</h2>}
          {extra && <div className="content-panel-extra">{extra}</div>}
        </header>
      )}
      <div className="content-panel-body">{children}</div>
    </section>
  );
}
