import type { ThemeConfig } from 'antd';

export const colorTokens = {
  primary: '#2563eb',
  info: '#2563eb',
  success: '#16875b',
  warning: '#b7791f',
  error: '#d92d20',
  background: '#f4f6f8',
  surface: '#ffffff',
  surfaceSubtle: '#f8fafc',
  text: '#17202a',
  textSecondary: '#667085',
  border: '#e3e8ef',
  borderStrong: '#d0d7e2',
  sidebar: '#20252d',
  sidebarHover: '#2a3039',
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
  md: 6,
  lg: 8,
  xl: 8,
  pill: 999,
};

export const shadows = {
  sm: '0 1px 2px rgba(23, 32, 42, 0.04)',
  md: '0 8px 24px rgba(23, 32, 42, 0.08)',
  lg: '0 18px 48px rgba(23, 32, 42, 0.12)',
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
    colorBgElevated: colorTokens.surface,
    colorFillAlter: colorTokens.surfaceSubtle,
    colorText: colorTokens.text,
    colorTextSecondary: colorTokens.textSecondary,
    colorBorder: colorTokens.border,
    colorBorderSecondary: colorTokens.border,
    controlHeight: 36,
    controlHeightSM: 28,
    controlHeightLG: 40,
    lineHeight: 1.5,
  },
  components: {
    Layout: {
      bodyBg: colorTokens.background,
      headerBg: colorTokens.surface,
      siderBg: colorTokens.sidebar,
      triggerBg: colorTokens.sidebarHover,
      triggerColor: '#fff',
    },
    Menu: {
      darkItemBg: colorTokens.sidebar,
      darkSubMenuItemBg: colorTokens.sidebar,
      darkItemHoverBg: colorTokens.sidebarHover,
      darkItemSelectedBg: 'rgba(37, 99, 235, 0.2)',
      darkItemSelectedColor: '#ffffff',
      itemBorderRadius: radii.md,
      itemHeight: 40,
      iconSize: 17,
      iconMarginInlineEnd: 10,
    },
    Card: {
      borderRadiusLG: radii.lg,
      borderRadius: radii.md,
      headerHeight: 48,
      bodyPadding: 20,
    },
    Button: {
      borderRadius: radii.md,
      primaryShadow: 'none',
    },
    Table: {
      borderRadius: radii.md,
      headerBg: colorTokens.surfaceSubtle,
      headerColor: '#344054',
      headerSplitColor: 'transparent',
      rowHoverBg: '#f8fbff',
      cellPaddingBlock: 11,
      cellPaddingInline: 14,
    },
    Tag: {
      borderRadius: radii.sm,
      defaultBg: colorTokens.surfaceSubtle,
    },
    Input: {
      borderRadius: radii.md,
    },
    Select: {
      borderRadius: radii.md,
    },
    Modal: {
      borderRadiusLG: radii.lg,
      boxShadow: shadows.lg,
    },
    Drawer: {
      borderRadiusLG: radii.lg,
    },
    Tabs: {
      itemSelectedColor: colorTokens.primary,
      inkBarColor: colorTokens.primary,
    },
  },
};

export const sidebarTheme = {
  background: colorTokens.sidebar,
  backgroundHover: colorTokens.sidebarHover,
  backgroundActive: 'rgba(37, 99, 235, 0.2)',
  color: 'rgba(255, 255, 255, 0.72)',
  colorActive: '#ffffff',
  border: 'rgba(255, 255, 255, 0.08)',
};
