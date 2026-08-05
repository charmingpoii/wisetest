import { create } from 'zustand';
import { storage } from '@/utils/storage';
import { User, Token } from '@/types/auth';

interface AuthState {
  user: User | null;
  token: Token | null;
  permissions: string[];
  isAuthenticated: boolean;
  setAuth: (user: User, token: Token) => void;
  setPermissions: (permissions: string[]) => void;
  logout: () => void;
  hasPermission: (code: string | string[]) => boolean;
}

const storedToken = storage.get<Token>('token');
const storedUser = storage.get<User>('user');

export const useAuthStore = create<AuthState>((set, get) => ({
  user: storedUser,
  token: storedToken,
  permissions: [],
  isAuthenticated: !!storedToken,

  setAuth: (user, token) => {
    storage.set('token', token);
    storage.set('user', user);
    set({ user, token, isAuthenticated: true });
  },

  setPermissions: (permissions) => {
    set({ permissions });
  },

  logout: () => {
    storage.remove('token');
    storage.remove('user');
    storage.remove('knowledgeSearch');
    storage.remove('ragChat');
    set({ user: null, token: null, permissions: [], isAuthenticated: false });
  },

  hasPermission: (code) => {
    const { permissions, user } = get();
    if (user?.is_superuser) return true;
    if (Array.isArray(code)) {
      return code.some((c) => permissions.includes(c));
    }
    return permissions.includes(code);
  },
}));
