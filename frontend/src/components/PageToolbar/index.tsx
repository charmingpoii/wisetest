import type { ReactNode } from 'react';
import './index.css';

interface PageToolbarProps {
  filters?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  className?: string;
}

export default function PageToolbar({ filters, meta, actions, className }: PageToolbarProps) {
  const classes = ['page-toolbar', filters && 'page-toolbar-has-filters', className].filter(Boolean).join(' ');

  return (
    <div className={classes}>
      <div className="page-toolbar-main">
        {filters && <div className="page-toolbar-filters">{filters}</div>}
        {meta && <div className="page-toolbar-meta">{meta}</div>}
      </div>
      {actions && <div className="page-toolbar-actions">{actions}</div>}
    </div>
  );
}
