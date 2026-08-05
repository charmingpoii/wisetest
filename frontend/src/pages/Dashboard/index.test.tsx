import type { ReactNode } from 'react';
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import Dashboard from './index';

const api = vi.hoisted(() => ({
  getDashboardRagStats: vi.fn(),
  getDashboardTestCaseStats: vi.fn(),
}));

vi.mock('@/api/dashboard', () => api);

vi.mock('recharts', () => {
  const ChartContainer = ({ children }: { children?: ReactNode }) => <div>{children}</div>;
  return {
    BarChart: ChartContainer,
    CartesianGrid: () => null,
    Cell: () => null,
    Legend: () => null,
    Line: () => null,
    LineChart: ChartContainer,
    Pie: () => null,
    PieChart: ChartContainer,
    ResponsiveContainer: ChartContainer,
    Tooltip: () => null,
    XAxis: () => null,
    YAxis: () => null,
  };
});

describe('Dashboard knowledge-base summary', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getDashboardRagStats.mockResolvedValue({
      users: { total: 48 },
      chats: { total: 1286 },
      categories: { total: 37 },
      wiki: { total: 214 },
      documents: { total: 36, completed: 31 },
      doc_distribution: [],
      recent_docs: [],
    });
    api.getDashboardTestCaseStats.mockResolvedValue({
      outlines: { total: 0, completed: 0 },
      quality: {},
      scene_coverage: { covered: 0, uncovered: 0 },
      trend: [],
      recent_rules: [],
      recent_skills: [],
      rules: {},
      skills: {},
    });
  });

  it('renders document-category and source-document totals in the knowledge-base tab', async () => {
    render(<Dashboard />);

    expect(await screen.findByText('文档目录')).toBeInTheDocument();
    expect(screen.getByText('可用原文档')).toBeInTheDocument();
    expect(screen.queryByText('Wiki 页面')).not.toBeInTheDocument();
    expect(screen.getByText('37')).toBeInTheDocument();
    expect(screen.getByText('可用原文档').parentElement).toHaveTextContent('31');
  });
});
