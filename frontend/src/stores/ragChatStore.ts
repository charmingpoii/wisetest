import { create } from 'zustand';
import { storage } from '@/utils/storage';

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  sources?: any[];
  chat_history_id?: number;
}

interface RagChatState {
  messages: Message[];
  sessionId: string | undefined;
  input: string;
  setMessages: (messages: Message[]) => void;
  setSessionId: (sessionId: string | undefined) => void;
  setInput: (input: string) => void;
  clear: () => void;
}

type StoredRagChat = Pick<RagChatState, 'messages' | 'sessionId' | 'input'>;

const stored = storage.get<Partial<StoredRagChat>>('ragChat') || {};

export const useRagChatStore = create<RagChatState>((set) => ({
  messages: stored.messages || [],
  sessionId: stored.sessionId || undefined,
  input: stored.input || '',

  setMessages: (messages) => {
    const next = { ...(storage.get<Partial<StoredRagChat>>('ragChat') || {}), messages };
    storage.set('ragChat', next);
    set({ messages });
  },

  setSessionId: (sessionId) => {
    const next = { ...(storage.get<Partial<StoredRagChat>>('ragChat') || {}), sessionId };
    storage.set('ragChat', next);
    set({ sessionId });
  },

  setInput: (input) => {
    const next = { ...(storage.get<Partial<StoredRagChat>>('ragChat') || {}), input };
    storage.set('ragChat', next);
    set({ input });
  },

  clear: () => {
    storage.remove('ragChat');
    set({ messages: [], sessionId: undefined, input: '' });
  },
}));
