import request from './request';

export interface WikiPageItem {
  id: number;
  title: string;
  slug: string;
  type: string;
  path: string;
  content?: string;
  tags?: string[];
  sources?: any[];
  frontmatter?: Record<string, any>;
  created_at?: string;
  updated_at?: string;
}

export interface WikiPageList {
  total: number;
  items: WikiPageItem[];
}

export interface WikiGraph {
  nodes: Array<{
    id: number;
    slug: string;
    title: string;
    type: string;
  }>;
  edges: Array<{
    source: number;
    target?: number;
    target_title: string;
  }>;
}

export interface WikiHealth {
  consistency: { issue_count: number; issues: any[] };
  completeness: { issue_count: number; issues: any[] };
  islands: { issue_count: number; issues: any[] };
  cross_directory: { page_counts: Record<string, number>; notes: string[] };
}

export const getWikiPages = (params?: {
  page_type?: string;
  keyword?: string;
  skip?: number;
  limit?: number;
}) => request.get('/wiki/pages', { params });

export const getWikiPageDetail = (slug: string) =>
  request.get(`/wiki/pages/${slug}`);

export const refreshWikiPage = (slug: string) =>
  request.post(`/wiki/pages/${slug}/refresh`);

export const getWikiGraph = () => request.get('/wiki/graph');

export const getWikiHealth = () => request.get('/wiki/health');
