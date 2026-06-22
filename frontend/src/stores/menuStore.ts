import { create } from 'zustand';

export interface MenuItem {
  id: number;
  name: string;
  path?: string;
  component?: string;
  icon?: string;
  parent_id?: number;
  sort_order: number;
  is_visible: boolean;
  children?: MenuItem[];
  permissions?: { id: number; code: string; name: string; action: string }[];
}

interface MenuState {
  menus: MenuItem[];
  flattenedMenus: MenuItem[];
  setMenus: (menus: MenuItem[]) => void;
  getMenuByPath: (path: string) => MenuItem | undefined;
}

function flattenMenus(menus: MenuItem[]): MenuItem[] {
  const result: MenuItem[] = [];
  function traverse(list: MenuItem[]) {
    list.forEach((m) => {
      result.push(m);
      if (m.children) traverse(m.children);
    });
  }
  traverse(menus);
  return result;
}

export const useMenuStore = create<MenuState>((set, get) => ({
  menus: [],
  flattenedMenus: [],

  setMenus: (menus) => {
    set({ menus, flattenedMenus: flattenMenus(menus) });
  },

  getMenuByPath: (path) => {
    return get().flattenedMenus.find((m) => m.path === path);
  },
}));
