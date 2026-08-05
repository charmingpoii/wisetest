export const DASHBOARD_PATH = '/dashboard';

export function nextPathAfterClose(paths: string[], closingPath: string) {
  const index = paths.indexOf(closingPath);
  if (index < 0) return DASHBOARD_PATH;
  return paths[index + 1] || paths[index - 1] || DASHBOARD_PATH;
}
