import type { ThemeConfig } from 'antd';

export const colorTokens = {
  primary: '#2563eb',
  info: '#2563eb',
  success: '#22c55e',
  warning: '#f59e0b',
  error: '#ef4444',
  background: '#f5f7fa',
  surface: '#ffffff',
  text: '#1f2937',
  textSecondary: '#6b7280',
  border: '#e5e7eb',
};

export const spacing = {
  xs: 4,
  sm: 8,
  md: 16,
  lg: 24,
  xl: 32,
  '2xl': 48,
};

export const radii = {
  sm: 4,
  md: 8,
  lg: 12,
  xl: 16,
  pill: 999,
};

export const shadows = {
  sm: '0 1px 2px rgba(0, 0, 0, 0.04), 0 1px 3px rgba(0, 0, 0, 0.02)',
  md: '0 4px 12px rgba(0, 0, 0, 0.06), 0 1px 4px rgba(0, 0, 0, 0.04)',
  lg: '0 12px 32px rgba(0, 0, 0, 0.08), 0 4px 12px rgba(0, 0, 0, 0.04)',
};

export const themeTokens: ThemeConfig = {
  token: {
    colorPrimary: colorTokens.primary,
    colorInfo: colorTokens.info,
    colorSuccess: colorTokens.success,
    colorWarning: colorTokens.warning,
    colorError: colorTokens.error,
    borderRadius: radii.md,
    borderRadiusLG: radii.lg,
    borderRadiusSM: radii.sm,
    fontFamily:
      "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif",
    colorBgLayout: colorTokens.background,
    colorBgContainer: colorTokens.surface,
    colorText: colorTokens.text,
    colorTextSecondary: colorTokens.textSecondary,
    colorBorder: colorTokens.border,
  },
  components: {
    Layout: {
      bodyBg: colorTokens.background,
      headerBg: colorTokens.surface,
      siderBg: '#0f172a',
      triggerBg: '#1e293b',
      triggerColor: '#fff',
    },
    Menu: {
      itemBorderRadius: radii.md,
      iconSize: 18,
      iconMarginInlineEnd: 12,
    },
    Card: {
      borderRadiusLG: radii.lg,
      borderRadius: radii.md,
    },
    Button: {
      borderRadius: radii.md,
    },
    Table: {
      borderRadius: radii.md,
    },
    Tag: {
      borderRadius: radii.sm,
    },
    Input: {
      borderRadius: radii.md,
    },
    Select: {
      borderRadius: radii.md,
    },
    Modal: {
      borderRadiusLG: radii.lg,
    },
    Drawer: {
      borderRadiusLG: radii.lg,
    },
  },
};

export const sidebarTheme = {
  background: '#0f172a',
  backgroundHover: '#1e293b',
  backgroundActive: 'rgba(37, 99, 235, 0.15)',
  color: 'rgba(255, 255, 255, 0.75)',
  colorActive: '#60a5fa',
  border: 'rgba(255, 255, 255, 0.08)',
};
