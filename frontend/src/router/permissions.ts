import type { MenuItem } from '@/stores/menuStore';

export function extractPermissionCodes(menus: MenuItem[]): string[] {
  const permissions = new Set<string>();
  const visit = (items: MenuItem[]) => {
    items.forEach((item) => {
      item.permissions?.forEach((permission) => permissions.add(permission.code));
      if (item.children) visit(item.children);
    });
  };
  visit(menus);
  return [...permissions];
}
