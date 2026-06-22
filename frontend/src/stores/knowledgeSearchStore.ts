import { create } from 'zustand';
import { storage } from '@/utils/storage';

interface KnowledgeSearchState {
  query: string;
  currentQuery: string;
  results: any[];
  searched: boolean;
  setQuery: (query: string) => void;
  setResults: (results: any[], currentQuery: string) => void;
  clear: () => void;
}

const stored = storage.get('knowledgeSearch') || {};

export const useKnowledgeSearchStore = create<KnowledgeSearchState>((set) => ({
  query: stored.query || '',
  currentQuery: stored.currentQuery || '',
  results: stored.results || [],
  searched: stored.searched || false,

  setQuery: (query) => {
    const next = { ...storage.get('knowledgeSearch'), query };
    storage.set('knowledgeSearch', next);
    set({ query });
  },

  setResults: (results, currentQuery) => {
    const next = { ...storage.get('knowledgeSearch'), results, currentQuery, searched: true };
    storage.set('knowledgeSearch', next);
    set({ results, currentQuery, searched: true });
  },

  clear: () => {
    storage.remove('knowledgeSearch');
    set({ query: '', currentQuery: '', results: [], searched: false });
  },
}));
